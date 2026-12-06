import argparse
import asyncio
import json
import sys
from pathlib import Path
from kryonix.orchestration.pipeline import ResearchOrchestrator
from kryonix.config.settings import get_settings

RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
CYAN = "\033[36m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
RED = "\033[31m"
BLUE = "\033[34m"
MAGENTA = "\033[35m"


def main():
    parser = argparse.ArgumentParser(
        prog="kryonix",
        description="Kryonix - Open-Source Multi-Agent Deep Research & Fact-Verification Engine",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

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
        choices=["economic", "fast", "standard", "deep"],
        default="standard",
        help="Research depth mode (default: standard)",
    )
    research_parser.add_argument(
        "--quiet", "-q",
        action="store_true",
        help="Minimal output (disable rich live logs)",
    )

    inspect_parser = subparsers.add_parser("inspect", help="Inspect detailed terminal logs and telemetry of a run")
    inspect_parser.add_argument(
        "run_id",
        nargs="?",
        default=None,
        help="Specific run ID to inspect (defaults to the most recent run)",
    )

    logs_parser = subparsers.add_parser("logs", help="Tail or display execution.log of a run")
    logs_parser.add_argument(
        "run_id",
        nargs="?",
        default=None,
        help="Specific run ID (defaults to the most recent run)",
    )

    args = parser.parse_args()

    if args.command == "research":
        asyncio.run(run_research_cli(args.question, mode=args.mode, depth=args.depth, verbose=not args.quiet))
    elif args.command == "inspect":
        inspect_run_cli(args.run_id)
    elif args.command == "logs":
        show_logs_cli(args.run_id)


async def run_research_cli(question: str, mode: str = "mock", depth: str = "standard", verbose: bool = True):
    settings = get_settings()
    orchestrator = ResearchOrchestrator(settings=settings)

    print()
    print(f"{BOLD}{CYAN}Kryonix Research Engine{RESET} [mode={mode}, depth={depth}]")
    print(f"{DIM}Question:{RESET} \"{question}\"")
    print()

    def on_step(step_name: str, status: str):
        if not verbose and status == "completed":
            print(f"  ✓ {step_name}")

    try:
        ctx = await orchestrator.execute(
            question,
            mode=mode,
            depth=depth,
            on_step=on_step,
            verbose=verbose,
        )

        print()
        print(f"{BOLD}{GREEN}═══ RUN COMPLETED ═══{RESET}")
        print(f"Run ID: {BOLD}{ctx.run_id}{RESET}")
        print(f"Sources: {len(ctx.sources)} | Claims: {len(ctx.claims)}")
        verified_count = sum(1 for c in ctx.claims if c.verification_status == "supported")
        insufficient_count = sum(1 for c in ctx.claims if c.verification_status in ["insufficient", "unverified"])
        print(f"Verified: {GREEN}{verified_count}{RESET} | Insufficient: {YELLOW}{insufficient_count}{RESET}")

        report_path = settings.runs_dir / ctx.run_id / "report.md"
        print(f"Report: {CYAN}{report_path}{RESET}")
        print(f"Execution Log: {DIM}{settings.runs_dir / ctx.run_id / execution.log}{RESET}")
        print()

    except Exception as e:
        print()
        print(f"{RED}Research failed: {e}{RESET}", file=sys.stderr)
        sys.exit(1)


def _get_target_run_dir(run_id: str | None) -> Path:
    settings = get_settings()
    runs_dir = settings.runs_dir
    if not runs_dir.exists():
        print(f"{RED}No runs directory found at {runs_dir}{RESET}")
        sys.exit(1)

    if run_id:
        target = runs_dir / run_id
        if not target.exists():
            print(f"{RED}Run {run_id} not found in {runs_dir}{RESET}")
            sys.exit(1)
        return target

    subdirs = sorted([d for d in runs_dir.iterdir() if d.is_dir() and d.name.startswith("run_")], key=lambda d: d.name)
    if not subdirs:
        print(f"{YELLOW}No runs found in {runs_dir}{RESET}")
        sys.exit(1)
    return subdirs[-1]


def inspect_run_cli(run_id: str | None):
    run_dir = _get_target_run_dir(run_id)
    rid = run_dir.name

    print()
    print(f"{BOLD}{CYAN}═══════════════════════════════════════════════════════════════════{RESET}")
    print(f" {BOLD}KRYONIX RUN INSPECTOR:{RESET} {CYAN}{rid}{RESET}")
    print(f"{BOLD}{CYAN}═══════════════════════════════════════════════════════════════════{RESET}")
    print()

    meta_path = run_dir / "run_metadata.json"
    if meta_path.exists():
        with open(meta_path) as f:
            meta = json.load(f)
        print(f"{BOLD}Question:{RESET} {meta.get("research_question")}")
        status_color = GREEN if meta.get("status") == "completed" else RED
        print(f"{BOLD}Status:{RESET}   {status_color}{meta.get("status", "").upper()}{RESET}  |  {BOLD}Mode:{RESET} {meta.get("mode")}  |  {BOLD}Depth:{RESET} {meta.get("depth")}")
        print(f"{BOLD}Started:{RESET}  {meta.get("created_at")}")

    plan_path = run_dir / "plan.json"
    if plan_path.exists():
        with open(plan_path) as f:
            plan = json.load(f)
        subqs = plan.get("subquestions", [])
        print()
        print(f"{BOLD}{BLUE}▶ RESEARCH PLAN SUBQUESTIONS ({len(subqs)}):{RESET}")
        for sq in subqs:
            print(f"  {CYAN}[{sq.get("id")}]{RESET} {sq.get("question")} {DIM}(Priority: {sq.get("priority")}){RESET}")

    sources_path = run_dir / "sources.json"
    if sources_path.exists():
        with open(sources_path) as f:
            sources = json.load(f)
        print()
        print(f"{BOLD}{MAGENTA}▶ RETRIEVED SOURCES ({len(sources)}):{RESET}")
        for s in sources:
            print(f"  {DIM}[{s.get("source_id")}]{RESET} {BOLD}{s.get("title")}{RESET}")
            print(f"         ↳ {DIM}{s.get("url")}{RESET}")

    claims_path = run_dir / "claims.json"
    verifs_path = run_dir / "verification.json"
    if claims_path.exists() and verifs_path.exists():
        with open(claims_path) as f:
            claims = json.load(f)
        with open(verifs_path) as f:
            verifs = json.load(f)
        v_map = {v.get("claim_id"): v for v in verifs}

        print()
        print(f"{BOLD}{YELLOW}▶ CLAIMS & FACT-VERIFICATION RESULTS ({len(claims)}):{RESET}")
        for c in claims:
            cid = c.get("claim_id")
            v = v_map.get(cid, {})
            status = v.get("status", c.get("verification_status", "unverified")).lower()
            if status == "supported":
                badge = f"{GREEN}[SUPPORTED]{RESET}"
            elif status == "contradicted":
                badge = f"{RED}[CONTRADICTED]{RESET}"
            else:
                badge = f"{YELLOW}[INSUFFICIENT]{RESET}"
            print(f"  {badge} {BOLD}{c.get("statement")}{RESET}")
            if v.get("reason"):
                print(f"         ↳ {DIM}Reason: {v.get("reason")}{RESET}")

    if meta_path.exists() and "budget_summary" in meta:
        budget = meta["budget_summary"]
        usage = budget.get("usage", {})
        print()
        print(f"{BOLD}{CYAN}▶ USAGE TELEMETRY & BUDGET:{RESET}")
        print(f"  Tokens:     {BOLD}{usage.get("tokens_input", 0):,}{RESET} in  /  {BOLD}{usage.get("tokens_output", 0):,}{RESET} out")
        print(f"  Operations: LLM Calls: {usage.get("llm_calls", 0)} | Search Calls: {usage.get("search_calls", 0)} | Verification Calls: {usage.get("verification_calls", 0)}")
        print(f"  Execution:  {usage.get("elapsed_seconds", 0)}s wall-clock duration")

    report_path = run_dir / "report.md"
    if report_path.exists():
        print()
        print(f"{BOLD}Artifact Path:{RESET} {CYAN}{report_path}{RESET}")
    print()


def show_logs_cli(run_id: str | None):
    run_dir = _get_target_run_dir(run_id)
    log_file = run_dir / "execution.log"
    if not log_file.exists():
        print(f"{YELLOW}No execution.log found for run {run_dir.name}{RESET}")
        return

    print()
    print(f"{BOLD}=== EXECUTION LOG: {run_dir.name} ==={RESET}")
    print()
    with open(log_file) as f:
        print(f.read())


if __name__ == "__main__":
    main()
