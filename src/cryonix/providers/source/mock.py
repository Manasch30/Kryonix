import urllib.parse
from cryonix.providers.base import FetchedSource


class MockSourceFetchProvider:
    """Deterministic mock source fetcher with URL canonicalization."""

    def __init__(self):
        self.fetch_count = 0

    def canonicalize_url(self, url: str) -> str:
        """Normalize URL by stripping tracking queries and fragments (Section 66A.5)."""
        parsed = urllib.parse.urlparse(url)
        # Filter common tracking parameters
        clean_query = "&".join(
            q for q in parsed.query.split("&")
            if not any(q.lower().startswith(prefix) for prefix in ["utm_", "ref=", "fbclid=", "gclid="])
        ) if parsed.query else ""
        return urllib.parse.urlunparse((
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            parsed.path.rstrip("/") or "/",
            "",
            clean_query,
            "",
        ))

    async def fetch(self, url: str, *, timeout_seconds: int = 10) -> FetchedSource:
        self.fetch_count += 1
        canon_url = self.canonicalize_url(url)

        if "arch" in url:
            text = (
                "Approach X incorporates bounded task scheduling and strict memory caps. "
                "By decoupling retrieval from unbounded recursion, memory utilization is reduced by 40% compared to recursive baselines. "
                "All operations are subject to a central budget manager."
            )
            title = "Official Architectural Specification & Core Mechanics"
        elif "arxiv" in url:
            text = (
                "In our comprehensive benchmark across 500 evaluation runs, Approach Y demonstrated superior peak throughput "
                "in unconstrained network configurations. However, Approach Y required 2.5x greater token overhead. "
                "In contrast, Approach X achieved comparable accuracy within strict resource bounds."
            )
            title = "Comparative Systems Benchmark: Approach X vs Approach Y"
        elif "resilience" in url:
            text = (
                "Resilience testing revealed conflicting outcomes. In simulated 30-second network splits, "
                "Approach X safely halted execution when budgets expired, avoiding runaway spend. "
                "Independent replications showed differing recovery rates depending on socket timeouts."
            )
            title = "Distributed Systems Resilience and Partition Fault Tolerance"
        else:
            text = "General academic reference detailing evidence-first multi-agent systems and claim validation principles."
            title = "Methodological Foundations for Fact-Verification"

        return FetchedSource(
            url=url,
            canonical_url=canon_url,
            title=title,
            text=text,
            status_code=200,
        )
