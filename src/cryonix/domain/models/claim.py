from typing import Literal
from pydantic import BaseModel, Field

ClaimImportance = Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
VerificationStatus = Literal["supported", "contradicted", "mixed", "insufficient", "unverified"]


class Claim(BaseModel):
    """Atomic factual statement extracted during research (Section 14)."""

    claim_id: str = Field(..., description="Unique claim identifier, e.g. claim_001")
    statement: str = Field(..., description="The specific factual assertion")
    importance: ClaimImportance = Field(default="MEDIUM", description="Importance tier for routing escalation")
    subquestion_id: str = Field(..., description="Originating subquestion ID")
    source_ids: list[str] = Field(default_factory=list, description="Referenced source IDs")
    evidence_ids: list[str] = Field(default_factory=list, description="Grounding evidence snippet IDs")
    verification_status: VerificationStatus = Field(default="unverified")
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
