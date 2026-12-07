from kryonix.agents.base import BaseAgent
from kryonix.domain.models.plan import ResearchPlan, SubQuestion


class PlannerAgent(BaseAgent):
    """Converts open-ended user questions into a bounded research plan (Section 5.1)."""

    async def plan(self, question: str, max_subquestions: int = 5) -> ResearchPlan:
        system_prompt = (
            "You are the Kryonix Planner Agent. Your responsibility is to decompose an open-ended research "
            "question into 3 to 5 bounded, non-overlapping subquestions. Focus on empirical facts, mechanisms, "
            "benchmarks, trade-offs, and verifiable data from scientific literature. Return strict valid JSON conforming to the schema:\n"
            "{\n"
            '  "research_question": "...",\n'
            '  "subquestions": [{"id": "sq-1", "question": "...", "priority": "high", "search_strategy": ["concise 4-8 word keyword query"]}],\n'
            '  "source_preferences": ["peer-reviewed papers", "open-access full-text studies"],\n'
            '  "max_sources": 10\n'
            "}\n"
            "CRITICAL for `search_strategy`: each entry MUST be a short 4-8 word academic keyword query suitable for "
            "PubMed Central, arXiv, or OpenAlex (e.g. \"creatine monohydrate sleep deprivation cognitive trial\"). "
            "NEVER include database prefixes like 'PubMed:' or 'Google Scholar:', parentheses, '*' wildcards, Boolean OR/AND chains, or prose instructions."
        )
        user_prompt = f"Decompose this research question (maximum {max_subquestions} subquestions):\n{question}"
        raw_output = await self.call_llm(system_prompt, user_prompt, max_tokens=3500)
        data = self.parse_json_safely(raw_output)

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
            subquestions=subquestions,
            source_preferences=data.get("source_preferences", ["primary sources", "official documentation"]),
            max_sources=min(data.get("max_sources", 10), 20),
        )
