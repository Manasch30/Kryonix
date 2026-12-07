import sys
from datetime import datetime
from pathlib import Path
from typing import Any

# ANSI color codes for terminal
RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
CYAN = "\033[36m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
RED = "\033[31m"
MAGENTA = "\033[35m"
BLUE = "\033[34m"


class TerminalLogger:
    """Real-time terminal event streamer and file logger (Section 23)."""

    def __init__(self, run_id: str | None = None, log_file: Path | None = None, verbose: bool = True):
        self.run_id = run_id
        self.log_file = log_file
        self.verbose = verbose
        if self.log_file:
            self.log_file.parent.mkdir(parents=True, exist_ok=True)

    def _timestamp(self) -> str:
        return datetime.now().strftime("%H:%M:%S")

    def _write_file(self, message: str) -> None:
        if self.log_file:
            try:
                with open(self.log_file, "a") as f:
                    f.write(message + "\n")
            except Exception:
                pass

    def log_event(self, stage: str, message: str, level: str = "INFO", details: list[str] | None = None):
        ts = self._timestamp()
        plain_line = f"[{ts}] [{stage.upper()}] {message}"
        self._write_file(plain_line)

        if not self.verbose:
            return

        # Terminal color mapping
        color = CYAN
        if "plan" in stage.lower():
            color = BLUE
        elif "research" in stage.lower() or "search" in stage.lower():
            color = CYAN
        elif "evidence" in stage.lower():
            color = MAGENTA
        elif "verif" in stage.lower():
            color = YELLOW
        elif "report" in stage.lower():
            color = GREEN
        elif "error" in level.lower() or "fail" in stage.lower():
            color = RED

        if details:
            for d in details:
                self._write_file(f"    ↳ {d}")

        try:
            print(f"{DIM}[{ts}]{RESET} {color}{BOLD}[{stage.upper()}]{RESET} {message}")
            if details:
                for d in details:
                    print(f"   {DIM}↳{RESET} {d}")
            sys.stdout.flush()
        except OSError:
            pass

    def log_subquestions(self, subquestions: list[Any]):
        details = [f"{sq.id}: {sq.question} ({sq.priority})" for sq in subquestions]
        self.log_event("Planner", f"Decomposed into {len(subquestions)} bounded subquestions:", details=details)

    def log_sources_found(self, subq_id: str, sources: list[Any]):
        details = [f"{s.source_id}: {s.title} ({s.url})" for s in sources]
        self.log_event("Researcher", f"Retrieved {len(sources)} sources for {subq_id}:", details=details)

    def log_evidence_extracted(self, subq_id: str, ev_count: int, claim_count: int):
        self.log_event("Evidence", f"Extracted {ev_count} snippets & {claim_count} claims for {subq_id}")

    def log_verification_result(self, claim_id: str, statement: str, status: str, reason: str):
        st_color = GREEN if status == "supported" else (RED if status == "contradicted" else YELLOW)
        badge = f"{st_color}[{status.upper()}]{RESET}"
        short_reason = reason[:90] + "..." if len(reason) > 90 else reason
        details = [f"{badge} {statement}", f"{DIM}Reason: {short_reason}{RESET}"]
        self.log_event("Verifier", f"Evaluated {claim_id}:", details=details)

    def log_warning(self, stage: str, message: str, details: list[str] | None = None):
        self.log_event(stage, f"WARNING: {message}", level="ERROR", details=details)

    def log_budget_summary(self, budget_summary: dict[str, Any]):
        usage = budget_summary.get("usage", {})
        details = [
            f"Tokens: {usage.get("tokens_input", 0):,} in / {usage.get("tokens_output", 0):,} out",
            f"Calls: LLM={usage.get("llm_calls", 0)} | Search={usage.get("search_calls", 0)} | Verif={usage.get("verification_calls", 0)}",
            f"Wall-clock elapsed: {usage.get("elapsed_seconds", 0)}s",
        ]
        self.log_event("Budget", "Telemetry Snapshot:", details=details)
