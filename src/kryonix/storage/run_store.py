import json
from pathlib import Path
from typing import Any
from kryonix.domain.models.run import RunContext


class RunStore:
    """Manages filesystem persistence of research run records and artifacts (Section 24)."""

    def __init__(self, runs_dir: Path | str = "./runs"):
        self.runs_dir = Path(runs_dir)
        self.runs_dir.mkdir(parents=True, exist_ok=True)

    def save_run(self, ctx: RunContext) -> Path:
        """Persist all artifacts for a run to a distinct subfolder."""
        run_folder = self.runs_dir / ctx.run_id
        run_folder.mkdir(parents=True, exist_ok=True)

        metadata = {
            "run_id": ctx.run_id,
            "research_question": ctx.research_question,
            "mode": ctx.mode,
            "depth": ctx.depth,
            "status": ctx.status,
            "created_at": ctx.created_at.isoformat(),
            "updated_at": ctx.updated_at.isoformat(),
            "error_message": ctx.error_message,
            "warnings": ctx.warnings,
            "budget_summary": ctx.budget_summary,
        }
        with open(run_folder / "run_metadata.json", "w") as f:
            json.dump(metadata, f, indent=2)

        if ctx.plan:
            with open(run_folder / "plan.json", "w") as f:
                json.dump(ctx.plan.model_dump(), f, indent=2)

        with open(run_folder / "sources.json", "w") as f:
            json.dump([s.model_dump(mode="json") for s in ctx.sources], f, indent=2)

        with open(run_folder / "evidence.json", "w") as f:
            json.dump([e.model_dump(mode="json") for e in ctx.evidence], f, indent=2)

        with open(run_folder / "claims.json", "w") as f:
            json.dump([c.model_dump(mode="json") for c in ctx.claims], f, indent=2)

        with open(run_folder / "verification.json", "w") as f:
            json.dump([v.model_dump(mode="json") for v in ctx.verifications], f, indent=2)

        if ctx.provenance_graph:
            with open(run_folder / "graph.json", "w") as f:
                json.dump(ctx.provenance_graph, f, indent=2)

        if ctx.report and ctx.report.markdown_content:
            with open(run_folder / "report.md", "w") as f:
                f.write(ctx.report.markdown_content)

        return run_folder

    def get_run_report_path(self, run_id: str) -> Path | None:
        p = self.runs_dir / run_id / "report.md"
        return p if p.exists() else None
