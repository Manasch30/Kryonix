#!/usr/bin/env python3
"""Cryonix Milestone 1 Smoke Test Script (Section 64)."""
import asyncio
import sys
from pathlib import Path

# Add src to sys.path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from cryonix.config.settings import get_settings
from cryonix.orchestration.pipeline import ResearchOrchestrator


async def run_smoke_test():
    settings = get_settings()
    orchestrator = ResearchOrchestrator(settings=settings)

    question = "What are the main differences between X and Y?"
    print(f"Executing Smoke Test: {question}")

    steps_completed = []

    def on_step(step_name: str, status: str):
        if status == "completed":
            steps_completed.append(step_name)
            print(f"  ✓ {step_name}")

    ctx = await orchestrator.execute(question, mode="mock", on_step=on_step)

    assert ctx.status == "completed", f"Expected completed status, got {ctx.status}"
    assert len(steps_completed) == 5, f"Expected 5 steps, got {len(steps_completed)}"
    assert len(ctx.sources) > 0, "Expected sources collected"
    assert len(ctx.claims) > 0, "Expected claims extracted"
    assert len(ctx.verifications) > 0, "Expected verifications executed"
    assert ctx.report is not None, "Expected report generated"

    report_path = settings.runs_dir / ctx.run_id / "report.md"
    assert report_path.exists(), f"Report file not found at {report_path}"

    print(f"\nSmoke test PASSED! Run artifacts saved to {report_path.parent}")
    print(f"Sources: {len(ctx.sources)} | Claims: {len(ctx.claims)} | Verifications: {len(ctx.verifications)}")


if __name__ == "__main__":
    asyncio.run(run_smoke_test())
