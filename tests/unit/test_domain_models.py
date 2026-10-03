import pytest
from pydantic import ValidationError
from kryonix.domain.models.source import Source
from kryonix.domain.models.evidence import Evidence
from kryonix.domain.models.claim import Claim
from kryonix.domain.models.verification import VerificationResult
from kryonix.domain.models.plan import ResearchPlan, SubQuestion


def test_source_model_validation():
    src = Source(
        source_id="src_001",
        url="https://example.com/paper?utm_source=test",
        canonical_url="https://example.com/paper",
        title="Test Research Paper",
        source_type="paper",
        relevance_score=0.92,
    )
    assert src.source_id == "src_001"
    assert src.source_type == "paper"
    assert src.relevance_score == 0.92


def test_evidence_model():
    ev = Evidence(
        evidence_id="ev_001",
        source_id="src_001",
        quote="System X achieved 40% memory reduction.",
        subquestion_id="sq-1",
        relevance="high",
    )
    assert ev.evidence_id == "ev_001"
    assert "40%" in ev.quote


def test_claim_model_and_status():
    claim = Claim(
        claim_id="claim_001",
        statement="System X reduces memory by 40%.",
        importance="HIGH",
        subquestion_id="sq-1",
        source_ids=["src_001"],
        evidence_ids=["ev_001"],
        verification_status="supported",
    )
    assert claim.verification_status == "supported"
    assert claim.importance == "HIGH"


def test_verification_result():
    verif = VerificationResult(
        claim_id="claim_001",
        status="supported",
        evidence_ids=["ev_001"],
        reason="Directly backed by benchmark",
    )
    assert verif.status == "supported"


def test_research_plan_bounded_subquestions():
    subq = [SubQuestion(id=f"sq-{i}", question=f"Q {i}") for i in range(3)]
    plan = ResearchPlan(
        research_question="General question",
        subquestions=subq,
    )
    assert len(plan.subquestions) == 3

    # Must have between 1 and 6 subquestions
    with pytest.raises(ValidationError):
        ResearchPlan(
            research_question="Invalid plan",
            subquestions=[],  # min_length 1
        )
