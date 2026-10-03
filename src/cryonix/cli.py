import argparse
import asyncio
import sys
from cryonix.orchestration.pipeline import ResearchOrchestrator
from cryonix.config.settings import get_settings


def main():
    parser = argparse.ArgumentParser(
        prog="cryonix",
        description="Cryonix - Open-Source Multi-Agent Deep Research & Fact-Verification Engine",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # Subcommand: research
    research_parser = subparsers.add_parser("research", help="Execute deep research on a question")
    research_parser.add_argument("question", type=str, help="Research question to analyze")
    research_parser.add_argument(
        "--mode",
        choices=["mock", "live", "hybrid"],
        default="mock",
        help="Execution mode (default: mock for zero-token development)",
    )
    research_parser.add_argument(
        "--depth",
        choices=["fast", "standard", "deep"],
        default="standard",
        help="Research depth mode (default: standard)",
    )

    args = parser.parse_args()

    if args.command == "research":
        asyncio.run(run_research_cli(args.question, mode=args.mode, depth=args.depth))


async def run_research_cli(question: str, mode: str = "mock", depth: str = "standard"):
    settings = get_settings()
    orchestrator = ResearchOrchestrator(settings=settings)

    print(f"\nCryonix Research Engine [mode={mode}, depth={depth}]")
    print(f'Question: "{question}"\n')

    steps_map = {
        "planning": "Planning",
        "researching": "Researching",
        "evidence_extraction": "Evidence extraction",
        "verification": "Verification",
        "report_generation": "Report generation",
    }

    def on_step(step_name: str, status: str):
        if status == "completed":
            label = steps_map.get(step_name, step_name)
            print(f"{label} ✓")

    try:
        ctx = await orchestrator.execute(
            question,
            mode=mode,
            depth=depth,
            on_step=on_step,
        )

        print(f"\nRun ID: {ctx.run_id}\n")

        # Counts
        sources_count = len(ctx.sources)
        claims_count = len(ctx.claims)
        verified_count = sum(1 for c in ctx.claims if c.verification_status == "supported")
        mixed_count = sum(1 for c in ctx.claims if c.verification_status == "mixed")
        insufficient_count = sum(1 for c in ctx.claims if c.verification_status in ["insufficient", "unverified"])
        contradicted_count = sum(1 for c in ctx.claims if c.verification_status == "contradicted")

        print(f"Sources: {sources_count}")
        print(f"Claims: {claims_count}")
        print(f"Verified: {verified_count}")
        if mixed_count > 0:
            print(f"Mixed: {mixed_count}")
        if contradicted_count > 0:
            print(f"Contradicted: {contradicted_count}")
        if insufficient_count > 0:
            print(f"Insufficient: {insufficient_count}")

        report_path = settings.runs_dir / ctx.run_id / "report.md"
        print(f"\nReport saved to:\n{report_path}\n")

    except Exception as e:
        print(f"\nResearch failed: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
