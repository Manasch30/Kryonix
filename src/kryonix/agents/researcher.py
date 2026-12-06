import hashlib
from typing import Any
from kryonix.agents.base import BaseAgent
from kryonix.domain.models.plan import SubQuestion
from kryonix.domain.models.source import Source, SourceType
from kryonix.providers.base import SearchProvider, SourceFetchProvider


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

    async def research_subquestion(
        self,
        subquestion: SubQuestion,
        existing_urls: set[str],
        limit: int = 2,
    ) -> list[Source]:
        """Query search engine, deduplicate, fetch content, and normalize sources."""
        sources: list[Source] = []
        queries = subquestion.search_strategy or [subquestion.question]

        for query in queries[:2]:
            if not await self.budget.can_execute("search"):
                break
            await self.budget.reserve("search")
            search_results = await self.search_provider.search(query, limit=limit)

            for res in search_results:
                if res.url in existing_urls:
                    continue
                existing_urls.add(res.url)

                if not await self.budget.can_execute("source_fetch"):
                    break
                await self.budget.reserve("source_fetch")

                fetched = await self.source_fetcher.fetch(res.url)
                src_hash = hashlib.sha256(fetched.canonical_url.encode()).hexdigest()[:8]
                src_id = f"src_{src_hash}"

                text_content = fetched.text.strip()
                if len(text_content) < 100 or (res.snippet and len(res.snippet) > len(text_content) and len(text_content) < 400):
                    text_content = f"Abstract & Summary: {res.snippet}" if res.snippet else text_content
                # Cap content at 30,000 characters to preserve Results & Discussion sections
                text_content = text_content[:30000]

                # Determine allowed SourceType
                stype: SourceType = "paper" if ("arxiv" in res.url or "pubmed" in res.url or "pmc" in res.url) else (
                    "documentation" if "docs" in res.url else "academic"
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

        return sources
