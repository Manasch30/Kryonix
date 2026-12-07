import pytest
from kryonix.providers.base import SearchResult
from kryonix.providers.search.duckduckgo import (
    DuckDuckGoSearchProvider,
    is_blocked_source_url,
    normalize_academic_query,
)


def test_is_blocked_source_url_rejects_wikipedia_and_allows_papers():
    assert is_blocked_source_url("https://en.wikipedia.org/wiki/Creatine") is True
    assert is_blocked_source_url("https://simple.wikipedia.org/wiki/Sleep") is True
    assert is_blocked_source_url("https://www.britannica.com/science/creatine") is True
    assert is_blocked_source_url("https://pmc.ncbi.nlm.nih.gov/articles/PMC10902318/") is False
    assert is_blocked_source_url("https://arxiv.org/html/2401.00001v1") is False


def test_normalize_academic_query_strips_prefixes_and_boolean_noise():
    raw = (
        "PubMed/MEDLINE: (creatine OR creatine monohydrate) AND "
        "(sleep deprivation OR sleep restriction) AND (cognit* OR vigilance); screen RCTs"
    )
    cleaned = normalize_academic_query(raw)
    assert "PubMed" not in cleaned
    assert "(" not in cleaned
    assert "*" not in cleaned
    assert "creatine" in cleaned.lower()
    assert len(cleaned.split()) <= 8


@pytest.mark.asyncio
async def test_search_provider_prioritizes_papers_and_blocks_wikipedia(monkeypatch):
    provider = DuckDuckGoSearchProvider()

    async def fake_oa(query, limit):
        return []

    async def fake_pmc(query, limit):
        return [
            SearchResult(
                url="https://pmc.ncbi.nlm.nih.gov/articles/PMC10902318/",
                title="Single dose creatine improves cognitive performance - PMC",
                snippet="Creatine improved cognitive processing speed during sleep deprivation.",
                score=0.95,
            )
        ]

    async def fake_arxiv(query, limit):
        return []

    async def fake_crossref(query, limit):
        return []

    def fake_ddg(query, limit):
        return [
            SearchResult(url="https://en.wikipedia.org/wiki/Modafinil", title="Modafinil", snippet="...", score=0.9),
            SearchResult(url="https://nature.com/articles/s41598-024-54249-9", title="Nature Study", snippet="...", score=0.85),
        ]

    monkeypatch.setattr(provider, "_search_openalex", fake_oa)
    monkeypatch.setattr(provider, "_search_pmc", fake_pmc)
    monkeypatch.setattr(provider, "_search_arxiv", fake_arxiv)
    monkeypatch.setattr(provider, "_search_crossref", fake_crossref)
    monkeypatch.setattr(provider, "_sync_ddgs_search", fake_ddg)

    results = await provider.search("creatine sleep deprivation", limit=3)
    urls = [r.url for r in results]
    assert not any("wikipedia.org" in u for u in urls)
    assert urls[0] == "https://pmc.ncbi.nlm.nih.gov/articles/PMC10902318/"


def test_merge_dedup_collapses_arxiv_versions_and_allows_pdfs():
    buckets = [[
        SearchResult(url="https://arxiv.org/html/2604.19705", title="Paper", snippet="s", score=0.95),
        SearchResult(url="https://arxiv.org/html/2604.19705v2", title="Paper v2", snippet="s", score=0.94),
        SearchResult(url="https://arxiv.org/pdf/2105.00001", title="Old ArXiv PDF", snippet="s", score=0.90),
    ]]
    merged = DuckDuckGoSearchProvider._merge_dedup(buckets, limit=5)
    assert len(merged) == 2
    assert merged[0].url == "https://arxiv.org/html/2604.19705"
    assert merged[1].url == "https://arxiv.org/pdf/2105.00001"


@pytest.mark.asyncio
async def test_openalex_passes_configured_api_key(monkeypatch):
    seen_params = []

    class _FakeResp:
        status_code = 200

        def json(self):
            return {"results": []}

    class _FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, url, params=None):
            seen_params.append(params or {})
            return _FakeResp()

    monkeypatch.setattr("kryonix.providers.search.duckduckgo.httpx.AsyncClient", lambda **kw: _FakeClient())

    provider = DuckDuckGoSearchProvider(openalex_api_key="oa-test-key")
    await provider._search_openalex("Raft PBFT consensus", limit=3)
    assert len(seen_params) >= 1
    assert seen_params[0]["api_key"] == "oa-test-key"
