import json
from typing import Any
from cryonix.budgets.manager import BudgetManager
from cryonix.providers.base import LLMProvider, Message


class BaseAgent:
    """Base contract for specialized Cryonix research agents (Section 5)."""

    def __init__(
        self,
        name: str,
        role_description: str,
        llm: LLMProvider,
        budget: BudgetManager,
        model_name: str,
    ):
        self.name = name
        self.role_description = role_description
        self.llm = llm
        self.budget = budget
        self.model_name = model_name

    async def call_llm(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        max_tokens: int = 1500,
        temperature: float = 0.0,
    ) -> str:
        """Call LLM with mandatory pre-budget reservation and usage accounting."""
        # 1. Budget reservation
        await self.budget.reserve("llm")

        # 2. Invoke provider
        messages = [
            Message(role="system", content=system_prompt),
            Message(role="user", content=user_prompt),
        ]
        response = await self.llm.generate(
            messages,
            model=self.model_name,
            max_tokens=max_tokens,
            temperature=temperature,
        )

        # 3. Account token usage
        if response.usage:
            await self.budget.record_tokens(
                tokens_in=response.usage.prompt_tokens,
                tokens_out=response.usage.completion_tokens,
            )

        return response.content

    def parse_json_safely(self, text: str) -> dict[str, Any]:
        """Extract and parse JSON object from model output robustly."""
        cleaned = text.strip()
        if cleaned.startswith("```"):
            lines = cleaned.splitlines()
            if lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].startswith("```"):
                lines = lines[:-1]
            cleaned = "\n".join(lines).strip()
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            start = cleaned.find("{")
            end = cleaned.rfind("}")
            if start != -1 and end != -1 and end > start:
                return json.loads(cleaned[start:end+1])
            raise ValueError(f"Failed to parse structured JSON from agent '{self.name}' response: {text[:200]}...")
