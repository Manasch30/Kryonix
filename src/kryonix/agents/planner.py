from kryonix.agents.base import BaseAgent
from kryonix.domain.models.plan import ResearchPlan, SubQuestion


class PlannerAgent(BaseAgent):
    """Converts open-ended user questions into a bounded research plan (Section 5.1)."""

    async def plan(self, question: str, max_subquestions: int = 5) -> ResearchPlan:
        system_prompt = (
            "You are the Kryonix Planner Agent. First identify the question's `core_theme` and 3 to 6 "
            "`target_entities` (exact core technologies, systems, compounds, or domain concepts from the prompt), "
            "then decompose the question into 3 to 5 bounded, non-overlapping subquestions. Dedicate one "
            "subquestion to empirical limitations, failure modes, or counter-evidence. Return strict valid JSON:\n"
            "{\n"
            '  "research_question": "...",\n'
            '  "core_theme": "concise 1-sentence domain theme",\n'
            '  "target_entities": ["entity1", "entity2", "entity3"],\n'
            '  "subquestions": [{"id": "sq-1", "question": "...", "priority": "high", "search_strategy": ["concise 4-8 word anchored query"]}],\n'
            '  "source_preferences": ["peer-reviewed papers", "open-access full-text studies"],\n'
            '  "max_sources": 10\n'
            "}\n"
            "CRITICAL for `search_strategy`: every query MUST include key terms from `target_entities` so search "
            "stays anchored to the core theme (e.g., never search just 'team coordination' without 'microservices monolith'). "
            "Use short 4-8 word keyword queries suitable for OpenAlex, arXiv, and PubMed Central—NEVER database prefixes "
            "('PubMed:'), parentheses, '*' wildcards, Boolean OR/AND chains, or prose instructions."
        )
        user_prompt = f"Extract core theme, target entities, and decompose this research question (maximum {max_subquestions} subquestions):\n{question}"
        raw_output = await self.call_llm(system_prompt, user_prompt, max_tokens=3500)
        data = self.parse_json_safely(raw_output)

        core_theme = str(data.get("core_theme") or "").strip()
        raw_entities = data.get("target_entities", [])
        if not isinstance(raw_entities, list):
            raw_entities = [str(raw_entities)] if raw_entities else []
        target_entities = [str(ent).strip() for ent in raw_entities if str(ent).strip()][:8]

        subquestions_raw = data.get("subquestions", [])
        if not subquestions_raw and "items" in data:
            subquestions_raw = data["items"]

        # Fallback if model returned empty or unstructured output
        if not subquestions_raw:
            subquestions_raw = [
                {"id": "sq-1", "question": f"Core mechanisms and primary evidence for {question}", "priority": "high", "search_strategy": [question]},
                {"id": "sq-2", "question": f"Empirical findings and clinical/benchmark outcomes for {question}", "priority": "high", "search_strategy": [f"{question} empirical studies"]},
                {"id": "sq-3", "question": f"Safety, limitations, and contraindications regarding {question}", "priority": "medium", "search_strategy": [f"{question} limitations risks"]},
            ]

        subquestions = [
            SubQuestion(
                id=sq.get("id", f"sq-{i+1}"),
                question=sq.get("question", f"Subquestion on {question}"),
                priority=sq.get("priority", "high"),
                search_strategy=sq.get("search_strategy", [sq.get("question", question)]),
            )
            for i, sq in enumerate(subquestions_raw[:max_subquestions])
        ]

        return ResearchPlan(
            research_question=data.get("research_question", question),
            core_theme=core_theme,
            target_entities=target_entities,
            subquestions=subquestions,
            source_preferences=data.get("source_preferences", ["peer-reviewed papers", "open-access full-text studies"]),
            max_sources=min(data.get("max_sources", 10), 20),
        )
