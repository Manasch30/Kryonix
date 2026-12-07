import asyncio
import re
import xml.etree.ElementTree as ET
from typing import Any
from urllib.parse import urlparse
import httpx
from ddgs import DDGS
from kryonix.providers.base import SearchResult

_BLOCKED_DOMAINS: tuple[str, ...] = (
    "wikipedia.org",
    "wikimedia.org",
    "wikidata.org",
    "wikiversity.org",
    "wikibooks.org",
    "britannica.com",
    "quora.com",
    "reddit.com",
    "fandom.com",
    "pinterest.com",
    "youtube.com",
    "tiktok.com",
    "facebook.com",
    "instagram.com",
)

_ACADEMIC_HOSTS: tuple[str, ...] = (
    "pmc.ncbi.nlm.nih.gov",
    "pubmed.ncbi.nlm.nih.gov",
    "ncbi.nlm.nih.gov/pmc",
    "europepmc.org",
    "arxiv.org",
    "biorxiv.org",
    "medrxiv.org",
    "nature.com",
    "science.org",
    "sciencedirect.com",
    "springer.com",
    "link.springer.com",
    "ieee.org",
    "ieeexplore.ieee.org",
    "dl.acm.org",
    "plos.org",
    "frontiersin.org",
    "mdpi.com",
    "openreview.net",
    "aclanthology.org",
    "proceedings.mlr.press",
    "usenix.org",
    "vldb.org",
    "doi.org",
    "oup.com",
    "thelancet.com",
    "bmj.com",
    "nejm.org",
    "jamanetwork.com",
)

_QUERY_STOPWORDS: set[str] = {
    "the", "and", "for", "with", "from", "that", "this", "into", "during", "under",
    "between", "versus", "what", "how", "which", "when", "where", "using", "used",
    "study", "studies", "evidence", "empirical", "research", "review", "literature",
    "search", "check", "extract", "include", "compare", "comparing", "identify",
}


def canonical_source_key(url: str) -> str:
    """Normalize URL scheme, trailing slashes, and arXiv version suffixes for deduplication."""
    parsed = urlparse(url.strip())
    path = re.sub(r"v\d+$", "", parsed.path.rstrip("/")) if "arxiv.org" in (parsed.hostname or "").lower() else parsed.path.rstrip("/")
    return f"{(parsed.hostname or '').lower()}{path}"


def is_blocked_source_url(url: str) -> bool:
    """Return True if the URL belongs to Wikipedia, general encyclopedias, or social/forum sites."""
    if not url:
        return True
    host = (urlparse(url).hostname or "").lower()
    return any(host == dom or host.endswith(f".{dom}") for dom in _BLOCKED_DOMAINS)


def _is_academic_url(url: str) -> bool:
    url_lower = (url or "").lower()
    return any(host in url_lower for host in _ACADEMIC_HOSTS) or ".edu/" in url_lower


def normalize_academic_query(query: str, max_terms: int = 8) -> str:
    """Strip planner database prefixes, Boolean operators, wildcards, and prose instructions."""
    cleaned = re.sub(
        r"^(?:PubMed(?:/MEDLINE)?|MEDLINE|Google Scholar|ClinicalTrials\.gov|ICTRP|arXiv|OpenAlex|Search for|Review|Extract|Check|Screen for|Include)\s*:\s*",
        "",
        query.strip(),
        flags=re.IGNORECASE,
    )
    cleaned = cleaned.split(";")[0]
    cleaned = re.sub(r"[()*\"/]+", " ", cleaned)
    cleaned = re.sub(r"\b(?:AND|OR|NOT)\b", " ", cleaned)
    seen: set[str] = set()
    kept: list[str] = []
    for tok in cleaned.split():
        tl = tok.lower().strip(",.:")
        if len(tl) <= 1 or tl in seen:
            continue
        seen.add(tl)
        kept.append(tok.strip(",.:"))
        if len(kept) >= max_terms:
            break
    return " ".join(kept) or query.strip()


def _keyword_overlap_score(query: str, text: str) -> float:
    terms = {t.lower() for t in re.findall(r"[a-zA-Z0-9-]{3,}", query) if t.lower() not in _QUERY_STOPWORDS}
    if not terms:
        return 0.5
    text_lower = (text or "").lower()
    hits = sum(1 for term in terms if term in text_lower)
    return hits / len(terms)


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
            landing = loc.get("landing_page_url") or loc.get("pdf_url") or ""
            if landing and "doi.org/" not in landing and "pubmed.ncbi.nlm.nih.gov" not in landing:
                return landing, 2

    oa_url = (work.get("open_access") or {}).get("oa_url") or ""
    if oa_url and "doi.org/" not in oa_url:
        return oa_url, 2

    primary = (work.get("primary_location") or {}).get("landing_page_url") or ""
    fallback = primary or work.get("doi") or work.get("id") or ""
    return fallback, 3


class DuckDuckGoSearchProvider:
    """Academic-first research search provider (PMC, arXiv, OpenAlex, Crossref, and filtered DDG; zero Wikipedia)."""

    def __init__(self, max_retries: int = 2, openalex_api_key: str | None = None):
        self.max_retries = max_retries
        self.openalex_api_key = (openalex_api_key or "").strip().strip('"').strip("'") or None
        self.call_count = 0
        self.last_errors: list[str] = []
        self._headers = {"User-Agent": "KryonixResearchBot/0.1 (mailto:research@kryonix.local)"}

    def _record_error(self, msg: str) -> None:
        if msg not in self.last_errors:
            self.last_errors.append(msg)

    def _sync_ddgs_search(self, query: str, limit: int) -> list[SearchResult]:
        results: list[SearchResult] = []
        filtered_query = f"{query} -site:wikipedia.org -site:wikimedia.org -site:britannica.com"
        try:
            with DDGS() as ddgs:
                raw_results = list(ddgs.text(filtered_query, max_results=max(limit * 2, 6)))
                for idx, r in enumerate(raw_results):
                    url = r.get("href") or r.get("link") or ""
                    if is_blocked_source_url(url):
                        continue
                    title = r.get("title") or ""
                    body = r.get("body") or r.get("snippet") or ""
                    ov = _keyword_overlap_score(query, f"{title} {body}")
                    bonus = 0.08 if _is_academic_url(url) else 0.0
                    results.append(
                        SearchResult(
                            url=url,
                            title=title,
                            snippet=body,
                            score=round(max(0.1, min(0.95, 0.62 + (0.25 * ov) + bonus - (idx * 0.02))), 2),
                        )
                    )
        except Exception as e:
            self._record_error(f"DuckDuckGo search failed ({type(e).__name__}: {e})")
        results.sort(key=lambda r: -r.score)
        return results[:limit]

    async def _search_pmc(self, query: str, limit: int) -> list[SearchResult]:
        results: list[SearchResult] = []
        try:
            async with httpx.AsyncClient(headers=self._headers, timeout=8.0) as client:
                esearch = await client.get(
                    "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi",
                    params={"db": "pmc", "term": query, "retmode": "json", "retmax": max(limit * 2, 6), "sort": "relevance"},
                )
                if esearch.status_code != 200:
                    self._record_error(f"PMC esearch returned HTTP {esearch.status_code}")
                    return results
                ids = esearch.json().get("esearchresult", {}).get("idlist", [])
                if not ids:
                    return results

                esum = await client.get(
                    "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi",
                    params={"db": "pmc", "id": ",".join(ids), "retmode": "json"},
                )
                if esum.status_code != 200:
                    self._record_error(f"PMC esummary returned HTTP {esum.status_code}")
                    return results
                summary_map = esum.json().get("result", {})
                for idx, pid in enumerate(ids):
                    item = summary_map.get(pid, {})
                    title = item.get("title") or ""
                    if not title:
                        continue
                    journal = item.get("fulljournalname") or item.get("source") or "PubMed Central"
                    pubdate = item.get("pubdate") or ""
                    ov = _keyword_overlap_score(query, title)
                    if ov < 0.25:
                        continue
                    results.append(
                        SearchResult(
                            url=f"https://pmc.ncbi.nlm.nih.gov/articles/PMC{pid}/",
                            title=f"{title} - PMC",
                            snippet=f"{journal} ({pubdate}). {title}".strip(),
                            score=round(min(0.99, 0.70 + (0.28 * ov) - (idx * 0.02)), 2),
                        )
                    )
        except Exception as e:
            self._record_error(f"PMC search failed ({type(e).__name__}: {e})")
        return results[:limit]

    async def _search_arxiv(self, query: str, limit: int) -> list[SearchResult]:
        results: list[SearchResult] = []
        terms = [t for t in re.findall(r"[a-zA-Z0-9]{2,}", query) if t.lower() not in _QUERY_STOPWORDS]
        if not terms:
            return results
        # Preserve original query order so short acronyms (Raft, PBFT, HNSW, KEDA, RAG) stay front-loaded
        ordered_terms = list(dict.fromkeys(terms))
        candidates_queries = [" AND ".join(f"all:{t}" for t in ordered_terms[:4])]
        if len(ordered_terms) >= 3:
            candidates_queries.append(" AND ".join(f"all:{t}" for t in ordered_terms[:2]))

        try:
            async with httpx.AsyncClient(headers=self._headers, timeout=8.0) as client:
                entries: list[ET.Element] = []
                ns = {"a": "http://www.w3.org/2005/Atom"}
                for ax_q in candidates_queries:
                    resp = await client.get(
                        "https://export.arxiv.org/api/query",
                        params={
                            "search_query": ax_q,
                            "max_results": max(limit * 2, 6),
                            "sortBy": "relevance",
                            "sortOrder": "descending",
                        },
                    )
                    if resp.status_code != 200:
                        self._record_error(f"arXiv search returned HTTP {resp.status_code}")
                        continue
                    root = ET.fromstring(resp.text)
                    entries = root.findall("a:entry", ns)
                    if entries:
                        break

                for idx, entry in enumerate(entries):
                    raw_id = (entry.findtext("a:id", namespaces=ns) or "").strip()
                    title = " ".join((entry.findtext("a:title", namespaces=ns) or "").split())
                    summary = " ".join((entry.findtext("a:summary", namespaces=ns) or "").split())
                    if not raw_id or not title:
                        continue
                    ov = _keyword_overlap_score(query, f"{title} {summary}")
                    if ov < 0.50:
                        continue
                    url = raw_id.replace("http://", "https://").replace("/abs/", "/html/")
                    results.append(
                        SearchResult(
                            url=url,
                            title=f"{title} - arXiv",
                            snippet=summary[:3000],
                            score=round(min(0.98, 0.65 + (0.30 * ov) - (idx * 0.02)), 2),
                        )
                    )
        except Exception as e:
            self._record_error(f"arXiv search failed ({type(e).__name__}: {e})")
        return results[:limit]

    async def _search_openalex(self, query: str, limit: int) -> list[SearchResult]:
        results: list[SearchResult] = []
        try:
            async with httpx.AsyncClient(headers=self._headers, timeout=8.0) as client:
                works = []
                per_page = max(limit * 3, 10)
                filters = ("is_oa:true,has_fulltext:true", "has_abstract:true")
                for oa_filter in filters:
                    params: dict[str, Any] = {
                        "search": query,
                        "filter": oa_filter,
                        "mailto": "research@kryonix.local",
                        "per-page": per_page,
                    }
                    if self.openalex_api_key:
                        params["api_key"] = self.openalex_api_key
                    resp = await client.get("https://api.openalex.org/works", params=params)
                    if resp.status_code == 429:
                        hint = "API key quota exhausted" if self.openalex_api_key else "daily budget exceeded without API key"
                        self._record_error(f"OpenAlex rate-limited (HTTP 429 {hint})")
                        return results
                    if resp.status_code >= 400:
                        self._record_error(f"OpenAlex returned HTTP {resp.status_code}")
                        break
                    if resp.status_code == 200:
                        works = resp.json().get("results", [])
                        if works:
                            break

                candidates: list[tuple[int, float, SearchResult]] = []
                for idx, work in enumerate(works):
                    url, tier = _pick_fulltext_url(work)
                    if is_blocked_source_url(url):
                        continue
                    title = work.get("title") or ""
                    abstract = _reconstruct_openalex_abstract(work.get("abstract_inverted_index"))
                    snippet = abstract[:3000] if abstract else f"Published {work.get('publication_year', '')} scholarly work."
                    ov = _keyword_overlap_score(query, f"{title} {snippet}")
                    if title:
                        candidates.append((
                            tier,
                            -ov,
                            SearchResult(
                                url=url,
                                title=title,
                                snippet=snippet,
                                score=round(min(0.98, 0.70 + (0.25 * ov) - (idx * 0.02)), 2),
                            ),
                        ))
                candidates.sort(key=lambda item: (item[0], item[1]))
                results = [item[2] for item in candidates[:limit]]
        except Exception as e:
            self._record_error(f"OpenAlex search failed ({type(e).__name__}: {e})")
        return results

    async def _search_crossref(self, query: str, limit: int) -> list[SearchResult]:
        results: list[SearchResult] = []
        try:
            async with httpx.AsyncClient(headers=self._headers, timeout=8.0) as client:
                resp = await client.get(
                    "https://api.crossref.org/works",
                    params={
                        "query": query,
                        "rows": max(limit * 2, 6),
                        "mailto": "research@kryonix.local",
                    },
                )
                if resp.status_code != 200:
                    self._record_error(f"Crossref returned HTTP {resp.status_code}")
                    return results
                for idx, item in enumerate(resp.json().get("message", {}).get("items", [])):
                    url = item.get("URL") or ""
                    titles = item.get("title") or []
                    title = titles[0] if titles else ""
                    if not url or not title or is_blocked_source_url(url):
                        continue
                    raw_abs = item.get("abstract") or ""
                    clean_abs = re.sub(r"<[^>]+>", " ", raw_abs)
                    clean_abs = re.sub(r"\s+", " ", clean_abs).strip()
                    ov = _keyword_overlap_score(query, f"{title} {clean_abs}")
                    if ov < 0.30:
                        continue
                    journal = (item.get("container-title") or ["Peer-reviewed article"])[0]
                    snippet = clean_abs[:3000] if clean_abs else f"{journal}: {title}"
                    results.append(
                        SearchResult(
                            url=url,
                            title=title,
                            snippet=snippet,
                            score=round(min(0.92, 0.60 + (0.28 * ov) - (idx * 0.02)), 2),
                        )
                    )
        except Exception as e:
            self._record_error(f"Crossref search failed ({type(e).__name__}: {e})")
        return results[:limit]

    @staticmethod
    def _canonical_dedup_key(url: str) -> str:
        return canonical_source_key(url)

    @classmethod
    def _merge_dedup(cls, buckets: list[list[SearchResult]], limit: int) -> list[SearchResult]:
        seen: set[str] = set()
        merged: list[SearchResult] = []
        for bucket in buckets:
            for item in bucket:
                dedup_key = cls._canonical_dedup_key(item.url)
                if dedup_key in seen or is_blocked_source_url(item.url):
                    continue
                seen.add(dedup_key)
                merged.append(item)
        merged.sort(key=lambda r: -r.score)
        return merged[:limit]

    async def search(self, query: str, *, limit: int = 5) -> list[SearchResult]:
        self.call_count += 1
        self.last_errors = []
        norm_q = normalize_academic_query(query)

        # Tier 1: Direct academic repositories (OpenAlex, NIH PubMed Central, arXiv)
        oa_res, pmc_res, ax_res = await asyncio.gather(
            self._search_openalex(norm_q, limit),
            self._search_pmc(norm_q, limit),
            self._search_arxiv(norm_q, limit),
        )
        merged = self._merge_dedup([oa_res, pmc_res, ax_res], limit)
        if sum(1 for r in merged if r.score >= 0.80) >= limit:
            return merged

        # Tier 2: Supplement with Crossref DOIs and filtered web search (zero Wikipedia)
        cr_res, ddg_res = await asyncio.gather(
            self._search_crossref(norm_q, limit),
            asyncio.to_thread(self._sync_ddgs_search, norm_q, limit),
        )
        return self._merge_dedup([merged, cr_res, ddg_res], limit)
