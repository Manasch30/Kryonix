import json
from pathlib import Path
from typing import Any
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from kryonix.config.settings import get_settings
from kryonix.orchestration.pipeline import ResearchOrchestrator
from kryonix.domain.models.claim import Claim
from kryonix.domain.models.evidence import Evidence
from kryonix.agents.verifier import VerificationAgent
from kryonix.budgets.manager import BudgetManager
from kryonix.providers.llm.mock import MockLLMProvider
from kryonix.providers.llm.agentrouter import AgentRouterProvider

app = FastAPI(
    title="Kryonix Fact-Verification & Research Engine",
    version="0.1.0",
    description="Multi-Agent Deep Research & Fact-Verification Web Engine",
)

STATIC_DIR = Path(__file__).parent / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

orchestrator = ResearchOrchestrator()


class ResearchRequest(BaseModel):
    question: str = Field(..., min_length=3)
    mode: str = "mock"
    depth: str = "standard"


class VerifyClaimRequest(BaseModel):
    statement: str
    quote: str
    location: str | None = "Source Passage"
    source_title: str | None = "Reference Document"
    mode: str = "mock"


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
    report_md = load_text("report.md") or ""
    execution_log = load_text("execution.log") or ""

    return {
        "run_id": run_id,
        "metadata": metadata,
        "plan": plan,
        "sources": sources,
        "evidence": evidence,
        "claims": claims,
        "verifications": verifications,
        "report_markdown": report_md,
        "execution_log": execution_log,
    }


@app.post("/api/v1/research")
async def start_research(req: ResearchRequest):
    try:
        ctx = await orchestrator.execute(
            question=req.question,
            mode=req.mode,
            depth=req.depth,
        )
        return {
            "run_id": ctx.run_id,
            "status": ctx.status,
            "sources_count": len(ctx.sources),
            "claims_count": len(ctx.claims),
            "verifications_count": len(ctx.verifications),
            "budget": ctx.budget_summary,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/v1/verify")
async def verify_custom_claim(req: VerifyClaimRequest):
    """Standalone Fact-Verification Endpoint to test claim validation logic directly."""
    settings = get_settings()
    budget = BudgetManager(max_verification_calls=10, max_run_seconds=60)

    if req.mode == "live" and settings.agentrouter_api_key:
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
