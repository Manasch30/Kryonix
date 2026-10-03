import asyncio
import time
from typing import Any
from pydantic import BaseModel, Field


class BudgetExhaustedError(Exception):
    """Raised when an operation would exceed the configured run budget."""

    def __init__(self, operation: str, current: int, limit: int):
        self.operation = operation
        self.current = current
        self.limit = limit
        super().__init__(
            f"Budget exhausted for '{operation}': current usage {current} reached limit {limit}. Stopping gracefully."
        )


class BudgetUsage(BaseModel):
    """Telemetry snapshot of budget consumption (Section 66A.1)."""

    llm_calls: int = 0
    search_calls: int = 0
    source_fetches: int = 0
    verification_calls: int = 0
    retries: int = 0
    tokens_input: int = 0
    tokens_output: int = 0
    cache_hits: int = 0
    cache_misses: int = 0
    elapsed_seconds: float = 0.0


class BudgetManager:
    """Thread-safe centralized budget manager enforcing hard ceilings (Section 66A.1)."""

    def __init__(
        self,
        max_llm_calls: int = 15,
        max_search_calls: int = 12,
        max_source_fetches: int = 20,
        max_sources: int = 20,
        max_subquestions: int = 5,
        max_verification_calls: int = 5,
        max_retries_per_request: int = 2,
        max_concurrency: int = 3,
        max_run_seconds: int = 120,
    ):
        self.max_llm_calls = max_llm_calls
        self.max_search_calls = max_search_calls
        self.max_source_fetches = max_source_fetches
        self.max_sources = max_sources
        self.max_subquestions = max_subquestions
        self.max_verification_calls = max_verification_calls
        self.max_retries_per_request = max_retries_per_request
        self.max_concurrency = max_concurrency
        self.max_run_seconds = max_run_seconds

        self._usage = BudgetUsage()
        self._start_time = time.monotonic()
        self._lock = asyncio.Lock()

    def _check_timeout(self) -> None:
        elapsed = time.monotonic() - self._start_time
        if elapsed > self.max_run_seconds:
            raise BudgetExhaustedError("run_time", int(elapsed), self.max_run_seconds)

    async def can_execute(self, operation: str) -> bool:
        """Check if an operation can be performed without exhausting budget."""
        async with self._lock:
            self._check_timeout()
            if operation == "llm" and self._usage.llm_calls >= self.max_llm_calls:
                return False
            if operation == "search" and self._usage.search_calls >= self.max_search_calls:
                return False
            if operation == "source_fetch" and self._usage.source_fetches >= self.max_source_fetches:
                return False
            if operation == "verification" and self._usage.verification_calls >= self.max_verification_calls:
                return False
            return True

    async def reserve(self, operation: str) -> None:
        """Pre-reserve budget for an operation; raise BudgetExhaustedError if ceiling reached."""
        async with self._lock:
            self._check_timeout()
            if operation == "llm":
                if self._usage.llm_calls >= self.max_llm_calls:
                    raise BudgetExhaustedError("llm", self._usage.llm_calls, self.max_llm_calls)
                self._usage.llm_calls += 1
            elif operation == "search":
                if self._usage.search_calls >= self.max_search_calls:
                    raise BudgetExhaustedError("search", self._usage.search_calls, self.max_search_calls)
                self._usage.search_calls += 1
            elif operation == "source_fetch":
                if self._usage.source_fetches >= self.max_source_fetches:
                    raise BudgetExhaustedError("source_fetch", self._usage.source_fetches, self.max_source_fetches)
                self._usage.source_fetches += 1
            elif operation == "verification":
                if self._usage.verification_calls >= self.max_verification_calls:
                    raise BudgetExhaustedError("verification", self._usage.verification_calls, self.max_verification_calls)
                self._usage.verification_calls += 1
            elif operation == "retry":
                self._usage.retries += 1

    async def record_tokens(self, tokens_in: int = 0, tokens_out: int = 0) -> None:
        """Record input and output tokens consumed."""
        async with self._lock:
            self._usage.tokens_input += tokens_in
            self._usage.tokens_output += tokens_out

    async def record_cache_hit(self) -> None:
        """Record a successful cache hit."""
        async with self._lock:
            self._usage.cache_hits += 1

    async def record_cache_miss(self) -> None:
        """Record a cache miss."""
        async with self._lock:
            self._usage.cache_misses += 1

    def get_summary(self) -> dict[str, Any]:
        """Get real-time snapshot of budget consumption and remaining allocation."""
        elapsed = round(time.monotonic() - self._start_time, 2)
        self._usage.elapsed_seconds = elapsed
        return {
            "usage": self._usage.model_dump(),
            "limits": {
                "max_llm_calls": self.max_llm_calls,
                "max_search_calls": self.max_search_calls,
                "max_source_fetches": self.max_source_fetches,
                "max_verification_calls": self.max_verification_calls,
                "max_run_seconds": self.max_run_seconds,
            },
            "remaining": {
                "llm_calls": max(0, self.max_llm_calls - self._usage.llm_calls),
                "search_calls": max(0, self.max_search_calls - self._usage.search_calls),
                "source_fetches": max(0, self.max_source_fetches - self._usage.source_fetches),
                "verification_calls": max(0, self.max_verification_calls - self._usage.verification_calls),
            },
        }
