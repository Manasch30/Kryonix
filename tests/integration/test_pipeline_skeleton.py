import pytest
from fastapi.testclient import TestClient
from kryonix.config.settings import KryonixSettings
from kryonix.orchestration.pipeline import ResearchOrchestrator
from kryonix.api.app import app


@pytest.mark.asyncio
async def test_orchestrator_mock_pipeline_run(tmp_path):
    test_settings = KryonixSettings(
        KRYONIX_MODE="mock",
        RUNS_DIR=tmp_path / "runs",
        MAX_LLM_CALLS=15,
        MAX_SEARCH_CALLS=10,
    )
    orchestrator = ResearchOrchestrator(settings=test_settings)

    completed_steps = []
    def track_step(name, status):
        if status == "completed":
            completed_steps.append(name)

    ctx = await orchestrator.execute(
        "What are the main differences between X and Y?",
        mode="mock",
        on_step=track_step,
    )

    # 1. Pipeline progression
    assert ctx.status == "completed"
    assert "planning" in completed_steps
    assert "researching" in completed_steps
    assert "evidence_extraction" in completed_steps
    assert "verification" in completed_steps
    assert "report_generation" in completed_steps

    # 2. Domain data integrity
    assert ctx.plan is not None
    assert len(ctx.plan.subquestions) >= 3
    assert len(ctx.sources) > 0
    assert len(ctx.evidence) > 0
    assert len(ctx.claims) > 0
    assert len(ctx.verifications) > 0
    assert ctx.report is not None
    assert "Executive Summary" in ctx.report.markdown_content

    # 3. File artifact persistence
    run_dir = tmp_path / "runs" / ctx.run_id
    assert (run_dir / "run_metadata.json").exists()
    assert (run_dir / "plan.json").exists()
    assert (run_dir / "sources.json").exists()
    assert (run_dir / "evidence.json").exists()
    assert (run_dir / "claims.json").exists()
    assert (run_dir / "verification.json").exists()
    assert (run_dir / "report.md").exists()


def test_api_health_endpoint():
    client = TestClient(app)
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "healthy"
    assert "planner" in data["models"]

    root = client.get("/")
    assert root.status_code == 200
    assert "run-warnings-banner" in root.text
    assert "100,000 chars" in root.text

    js = client.get("/static/app.js")
    assert js.status_code == 200
    assert "renderRunWarnings" in js.text
    assert "renderPipeTableHtml" in js.text

    css = client.get("/static/style.css")
    assert css.status_code == 200
    assert ".run-warnings-banner" in css.text
    assert ".md-table" in css.text
