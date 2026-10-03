import pytest
from cryonix.providers.base import Message
from cryonix.providers.llm.mock import MockLLMProvider
from cryonix.providers.search.mock import MockSearchProvider
from cryonix.providers.source.mock import MockSourceFetchProvider


@pytest.mark.asyncio
async def test_mock_llm_planner_response():
    provider = MockLLMProvider()
    messages = [
        Message(role="system", content="You are the Cryonix Planner Agent. Decompose into research plan."),
        Message(role="user", content="Research topic X"),
    ]
    resp = await provider.generate(messages, model="mock-model", max_tokens=1000)
    assert resp.content
    assert "subquestions" in resp.content
    assert resp.usage.total_tokens > 0


@pytest.mark.asyncio
async def test_mock_search_provider():
    searcher = MockSearchProvider()
    results = await searcher.search("system design benchmarks", limit=3)
    assert len(results) == 3
    assert results[0].url.startswith("http")
    assert results[0].title != ""


@pytest.mark.asyncio
async def test_mock_source_fetcher_canonicalization():
    fetcher = MockSourceFetchProvider()
    url = "https://docs.official.org/arch?utm_source=twitter&ref=blog#heading"
    fetched = await fetcher.fetch(url)
    assert fetched.url == url
    assert "utm_source" not in fetched.canonical_url
    assert "Official Architectural Specification" in fetched.title
    assert len(fetched.text) > 0
