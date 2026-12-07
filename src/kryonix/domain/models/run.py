from datetime import datetime, timezone
from typing import Literal
from pydantic import BaseModel, Field
from kryonix.domain.models.plan import ResearchPlan
from kryonix.domain.models.source import Source
from kryonix.domain.models.evidence import Evidence
from kryonix.domain.models.claim import Claim
from kryonix.domain.models.verification import VerificationResult
from kryonix.domain.models.report import ResearchReport

RunStatus = Literal[
    "pending",
    "planning",
    "researching",
    "extracting",
    "verifying",
    "reporting",
    "completed",
    "failed",
]


class RunContext(BaseModel):
    """Unified state container tracking a single research run."""

    run_id: str
    research_question: str
    mode: Literal["mock", "live", "hybrid"] = Field(default="mock")
    depth: Literal["economic", "fast", "standard", "deep"] = Field(default="standard")
    status: RunStatus = Field(default="pending")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    error_message: str | None = None
    warnings: list[str] = Field(default_factory=list)

    plan: ResearchPlan | None = None
    sources: list[Source] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    claims: list[Claim] = Field(default_factory=list)
    verifications: list[VerificationResult] = Field(default_factory=list)
    report: ResearchReport | None = None
    provenance_graph: dict = Field(default_factory=dict)
    budget_summary: dict = Field(default_factory=dict)
