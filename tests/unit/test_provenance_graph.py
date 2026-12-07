from kryonix.domain.models.claim import Claim
from kryonix.domain.models.evidence import Evidence
from kryonix.domain.models.source import Source
from kryonix.domain.models.verification import VerificationResult
from kryonix.domain.services.provenance import build_provenance_graph, check_quote_grounding


def test_quote_grounding_verbatim_and_ungrounded():
    src = Source(
        source_id="src_1",
        url="https://pmc.ncbi.nlm.nih.gov/articles/PMC12345/",
        canonical_url="https://pmc.ncbi.nlm.nih.gov/articles/PMC12345/",
        title="Lumbar Trial",
        source_type="paper",
        full_content="Results: Lumbar stabilization exercise reduced ODI pain scores by 42% after 8 weeks.",
    )
    status_ok, score_ok = check_quote_grounding(
        "Lumbar stabilization exercise reduced ODI pain scores by 42% after 8 weeks.",
        src,
    )
    assert status_ok == "verbatim"
    assert score_ok == 1.0

    status_bad, score_bad = check_quote_grounding(
        "Completely fabricated quote about quantum teleportation.",
        src,
    )
    assert status_bad == "ungrounded"
    assert score_bad < 0.5


def test_provenance_graph_and_support_score_ranking():
    s1 = Source(
        source_id="src_a",
        url="https://pmc.ncbi.nlm.nih.gov/articles/PMC111/",
        canonical_url="https://pmc.ncbi.nlm.nih.gov/articles/PMC111/",
        title="Paper A",
        source_type="paper",
        full_content="Patients showed 35% pain reduction after stabilization training.",
    )
    s2 = Source(
        source_id="src_b",
        url="https://pmc.ncbi.nlm.nih.gov/articles/PMC222/",
        canonical_url="https://pmc.ncbi.nlm.nih.gov/articles/PMC222/",
        title="Paper B",
        source_type="paper",
        full_content="Independent RCT confirmed 35% pain reduction after stabilization training.",
    )
    ev1 = Evidence(
        evidence_id="ev_001",
        source_id="src_a",
        quote="Patients showed 35% pain reduction after stabilization training.",
        subquestion_id="sq-1",
        supports_claims=["claim_001"],
    )
    ev2 = Evidence(
        evidence_id="ev_002",
        source_id="src_b",
        quote="Independent RCT confirmed 35% pain reduction after stabilization training.",
        subquestion_id="sq-1",
        supports_claims=["claim_001"],
    )
    ev3 = Evidence(
        evidence_id="ev_003",
        source_id="src_a",
        quote="Fabricated ungrounded statement not present anywhere in source.",
        subquestion_id="sq-2",
        supports_claims=["claim_002"],
    )
    c1 = Claim(
        claim_id="claim_001",
        statement="Stabilization training reduces pain by 35%.",
        subquestion_id="sq-1",
        source_ids=["src_a", "src_b"],
        evidence_ids=["ev_001", "ev_002"],
        verification_status="supported",
    )
    c2 = Claim(
        claim_id="claim_002",
        statement="Unverified assertion.",
        subquestion_id="sq-2",
        source_ids=["src_a"],
        evidence_ids=["ev_003"],
        verification_status="insufficient",
    )
    v1 = VerificationResult(claim_id="claim_001", status="supported", evidence_ids=["ev_001", "ev_002"], reason="Corroborated.")
    v2 = VerificationResult(claim_id="claim_002", status="insufficient", evidence_ids=["ev_003"], reason="Missing.")

    graph = build_provenance_graph([s1, s2], [ev1, ev2, ev3], [c1, c2], [v1, v2])

    assert v1.support_score > 0.90  # 0.55 + 0.20 + 0.15 + 0.10 = 1.0
    assert v2.support_score < 0.40
    assert c1.confidence == v1.support_score
    assert graph["metrics"]["corroboration_rate"] == 0.5
    assert graph["metrics"]["total_sources"] == 2
    assert graph["metrics"]["total_claims"] == 2
    assert any(e["relation"] == "CONTAINS_QUOTE" for e in graph["edges"])
    assert any(e["relation"] == "SUPPORTS" for e in graph["edges"])


def test_question_relevance_gate_penalizes_off_topic_claims():
    src = Source(
        source_id="src_cat",
        url="https://pmc.ncbi.nlm.nih.gov/articles/PMC999/",
        canonical_url="https://pmc.ncbi.nlm.nih.gov/articles/PMC999/",
        title="Enterprise Data Catalog Tools Review",
        source_type="paper",
        full_content="A data catalog helps an organization maintain an inventory of its data assets.",
    )
    ev = Evidence(
        evidence_id="ev_001",
        source_id="src_cat",
        quote="A data catalog helps an organization maintain an inventory of its data assets.",
        subquestion_id="sq-1",
        supports_claims=["claim_001"],
    )
    claim = Claim(
        claim_id="claim_001",
        statement="A data catalog helps an organization maintain an inventory of its data assets.",
        subquestion_id="sq-1",
        source_ids=["src_cat"],
        evidence_ids=["ev_001"],
        verification_status="supported",
    )
    verif = VerificationResult(
        claim_id="claim_001",
        status="supported",
        evidence_ids=["ev_001"],
        reason="Supported by quote.",
    )

    graph = build_provenance_graph(
        [src], [ev], [claim], [verif],
        question="Peer-reviewed benchmarks of PostgreSQL 28 quantum-entangled replication latency",
    )
    assert graph["metrics"]["off_topic_rate"] == 1.0
    assert verif.support_score < 0.30
    assert verif.score_breakdown["question_relevance"] == 0.25


def test_corroboration_requires_grounded_supporting_sources_and_credits_verifier_links():
    s1 = Source(
        source_id="src_1",
        url="https://pmc.ncbi.nlm.nih.gov/articles/PMC1/",
        canonical_url="https://pmc.ncbi.nlm.nih.gov/articles/PMC1/",
        title="Trial 1",
        source_type="paper",
        full_content="Creatine reduced sleep-deprivation cognitive decline by 12%.",
    )
    s2 = Source(
        source_id="src_2",
        url="https://pmc.ncbi.nlm.nih.gov/articles/PMC2/",
        canonical_url="https://pmc.ncbi.nlm.nih.gov/articles/PMC2/",
        title="Trial 2",
        source_type="paper",
        full_content="Single-dose creatine improved processing speed during sleep deprivation.",
    )
    s3 = Source(
        source_id="src_3",
        url="https://pmc.ncbi.nlm.nih.gov/articles/PMC3/",
        canonical_url="https://pmc.ncbi.nlm.nih.gov/articles/PMC3/",
        title="Trial 3",
        source_type="paper",
        full_content="Creatine showed no significant cognitive improvement over placebo.",
    )

    ev1 = Evidence(evidence_id="ev_001", source_id="src_1", quote="Creatine reduced sleep-deprivation cognitive decline by 12%.", subquestion_id="sq-1", supports_claims=["claim_001"])
    ev2 = Evidence(evidence_id="ev_002", source_id="src_2", quote="Single-dose creatine improved processing speed during sleep deprivation.", subquestion_id="sq-3", supports_claims=[])
    ev3 = Evidence(evidence_id="ev_003", source_id="src_3", quote="Creatine showed no significant cognitive improvement over placebo.", subquestion_id="sq-2", supports_claims=["claim_002"])
    ev4_ungrounded = Evidence(evidence_id="ev_004", source_id="src_2", quote="Completely fabricated quote absent from Trial 2.", subquestion_id="sq-2", supports_claims=["claim_002"])

    # Case 1: Cross-subquestion corroboration discovered by Verifier (ev_001 in sq-1 + ev_002 in sq-3) -> corroborated (+0.15)
    c1 = Claim(claim_id="claim_001", statement="Creatine improves cognition under sleep deprivation.", subquestion_id="sq-1", source_ids=["src_1"], evidence_ids=["ev_001"])
    v1 = VerificationResult(claim_id="claim_001", status="supported", evidence_ids=["ev_001", "ev_002"], reason="Both trials confirm.")

    # Case 2: 1 grounded supporting source (ev_001) + 1 contradicting source (ev_003) + 1 ungrounded quote (ev_004) -> NOT corroborated (+0.05)
    c2 = Claim(claim_id="claim_002", statement="Creatine improves cognition under sleep deprivation universally.", subquestion_id="sq-2", source_ids=["src_1", "src_2"], evidence_ids=["ev_001", "ev_004"])
    v2 = VerificationResult(claim_id="claim_002", status="mixed", evidence_ids=["ev_001", "ev_004"], contradicting_evidence_ids=["ev_003"], reason="Mixed across trials.")

    graph = build_provenance_graph([s1, s2, s3], [ev1, ev2, ev3, ev4_ungrounded], [c1, c2], [v1, v2])

    assert v1.score_breakdown["corroboration"] == 0.15
    assert v2.score_breakdown["corroboration"] == 0.05
    assert graph["metrics"]["corroboration_rate"] == 0.5
    assert graph["metrics"]["single_source_rate"] == 0.5
    assert any(e["relation"] == "CONTRADICTS" and e["target"] == "claim_002" for e in graph["edges"])
