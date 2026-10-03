from datetime import datetime, timezone
from typing import Literal
from pydantic import BaseModel, Field

SourceType = Literal["paper", "official", "news", "documentation", "academic", "other"]
SourceRelevance = Literal["high", "medium", "low"]


class Source(BaseModel):
    """Normalized representation of a retrieved public source (Section 12)."""

    source_id: str = Field(..., description="Deterministic source identifier, e.g. src_001")
    url: str = Field(..., description="Original retrieved URL")
    canonical_url: str = Field(..., description="Normalized and stripped URL for deduplication")
    title: str = Field(default="Untitled Source")
    source_type: SourceType = Field(default="other")
    published_date: str | None = None
    author_or_publisher: str | None = None
    content_snippet: str = Field(default="", description="Concise relevant snippet from source")
    full_content: str | None = Field(default=None, description="Full scraped text if retained")
    retrieved_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    relevance_score: float = Field(default=0.0, ge=0.0, le=1.0)
    subquestion_id: str | None = None
    reason: str | None = None
