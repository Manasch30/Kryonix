import json
from pathlib import Path
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from kryonix.config.settings import get_settings
from kryonix.orchestration.pipeline import ResearchOrchestrator

app = FastAPI(
    title="Kryonix API",
    version="0.1.0",
    description="Multi-Agent Deep Research & Fact-Verification Engine API",
)

orchestrator = ResearchOrchestrator()


class ResearchRequest(BaseModel):
    question: str
    mode: str = "mock"
    depth: str = "standard"


@app.get("/health")
async def health_check():
    settings = get_settings()
    return {
        "status": "healthy",
        "version": "0.1.0",
        "mode": settings.kryonix_mode,
        "depth": settings.kryonix_depth,
        "models": {
            "planner": settings.planner_model,
            "researcher": settings.researcher_model,
            "verifier": settings.verifier_model,
        },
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
            "budget": ctx.budget_summary,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/v1/runs/{run_id}")
async def get_run_details(run_id: str):
    settings = get_settings()
    run_dir = settings.runs_dir / run_id
    meta_path = run_dir / "run_metadata.json"
    if not meta_path.exists():
        raise HTTPException(status_code=404, detail="Run not found")

    with open(meta_path) as f:
        meta = json.load(f)

    report_path = run_dir / "report.md"
    report_content = report_path.read_text() if report_path.exists() else None

    return {
        "metadata": meta,
        "report_markdown": report_content,
    }
