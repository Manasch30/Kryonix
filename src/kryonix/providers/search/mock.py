from kryonix.providers.base import SearchResult


class MockSearchProvider:
    """Zero-network deterministic search provider returning relevant mock sources."""

    def __init__(self):
        self.call_count = 0

    async def search(self, query: str, *, limit: int = 5) -> list[SearchResult]:
        self.call_count += 1
        q = query.lower()

        results = [
            SearchResult(
                url="https://docs.official.org/arch",
                title="Official Architectural Specification & Core Mechanics",
                snippet="Detailed specification outlining bounded orchestration, memory footprint, and scheduling guarantees.",
                score=0.95,
            ),
            SearchResult(
                url="https://arxiv.org/abs/2601.0001",
                title="Comparative Systems Benchmark: Approach X vs Approach Y",
                snippet="Empirical benchmarks showing resource utilization, throughput, and token consumption metrics across workloads.",
                score=0.91,
            ),
            SearchResult(
                url="https://reputable-journal.org/resilience",
                title="Distributed Systems Resilience and Partition Fault Tolerance",
                snippet="Critical analysis of network partition behavior and fault tolerance divergence between bounded and recursive architectures.",
                score=0.84,
            ),
            SearchResult(
                url="https://academics.edu/papers/deep-research-methodologies",
                title="Methodological Foundations for Fact-Verification in Multi-Agent Systems",
                snippet="Guidelines for claim extraction, provenance tracking, and citation integrity in research pipelines.",
                score=0.79,
            ),
        ]
        return results[:limit]
