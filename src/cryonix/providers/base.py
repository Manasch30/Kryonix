from typing import Any, Protocol, runtime_checkable
from pydantic import BaseModel, Field


class Message(BaseModel):
    """Standard chat message container."""
    role: str
    content: str


class Tool(BaseModel):
    """Tool definition for function calling."""
    name: str
    description: str
    parameters: dict[str, Any] = Field(default_factory=dict)


class UsageInfo(BaseModel):
    """Token usage metadata."""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


class LLMResponse(BaseModel):
    """Normalized response from LLM provider (Section 6.3)."""
    content: str
    model: str
    usage: UsageInfo = Field(default_factory=UsageInfo)
    raw: dict[str, Any] | None = None


@runtime_checkable
class LLMProvider(Protocol):
    """Standard interface for all LLM providers (Section 6.3)."""

    async def generate(
        self,
        messages: list[Message],
        *,
        model: str,
        max_tokens: int,
        temperature: float = 0.0,
        tools: list[Tool] | None = None,
        response_format: dict[str, Any] | None = None,
    ) -> LLMResponse:
        ...


class SearchResult(BaseModel):
    """Normalized search result from public web/index."""
    url: str
    title: str
    snippet: str
    score: float = 0.0


@runtime_checkable
class SearchProvider(Protocol):
    """Standard interface for public search providers (Section 11)."""

    async def search(
        self,
        query: str,
        *,
        limit: int = 5,
    ) -> list[SearchResult]:
        ...


class FetchedSource(BaseModel):
    """Result of fetching and extracting raw web content."""
    url: str
    canonical_url: str
    title: str
    text: str
    status_code: int = 200
    error: str | None = None


@runtime_checkable
class SourceFetchProvider(Protocol):
    """Standard interface for fetching and cleaning source content."""

    async def fetch(
        self,
        url: str,
        *,
        timeout_seconds: int = 10,
    ) -> FetchedSource:
        ...
