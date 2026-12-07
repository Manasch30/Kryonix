import asyncio
import json
import secrets
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from kryonix.config.settings import get_settings
from kryonix.orchestration.pipeline import ResearchOrchestrator
from kryonix.domain.models.claim import Claim
from kryonix.domain.models.evidence import Evidence
from kryonix.domain.models.source import Source
from kryonix.domain.models.verification import VerificationResult
from kryonix.domain.services.provenance import build_provenance_graph
from kryonix.agents.verifier import VerificationAgent
from kryonix.budgets.manager import BudgetManager
from kryonix.providers.llm.mock import MockLLMProvider
from kryonix.providers.llm.agentrouter import AgentRouterProvider

app = FastAPI(
    title="Kryonix Fact-Verification & Research Engine",
    version="0.1.0",
    description="Multi-Agent Deep Research & Fact-Verification Web Engine",
)

_settings = get_settings()
_allowed_origins = [o.strip() for o in _settings.cors_origins.split(",") if o.strip()] or ["*"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=_allowed_origins != ["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

STATIC_DIR = Path(__file__).parent / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

orchestrator = ResearchOrchestrator()

# In-memory tracking of active run execution state
RUN_STATUS: dict[str, dict[str, Any]] = {}


class ResearchRequest(BaseModel):
    question: str = Field(..., min_length=3)
    mode: str = "mock"
    depth: str = "standard"
    access_key: str | None = None


class VerifyClaimRequest(BaseModel):
    statement: str
    quote: str
    location: str | None = "Source Passage"
    source_title: str | None = "Reference Document"
    mode: str = "mock"
    access_key: str | None = None


def _enforce_live_access(mode: str, provided_key: str | None) -> None:
    """Protect upstream LLM credits when LIVE_ACCESS_KEY is configured."""
    settings = get_settings()
    if mode == "live" and settings.live_access_key:
        if not provided_key or not secrets.compare_digest(provided_key, settings.live_access_key):
            raise HTTPException(
                status_code=403,
                detail="Live mode requires a valid access passcode. Enter it or switch to Mock mode.",
            )


@app.get("/", response_class=HTMLResponse)
async def serve_index():
    index_file = STATIC_DIR / "index.html"
    if not index_file.exists():
        return HTMLResponse("<h1>Kryonix UI is loading...</h1>")
    return FileResponse(index_file)


@app.get("/health")
async def health_check():
    settings = get_settings()
    return {
        "status": "healthy",
        "app": "Kryonix",
        "version": "0.1.0",
        "mode": settings.kryonix_mode,
        "depth": settings.kryonix_depth,
        "requires_live_passcode": bool(settings.live_access_key),
        "models": {
            "planner": settings.planner_model,
            "researcher": settings.researcher_model,
            "verifier": settings.verifier_model,
        },
    }


@app.get("/api/v1/runs")
async def list_runs():
    settings = get_settings()
    runs_dir = settings.runs_dir
    if not runs_dir.exists():
        return {"runs": []}

    runs = []
    for d in sorted(runs_dir.iterdir(), key=lambda p: p.name, reverse=True):
        if not d.is_dir() or not d.name.startswith("run_"):
            continue
        meta_file = d / "run_metadata.json"
        if meta_file.exists():
            try:
                with open(meta_file) as f:
                    meta = json.load(f)
                runs.append({
                    "run_id": d.name,
                    "question": meta.get("research_question", "Untitled Query"),
                    "status": meta.get("status", "completed"),
                    "mode": meta.get("mode", "mock"),
                    "depth": meta.get("depth", "standard"),
                    "created_at": meta.get("created_at"),
                    "budget": meta.get("budget_summary", {}),
                })
            except Exception:
                continue
    return {"runs": runs}


@app.get("/api/v1/runs/{run_id}/status")
async def get_run_status(run_id: str):
    """Real-time polling endpoint for live background research progress."""
    settings = get_settings()
    log_tail = ""
    run_dir = settings.runs_dir / run_id
    log_file = run_dir / "execution.log"
    if log_file.exists():
        try:
            lines = log_file.read_text(encoding="utf-8").splitlines()
            log_tail = "\n".join(lines[-35:])
        except Exception:
            pass

    if run_id in RUN_STATUS:
        info = RUN_STATUS[run_id]
        return {
            "run_id": run_id,
            "status": info.get("status", "running"),
            "stage": info.get("stage", "init"),
            "message": info.get("message", "Processing..."),
            "error": info.get("error"),
            "log_tail": log_tail,
        }

    # Check if persisted on disk
    meta_file = run_dir / "run_metadata.json"
    if meta_file.exists():
        try:
            with open(meta_file) as f:
                meta = json.load(f)
            return {
                "run_id": run_id,
                "status": meta.get("status", "completed"),
                "stage": "completed",
                "message": "Research run completed",
                "error": meta.get("error_message"),
                "log_tail": log_tail,
            }
        except Exception:
            pass

    raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found")


@app.get("/api/v1/runs/{run_id}")
async def get_run_details(run_id: str):
    settings = get_settings()
    run_dir = settings.runs_dir / run_id
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found")

    def load_json(filename):
        p = run_dir / filename
        if p.exists():
            try:
                with open(p) as f:
                    return json.load(f)
            except Exception:
                return None
        return None

    def load_text(filename):
        p = run_dir / filename
        if p.exists():
            try:
                return p.read_text(encoding="utf-8")
            except Exception:
                return None
        return None

    metadata = load_json("run_metadata.json") or {}
    plan = load_json("plan.json")
    sources = load_json("sources.json") or []
    evidence = load_json("evidence.json") or []
    claims = load_json("claims.json") or []
    verifications = load_json("verification.json") or []
    graph = load_json("graph.json")
    report_md = load_text("report.md") or ""
    execution_log = load_text("execution.log") or ""

    # Compute provenance graph & deterministic support scores dynamically for older runs
    needs_graph = not graph or "off_topic_rate" not in (graph.get("metrics") or {})
    if needs_graph and (sources or evidence or claims):
        try:
            src_objs = [Source(**s) for s in sources]
            ev_objs = [Evidence(**e) for e in evidence]
            cl_objs = [Claim(**c) for c in claims]
            v_objs = [VerificationResult(**v) for v in verifications]
            graph = build_provenance_graph(
                src_objs, ev_objs, cl_objs, v_objs, question=metadata.get("research_question", "")
            )
            sources = [s.model_dump(mode="json") for s in src_objs]
            evidence = [e.model_dump(mode="json") for e in ev_objs]
            claims = [c.model_dump(mode="json") for c in cl_objs]
            verifications = [v.model_dump(mode="json") for v in v_objs]
        except Exception:
            graph = {"nodes": [], "edges": [], "metrics": {}}

    return {
        "run_id": run_id,
        "metadata": metadata,
        "plan": plan,
        "sources": sources,
        "evidence": evidence,
        "claims": claims,
        "verifications": verifications,
        "graph": graph or {"nodes": [], "edges": [], "metrics": {}},
        "report_markdown": report_md,
        "execution_log": execution_log,
    }


@app.post("/api/v1/research")
async def start_research(
    req: ResearchRequest,
    x_kryonix_key: str | None = Header(default=None),
):
    """Launch non-blocking background research task and return immediately."""
    _enforce_live_access(req.mode, req.access_key or x_kryonix_key)
    run_id = f"run_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"

    RUN_STATUS[run_id] = {
        "status": "running",
        "stage": "planning",
        "message": "Initializing Kryonix multi-agent pipeline...",
        "error": None,
        "started_at": datetime.now(timezone.utc).isoformat(),
    }

    async def _run_in_background():
        def on_step(stage: str, state: str):
            if run_id in RUN_STATUS:
                RUN_STATUS[run_id]["stage"] = stage
                stage_names = {
                    "planning": "PlannerAgent: Decomposing question",
                    "researching": "ResearchAgent: Live web retrieval",
                    "evidence_extraction": "EvidenceAgent: Extracting quotes & claims",
                    "verification": "VerificationAgent: Evaluating claims against evidence",
                    "report_generation": "ReportAgent: Synthesizing cited report",
                }
                desc = stage_names.get(stage, stage)
                RUN_STATUS[run_id]["message"] = f"{desc} ({state})..."

        try:
            await orchestrator.execute(
                question=req.question,
                run_id=run_id,
                mode=req.mode,
                depth=req.depth,
                on_step=on_step,
            )
            if run_id in RUN_STATUS:
                RUN_STATUS[run_id]["status"] = "completed"
                RUN_STATUS[run_id]["stage"] = "completed"
                RUN_STATUS[run_id]["message"] = "Research pipeline completed successfully."
        except Exception as e:
            if run_id in RUN_STATUS:
                RUN_STATUS[run_id]["status"] = "failed"
                RUN_STATUS[run_id]["stage"] = "failed"
                RUN_STATUS[run_id]["error"] = str(e)
                RUN_STATUS[run_id]["message"] = f"Pipeline error: {e}"

    # Fire and forget background execution task
    asyncio.create_task(_run_in_background())

    return {
        "run_id": run_id,
        "status": "running",
        "mode": req.mode,
        "message": "Research task launched asynchronously",
    }


@app.post("/api/v1/verify")
async def verify_custom_claim(
    req: VerifyClaimRequest,
    x_kryonix_key: str | None = Header(default=None),
):
    """Standalone Fact-Verification Endpoint to test claim validation logic directly."""
    _enforce_live_access(req.mode, req.access_key or x_kryonix_key)
    settings = get_settings()
    budget = BudgetManager(max_verification_calls=10, max_run_seconds=60)

    if req.mode == "live" and (settings.agentrouter_api_key or settings.gemini_api_key):
        llm = AgentRouterProvider(settings=settings)
    else:
        llm = MockLLMProvider()

    verifier = VerificationAgent(
        name="VerificationAgent",
        role_description="Evaluate claim against evidence",
        llm=llm,
        budget=budget,
        model_name=settings.verifier_model,
    )

    claim = Claim(
        claim_id="claim_test",
        statement=req.statement,
        importance="HIGH",
        subquestion_id="test",
        source_ids=["src_test"],
        evidence_ids=["ev_test"],
    )

    evidence = [
        Evidence(
            evidence_id="ev_test",
            source_id="src_test",
            quote=req.quote,
            location=req.location,
            subquestion_id="test",
            supports_claims=["claim_test"],
            relevance="high",
        )
    ]

    try:
        results = await verifier.verify([claim], evidence)
        if not results:
            raise HTTPException(status_code=500, detail="Verification produced no verdicts")
        res = results[0]
        return {
            "claim_id": res.claim_id,
            "statement": req.statement,
            "status": res.status,
            "reason": res.reason,
            "limitations": res.limitations,
            "quote": req.quote,
            "evidence_location": req.location,
            "model": settings.verifier_model if req.mode == "live" else "MockVerifier",
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Verification failed: {e}")
