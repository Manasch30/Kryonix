import json
import pytest
from kryonix.agents.researcher import ResearchAgent
from kryonix.budgets.manager import BudgetManager
from kryonix.config.settings import KryonixSettings
from kryonix.domain.models.plan import SubQuestion
from kryonix.orchestration.pipeline import ResearchOrchestrator
from kryonix.providers.base import FetchedSource, SearchResult
from kryonix.providers.llm.mock import MockLLMProvider
from kryonix.providers.search.duckduckgo import DuckDuckGoSearchProvider


@pytest.mark.asyncio
async def test_search_provider_records_errors_instead_of_silent_pass(monkeypatch):
    provider = DuckDuckGoSearchProvider()

    class _FakeResp:
        def __init__(self, code):
            self.status_code = code
            self.text = ""

        def json(self):
            return {}

    class _FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, url, params=None):
            if "openalex" in url:
                return _FakeResp(429)
            return _FakeResp(503)

    monkeypatch.setattr("kryonix.providers.search.duckduckgo.httpx.AsyncClient", lambda **kw: _FakeClient())

    def _boom(*args, **kwargs):
        raise RuntimeError("DDG rate limited")

    monkeypatch.setattr("kryonix.providers.search.duckduckgo.DDGS", _boom)

    res = await provider.search("Raft vs PBFT latency", limit=2)
    assert res == []
    assert any("OpenAlex rate-limited" in e for e in provider.last_errors)
    assert any("PMC esearch returned HTTP 503" in e for e in provider.last_errors)
    assert any("arXiv search returned HTTP 503" in e for e in provider.last_errors)
    assert any("DuckDuckGo search failed" in e for e in provider.last_errors)


@pytest.mark.asyncio
async def test_researcher_flags_fetch_failures_and_skips_inaccessible_sources():
    class _BrokenSearch:
        last_errors = ["OpenAlex rate-limited (HTTP 429 daily budget exceeded without API key)"]

        async def search(self, query: str, *, limit: int = 5):
            return [
                SearchResult(url="https://dead.example.com/paper", title="Dead", snippet="short", score=0.9),
                SearchResult(
                    url="https://paywall.example.com/paper",
                    title="Paywalled Paper",
                    snippet="Peer-reviewed benchmark measuring Raft latency vs PBFT latency across 5-node clusters in detail.",
                    score=0.85,
                ),
            ]

    class _BrokenFetcher:
        async def fetch(self, url: str, *, timeout_seconds=None):
            return FetchedSource(
                url=url,
                canonical_url=url,
                title=url,
                text="",
                status_code=403,
                error="HTTP 403",
            )

    agent = ResearchAgent(
        "ResearchAgent",
        "Fetch",
        MockLLMProvider(),
        BudgetManager(),
        "mock",
        _BrokenSearch(),
        _BrokenFetcher(),
    )
    sq = SubQuestion(id="sq-1", question="Raft vs PBFT", priority="high", search_strategy=["Raft PBFT"])
    sources = await agent.research_subquestion(sq, existing_urls=set(), limit=2)

    assert len(sources) == 1
    assert sources[0].url == "https://paywall.example.com/paper"
    assert any("OpenAlex rate-limited" in w for w in agent.last_warnings)
    assert any("skipped inaccessible source" in w for w in agent.last_warnings)
    assert any("degraded to search abstract snippet" in w for w in agent.last_warnings)


@pytest.mark.asyncio
async def test_pipeline_reports_zero_source_diagnostics_without_hallucinating(tmp_path):
    class _EmptySearch:
        last_errors = ["DuckDuckGo search failed (RuntimeError: blocked)"]

        async def search(self, query: str, *, limit: int = 5):
            return []

    class _EmptyFetcher:
        async def fetch(self, url: str, *, timeout_seconds=None):
            return FetchedSource(url=url, canonical_url=url, title=url, text="", status_code=404, error="HTTP 404")

    settings = KryonixSettings(KRYONIX_MODE="mock", RUNS_DIR=tmp_path / "runs")
    orch = ResearchOrchestrator(
        settings=settings,
        llm_provider=MockLLMProvider(),
        search_provider=_EmptySearch(),
        source_fetcher=_EmptyFetcher(),
    )
    ctx = await orch.execute("Raft vs PBFT consensus latency", mode="mock", depth="economic")

    assert ctx.status == "completed"
    assert len(ctx.sources) == 0
    assert any("CRITICAL: Zero accessible sources" in w for w in ctx.warnings)
    assert any("DuckDuckGo search failed" in w for w in ctx.warnings)
    assert "Pipeline Diagnostic" in ctx.report.markdown_content
    assert "No verifiable claims were extracted" in ctx.report.markdown_content

    run_dir = tmp_path / "runs" / ctx.run_id
    meta = json.loads((run_dir / "run_metadata.json").read_text())
    assert len(meta["warnings"]) >= 2
    log_text = (run_dir / "execution.log").read_text()
    assert "WARNING:" in log_text
