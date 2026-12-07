import json
import re
from typing import Any
from kryonix.budgets.manager import BudgetManager
from kryonix.providers.base import LLMProvider, Message


class BaseAgent:
    """Base contract for specialized Kryonix research agents (Section 5)."""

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
        max_tokens: int = 4000,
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
        """Extract and parse JSON object or array from model output robustly with bracket balancing."""
        if not text:
            return {}

        # 0. Strip reasoning <think>...</think> blocks from reasoning models
        cleaned = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
        if not cleaned:
            cleaned = text.strip()

        # Helper to try parsing with trailing comma cleanup
        def try_parse(raw: str) -> Any | None:
            raw = raw.strip()
            try:
                return json.loads(raw)
            except Exception:
                pass
            # Try cleaning trailing commas and unescaped backslashes (e.g. LaTeX tokens inside quotes)
            cleaned_commas = re.sub(r",\s*([\]}])", r"\1", raw)
            cleaned_escaped = re.sub(r'\\(?!["\\/bfnrtu])', r"\\\\", cleaned_commas)
            for candidate in (cleaned_commas, cleaned_escaped):
                try:
                    return json.loads(candidate)
                except Exception:
                    pass
            return None

        # 1. Markdown code blocks (```json ... ```)
        if "```json" in cleaned:
            for chunk in cleaned.split("```json")[1:]:
                block = chunk.split("```")[0].strip()
                res = try_parse(block)
                if res is not None:
                    return res if isinstance(res, dict) else {"items": res}

        if "```" in cleaned:
            for chunk in cleaned.split("```")[1::2]:
                res = try_parse(chunk.strip())
                if res is not None:
                    return res if isinstance(res, dict) else {"items": res}

        # 2. Direct parse
        res = try_parse(cleaned)
        if res is not None:
            return res if isinstance(res, dict) else {"items": res}

        # 3. Balanced brace parsing for JSON Object {...}
        start = cleaned.find("{")
        while start != -1:
            depth = 0
            in_string = False
            escape = False
            for i in range(start, len(cleaned)):
                c = cleaned[i]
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
                            candidate = cleaned[start:i+1]
                            res = try_parse(candidate)
                            if res is not None and isinstance(res, dict):
                                return res
                            break
            start = cleaned.find("{", start + 1)

        # 4. Balanced bracket parsing for JSON Array [...]
        start_arr = cleaned.find("[")
        while start_arr != -1:
            depth = 0
            in_string = False
            escape = False
            for i in range(start_arr, len(cleaned)):
                c = cleaned[i]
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
                    if c == "[":
                        depth += 1
                    elif c == "]":
                        depth -= 1
                        if depth == 0:
                            candidate = cleaned[start_arr:i+1]
                            res = try_parse(candidate)
                            if res is not None and isinstance(res, list):
                                return {"items": res}
                            break
            start_arr = cleaned.find("[", start_arr + 1)

        # 5. Fallback: return empty dict rather than crashing the pipeline
        return {}
