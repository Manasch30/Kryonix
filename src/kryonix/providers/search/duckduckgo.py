import asyncio
from ddgs import DDGS
from kryonix.providers.base import SearchResult


class DuckDuckGoSearchProvider:
    """Live web search provider powered by DuckDuckGo (Section 11)."""

    def __init__(self, max_retries: int = 2):
        self.max_retries = max_retries
        self.call_count = 0

    async def search(self, query: str, *, limit: int = 5) -> list[SearchResult]:
        self.call_count += 1

        def _sync_search() -> list[SearchResult]:
            results: list[SearchResult] = []
            try:
                with DDGS() as ddgs:
                    raw_results = list(ddgs.text(query, max_results=limit))
                    for idx, r in enumerate(raw_results):
                        url = r.get("href") or r.get("link") or ""
                        title = r.get("title") or ""
                        body = r.get("body") or r.get("snippet") or ""
                        if url:
                            results.append(
                                SearchResult(
                                    url=url,
                                    title=title,
                                    snippet=body,
                                    score=round(1.0 - (idx * 0.05), 2),
                                )
                            )
            except Exception:
                pass
            return results

        return await asyncio.to_thread(_sync_search)
