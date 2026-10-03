from datetime import datetime, timezone
from pydantic import BaseModel, Field
from cryonix.domain.models.source import Source
from cryonix.domain.models.claim import Claim


class Finding(BaseModel):
    """Synthesized section finding in the final report."""

    finding_id: str
    topic: str
    summary: str
    claim_ids: list[str] = Field(default_factory=list)
    status: str = Field(default="supported")


class ResearchReport(BaseModel):
    """Complete cited research report conforming to Section 17."""

    run_id: str
    title: str
    research_question: str
    executive_summary: str
    scope_and_method: str
    findings: list[Finding] = Field(default_factory=list)
    conflicting_evidence: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    sources: list[Source] = Field(default_factory=list)
    claims: list[Claim] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    markdown_content: str = Field(default="")
