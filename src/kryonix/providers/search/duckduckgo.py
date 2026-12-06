import asyncio
import re
from urllib.parse import quote
import httpx
from ddgs import DDGS
from kryonix.providers.base import SearchResult


def _reconstruct_openalex_abstract(inverted_index: dict[str, list[int]] | None) -> str:
    """Reconstruct plain-text abstract from OpenAlex abstract_inverted_index."""
    if not inverted_index:
        return ""
    words: dict[int, str] = {}
    for word, positions in inverted_index.items():
        for pos in positions:
            words[pos] = word
    return " ".join(words[idx] for idx in sorted(words))


def _pick_fulltext_url(work: dict) -> tuple[str, int]:
    """Pick the most scrape-friendly full-text HTML URL from OpenAlex work metadata.

    Returns (url, tier) where lower tier = better full-text availability.
    """
    pmcid = (work.get("ids") or {}).get("pmcid") or ""
    if pmcid:
        pmc_num = pmcid.rstrip("/").split("/")[-1]
        if not pmc_num.upper().startswith("PMC"):
            pmc_num = f"PMC{pmc_num}"
        return f"https://pmc.ncbi.nlm.nih.gov/articles/{pmc_num}/", 1

    locations = work.get("locations") or []
    for loc in locations:
        landing = loc.get("landing_page_url") or ""
        if "pmc.ncbi.nlm.nih.gov/articles/" in landing or "ncbi.nlm.nih.gov/pmc/articles/" in landing:
            return landing, 1
        if "arxiv.org/abs/" in landing or "arxiv.org/html/" in landing:
            return landing.replace("/abs/", "/html/"), 1

    for loc in locations:
        if loc.get("is_oa"):
            landing = loc.get("landing_page_url") or ""
            if landing and not landing.lower().endswith(".pdf") and "doi.org/" not in landing and "pubmed.ncbi.nlm.nih.gov" not in landing:
                return landing, 2

    oa_url = (work.get("open_access") or {}).get("oa_url") or ""
    if oa_url and not oa_url.lower().endswith(".pdf") and "doi.org/" not in oa_url:
        return oa_url, 2

    primary = (work.get("primary_location") or {}).get("landing_page_url") or ""
    fallback = primary or work.get("doi") or work.get("id") or ""
    return fallback, 3


class DuckDuckGoSearchProvider:
    """Live web search provider powered by DuckDuckGo with OpenAlex & Wikipedia fallbacks (Section 11)."""

    def __init__(self, max_retries: int = 2):
        self.max_retries = max_retries
        self.call_count = 0

    def _sync_ddgs_search(self, query: str, limit: int) -> list[SearchResult]:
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

    async def _search_openalex(self, query: str, limit: int) -> list[SearchResult]:
        results: list[SearchResult] = []
        headers = {"User-Agent": "KryonixResearchBot/0.1 (mailto:research@kryonix.local)"}
        try:
            async with httpx.AsyncClient(headers=headers, timeout=10.0) as client:
                works = []
                per_page = max(limit * 4, 10)
                for oa_filter in ("is_oa:true,has_fulltext:true", "is_oa:true", "has_abstract:true"):
                    resp = await client.get(
                        "https://api.openalex.org/works",
                        params={"search": query, "filter": oa_filter, "per-page": per_page},
                    )
                    if resp.status_code == 200:
                        works = resp.json().get("results", [])
                        if works:
                            break

                candidates: list[tuple[int, int, SearchResult]] = []
                for idx, work in enumerate(works):
                    url, tier = _pick_fulltext_url(work)
                    title = work.get("title") or ""
                    abstract = _reconstruct_openalex_abstract(work.get("abstract_inverted_index"))
                    snippet = abstract[:3000] if abstract else f"Published {work.get('publication_year', '')} scholarly work."
                    if url and title:
                        candidates.append((
                            tier,
                            idx,
                            SearchResult(
                                url=url,
                                title=title,
                                snippet=snippet,
                                score=round(0.95 - (idx * 0.03), 2),
                            ),
                        ))
                candidates.sort(key=lambda item: (item[0], item[1]))
                results = [item[2] for item in candidates[:limit]]
        except Exception:
            pass
        return results

    async def _search_wikipedia(self, query: str, limit: int) -> list[SearchResult]:
        results: list[SearchResult] = []
        headers = {"User-Agent": "KryonixResearchBot/0.1"}
        try:
            async with httpx.AsyncClient(headers=headers, timeout=10.0) as client:
                resp = await client.get(
                    "https://en.wikipedia.org/w/api.php",
                    params={
                        "action": "query",
                        "list": "search",
                        "srsearch": query,
                        "format": "json",
                        "srlimit": limit,
                    },
                )
                if resp.status_code != 200:
                    return results
                for idx, item in enumerate(resp.json().get("query", {}).get("search", [])):
                    title = item.get("title") or ""
                    raw_snippet = item.get("snippet") or ""
                    clean_snippet = re.sub(r"<[^>]+>", "", raw_snippet).strip()
                    if title:
                        url = f"https://en.wikipedia.org/wiki/{quote(title.replace(' ', '_'))}"
                        results.append(
                            SearchResult(
                                url=url,
                                title=f"{title} - Wikipedia",
                                snippet=clean_snippet,
                                score=round(0.90 - (idx * 0.05), 2),
                            )
                        )
        except Exception:
            pass
        return results

    async def search(self, query: str, *, limit: int = 5) -> list[SearchResult]:
        self.call_count += 1
        results = await asyncio.to_thread(self._sync_ddgs_search, query, limit)
        if results:
            return results

        # Fallback when DuckDuckGo is rate-limited or returns 0 results:
        # interleave OpenAlex (peer-reviewed OA) and Wikipedia (scrape-friendly)
        oa_results, wiki_results = await asyncio.gather(
            self._search_openalex(query, limit),
            self._search_wikipedia(query, limit),
        )
        combined: list[SearchResult] = []
        for i in range(max(len(oa_results), len(wiki_results))):
            if i < len(oa_results):
                combined.append(oa_results[i])
            if i < len(wiki_results):
                combined.append(wiki_results[i])
        return combined[:limit]
