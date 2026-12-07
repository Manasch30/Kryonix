import asyncio
import json
import logging
import random
from typing import Any
import httpx
from kryonix.config.settings import KryonixSettings, get_settings
from kryonix.providers.base import LLMProvider, LLMResponse, Message, Tool, UsageInfo

logger = logging.getLogger("kryonix.providers.agentrouter")


class AgentRouterError(Exception):
    """Exception raised by AgentRouter provider."""
    pass


class AgentRouterProvider:
    """Production AgentRouter adapter with backoff and client verification (Sections 6 & 65)."""

    def __init__(
        self,
        settings: KryonixSettings | None = None,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
    ):
        self.settings = settings or get_settings()
        raw_key = api_key or self.settings.agentrouter_api_key or self.settings.gemini_api_key or ""
        self.api_key = raw_key.strip().strip('"').strip("'")
        raw_url = base_url or self.settings.agentrouter_base_url
        self.base_url = raw_url.strip().strip('"').strip("'").rstrip("/")
        if not self.api_key:
            raise ValueError("AGENTROUTER_API_KEY or GEMINI_API_KEY is not set.")

        # Use RooCode User-Agent only for AgentRouter WAF; standard User-Agent elsewhere
        self.user_agent = "RooCode/0.15.0" if "agentrouter" in self.base_url.lower() else "Kryonix/0.1.0"

    async def generate(
        self,
        messages: list[Message],
        *,
        model: str,
        max_tokens: int = 1500,
        temperature: float = 0.0,
        tools: list[Tool] | None = None,
        response_format: dict[str, Any] | None = None,
    ) -> LLMResponse:
        url = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "User-Agent": self.user_agent,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        # Build payload
        payload: dict[str, Any] = {
            "model": model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "max_tokens": max(max_tokens, 3500),  # Ensure reasoning models have room to reason and output
            "temperature": temperature,
        }
        if response_format:
            payload["response_format"] = response_format

        max_retries = self.settings.max_retries_per_request
        delay = 1.0

        for attempt in range(max_retries + 1):
            try:
                async with httpx.AsyncClient(timeout=75.0, follow_redirects=True) as client:
                    resp = await client.post(url, headers=headers, json=payload)

                if resp.status_code == 200:
                    try:
                        data = resp.json()
                    except ValueError as e:
                        ctype = resp.headers.get("content-type", "unknown")
                        snippet = (resp.text or "")[:250].replace("\n", " ").strip()
                        if attempt < max_retries:
                            await asyncio.sleep(delay + random.uniform(0.1, 0.5))
                            delay *= 2
                            continue
                        raise AgentRouterError(
                            f"AgentRouter returned non-JSON response (status=200, content-type={ctype}): {snippet or '<empty body>'}"
                        ) from e
                    choices = data.get("choices", [])
                    if not choices:
                        raise AgentRouterError("AgentRouter returned empty choices list.")

                    msg = choices[0].get("message", {})
                    content = msg.get("content") or ""
                    reasoning = msg.get("reasoning_content") or ""

                    # If content is empty because reasoning consumed tokens or model put answer in reasoning
                    final_content = content if content.strip() else reasoning

                    usage_raw = data.get("usage", {})
                    usage = UsageInfo(
                        prompt_tokens=usage_raw.get("prompt_tokens", 0),
                        completion_tokens=usage_raw.get("completion_tokens", 0),
                        total_tokens=usage_raw.get("total_tokens", 0),
                    )

                    return LLMResponse(
                        content=final_content,
                        model=model,
                        usage=usage,
                        raw=data,
                    )

                elif resp.status_code in [429, 500, 502, 503, 504]:
                    # Transient error, retry with exponential backoff and jitter
                    if attempt < max_retries:
                        jitter = random.uniform(0.1, 0.5)
                        await asyncio.sleep(delay + jitter)
                        delay *= 2
                        continue
                    raise AgentRouterError(
                        f"AgentRouter request failed after {max_retries} retries with status {resp.status_code}: {resp.text}"
                    )
                elif resp.status_code == 402:
                    raise AgentRouterError(
                        f"AgentRouter quota exhausted (402) for model {model}: {resp.text}"
                    )
                else:
                    raise AgentRouterError(
                        f"AgentRouter request failed with status {resp.status_code}: {resp.text}"
                    )

            except httpx.RequestError as e:
                if attempt < max_retries:
                    jitter = random.uniform(0.1, 0.5)
                    await asyncio.sleep(delay + jitter)
                    delay *= 2
                    continue
                raise AgentRouterError(f"Network error communicating with AgentRouter: {e}") from e

        raise AgentRouterError("AgentRouter call unexpectedly exited retry loop.")
