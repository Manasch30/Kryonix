from datetime import datetime, timezone
from pydantic import BaseModel, Field
from cryonix.domain.models.claim import VerificationStatus


class VerificationResult(BaseModel):
    """Outcome of verifying a claim against evidence snippets (Section 15)."""

    claim_id: str
    status: VerificationStatus = Field(..., description="Never true/false, always verified status")
    evidence_ids: list[str] = Field(default_factory=list, description="Snippets that ground this verdict")
    contradicting_evidence_ids: list[str] = Field(default_factory=list)
    reason: str = Field(..., description="Detailed reasoning for the verdict")
    limitations: list[str] = Field(default_factory=list, description="Uncertainties or boundary conditions")
    verified_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    verifier_model: str | None = None
