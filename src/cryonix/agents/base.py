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
        max_tokens: int = 2500,
        temperature: float = 0.0,
    ) -> str:
        """Call LLM with mandatory pre-budget reservation and usage accounting."""
        await self.budget.reserve("llm")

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

        if response.usage:
            await self.budget.record_tokens(
                tokens_in=response.usage.prompt_tokens,
                tokens_out=response.usage.completion_tokens,
            )

        return response.content

    def parse_json_safely(self, text: str) -> dict[str, Any]:
        """Extract and parse JSON object from model output robustly with bracket balancing."""
        text = text.strip()

        # 1. Markdown code blocks
        if "```json" in text:
            for chunk in text.split("```json")[1:]:
                block = chunk.split("```")[0].strip()
                try:
                    return json.loads(block)
                except Exception:
                    pass
        if "```" in text:
            for chunk in text.split("```")[1::2]:
                try:
                    return json.loads(chunk.strip())
                except Exception:
                    pass

        # 2. Direct load
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        # 3. Balanced brace parsing (ignores reasoning prefix or conversational suffix)
        start = text.find("{")
        while start != -1:
            depth = 0
            in_string = False
            escape = False
            for i in range(start, len(text)):
                c = text[i]
                if escape:
                    escape = False
                    continue
                if c == "\\":
                    escape = True
                    continue
                if c == '"':
                    in_string = not in_string
                    continue
                if not in_string:
                    if c == "{":
                        depth += 1
                    elif c == "}":
                        depth -= 1
                        if depth == 0:
                            candidate = text[start:i+1]
                            try:
                                return json.loads(candidate)
                            except json.JSONDecodeError:
                                break
            start = text.find("{", start + 1)

        raise ValueError(f"Failed to parse structured JSON from agent '{self.name}' response: {text[:200]}...")
