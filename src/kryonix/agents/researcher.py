import hashlib
import re
from typing import Any
from kryonix.agents.base import BaseAgent
from kryonix.domain.models.plan import SubQuestion
from kryonix.domain.models.source import Source, SourceType
from kryonix.providers.base import SearchProvider, SourceFetchProvider
from kryonix.providers.search.duckduckgo import canonical_source_key, is_blocked_source_url

_GENERIC_THEME_TOKENS = frozenset({
    "and", "for", "the", "with", "under", "between", "versus", "system", "systems",
    "performance", "architecture", "benchmark", "benchmarks", "empirical", "small", "large",
})


def _count_theme_matches(text: str, target_entities: list[str]) -> int:
    """Count how many planner target entities match inside candidate title/snippet."""
    if not text or not target_entities:
        return 0
    haystack = text.lower()
    hits = 0
    for ent in target_entities:
        ent_clean = ent.strip().lower()
        if not ent_clean:
            continue
        if len(ent_clean) <= 5 and re.fullmatch(r"[a-z0-9-]+", ent_clean):
            if re.search(rf"\b{re.escape(ent_clean)}\b", haystack):
                hits += 1
        elif ent_clean in haystack or (len(ent_clean) > 5 and ent_clean.endswith("s") and ent_clean[:-1] in haystack):
            hits += 1
        else:
            # Allow multi-word entities like "modular monolith" to match specific component terms
            parts = [p for p in re.findall(r"[a-z0-9]{4,}", ent_clean) if p not in _GENERIC_THEME_TOKENS]
            if parts and any(re.search(rf"\b{re.escape(p)}\b", haystack) for p in parts):
                hits += 1
    return hits


class ResearchAgent(BaseAgent):
    """Finds relevant public sources for bounded subquestions (Section 5.2)."""

    def __init__(
        self,
        name: str,
        role_description: str,
        llm: Any,
        budget: Any,
        model_name: str,
        search_provider: SearchProvider,
        source_fetcher: SourceFetchProvider,
    ):
        super().__init__(name, role_description, llm, budget, model_name)
        self.search_provider = search_provider
        self.source_fetcher = source_fetcher
        self.last_warnings: list[str] = []

    def _warn(self, msg: str) -> None:
        if msg not in self.last_warnings:
            self.last_warnings.append(msg)

    async def research_subquestion(
        self,
        subquestion: SubQuestion,
        existing_urls: set[str],
        limit: int = 2,
        *,
        target_entities: list[str] | None = None,
        core_theme: str = "",
    ) -> list[Source]:
        """Query search engine, filter by core theme anchors, deduplicate, and fetch content."""
        sources: list[Source] = []
        self.last_warnings = []
        queries = subquestion.search_strategy or [subquestion.question]
        anchors = [e.strip() for e in (target_entities or []) if e and e.strip()]

        for query in queries[:2]:
            if not await self.budget.can_execute("search"):
                self._warn(f"Search budget exhausted before finishing {subquestion.id}.")
                break
            await self.budget.reserve("search")
            search_results = await self.search_provider.search(query, limit=max(limit * 2, limit))
            for err in getattr(self.search_provider, "last_errors", []) or []:
                self._warn(f"[{subquestion.id}] {err}")

            if anchors and search_results:
                scored_results = []
                for res in search_results:
                    hits = _count_theme_matches(f"{res.title} {res.snippet}", anchors)
                    if hits == 0:
                        self._warn(
                            f"[{subquestion.id}] Rejected off-topic search hit '{res.title[:65]}' "
                            f"(0 matches with core theme anchors: {anchors[:4]})."
                        )
                        continue
                    scored_results.append((hits, res.score, res))
                scored_results.sort(key=lambda item: (item[0], item[1]), reverse=True)
                search_results = [item[2] for item in scored_results]

            for res in search_results:
                dedup_key = canonical_source_key(res.url)
                if res.url in existing_urls or dedup_key in existing_urls or is_blocked_source_url(res.url):
                    continue
                existing_urls.add(res.url)
                existing_urls.add(dedup_key)

                if not await self.budget.can_execute("source_fetch"):
                    self._warn(f"Source-fetch budget exhausted during {subquestion.id}.")
                    break
                await self.budget.reserve("source_fetch")

                fetched = await self.source_fetcher.fetch(res.url)
                if (fetched.status_code >= 400 or len(fetched.text.strip()) < 200) and "arxiv.org/html/" in res.url:
                    pdf_fetched = await self.source_fetcher.fetch(res.url.replace("/html/", "/pdf/"))
                    if pdf_fetched.status_code < 400 and len(pdf_fetched.text.strip()) > len(fetched.text.strip()):
                        fetched = pdf_fetched
                    else:
                        abs_fetched = await self.source_fetcher.fetch(res.url.replace("/html/", "/abs/"))
                        if abs_fetched.status_code < 400 and len(abs_fetched.text.strip()) > len(fetched.text.strip()):
                            fetched = abs_fetched

                raw_text = fetched.text.strip()
                snippet_text = (res.snippet or "").strip()
                fetch_failed = fetched.status_code >= 400 or bool(fetched.error)
                if fetch_failed and len(raw_text) < 100:
                    if len(snippet_text) >= 80:
                        self._warn(
                            f"[{subquestion.id}] Full-text fetch failed ({fetched.error or f'HTTP {fetched.status_code}'}) for {res.url}; degraded to search abstract snippet ({len(snippet_text)} chars)."
                        )
                    else:
                        self._warn(
                            f"[{subquestion.id}] Source retrieval failed ({fetched.error or f'HTTP {fetched.status_code}'}) for {res.url}; skipped inaccessible source."
                        )
                        continue

                src_hash = hashlib.sha256(fetched.canonical_url.encode()).hexdigest()[:8]
                src_id = f"src_{src_hash}"

                text_content = raw_text
                if len(text_content) < 100 or (snippet_text and len(snippet_text) > len(text_content) and len(text_content) < 400):
                    text_content = f"Abstract & Summary: {snippet_text}" if snippet_text else text_content
                if not text_content:
                    self._warn(f"[{subquestion.id}] Empty extracted text for {res.url}; skipped.")
                    continue
                # Cap local stored content at 100,000 chars so late Results/Evaluation tables survive for BM25
                text_content = text_content[:100000]

                # Determine allowed SourceType
                stype: SourceType = (
                    "paper"
                    if any(k in res.url.lower() for k in ("arxiv.org", "pubmed", "pmc.ncbi", "europepmc", "biorxiv", "medrxiv", "doi.org/"))
                    else ("documentation" if "docs" in res.url.lower() else "academic")
                )

                # Prefer descriptive title
                title = res.title if (res.title and len(res.title) > len(fetched.title)) else (fetched.title or res.title or res.url)

                sources.append(
                    Source(
                        source_id=src_id,
                        url=fetched.url,
                        canonical_url=fetched.canonical_url,
                        title=title,
                        source_type=stype,
                        content_snippet=res.snippet,
                        full_content=text_content,
                        relevance_score=res.score,
                        subquestion_id=subquestion.id,
                        reason=f"Relevant to {subquestion.id}",
                    )
                )
                if len(sources) >= limit:
                    break

            if len(sources) >= limit:
                break

        if not sources:
            self._warn(f"[{subquestion.id}] Retrieved 0 accessible sources for '{subquestion.question[:70]}'.")

        return sources
