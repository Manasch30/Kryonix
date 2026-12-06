from datetime import datetime, timezone
from typing import Literal
from pydantic import BaseModel, Field

EvidenceRelevance = Literal["high", "medium", "low"]
GroundedStatus = Literal["verbatim", "partial", "ungrounded", "unchecked"]


class Evidence(BaseModel):
    """Compact evidence snippet extracted from a source (Section 13)."""

    evidence_id: str = Field(..., description="Unique evidence identifier, e.g. ev_001")
    source_id: str = Field(..., description="ID of origin source")
    quote: str = Field(..., description="Exact or compressed verifiable quote/fact snippet")
    location: str | None = Field(default=None, description="Page/section reference, e.g. Sec 3 / Para 2")
    subquestion_id: str = Field(..., description="Associated subquestion ID")
    supports_claims: list[str] = Field(default_factory=list, description="IDs of claims this snippet relates to")
    relevance: EvidenceRelevance = Field(default="high")
    grounded_status: GroundedStatus = Field(default="unchecked", description="Deterministic quote match vs source text")
    grounded_score: float = Field(default=0.0, ge=0.0, le=1.0)
    extracted_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
