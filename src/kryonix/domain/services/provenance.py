import re
from typing import Any
from kryonix.domain.models.claim import Claim
from kryonix.domain.models.evidence import Evidence, GroundedStatus
from kryonix.domain.models.source import Source
from kryonix.domain.models.verification import VerificationResult

_VERDICT_WEIGHTS: dict[str, float] = {
    "supported": 0.55,
    "mixed": 0.30,
    "insufficient": 0.15,
    "unverified": 0.10,
    "contradicted": 0.05,
}

_SOURCE_AUTHORITY_WEIGHTS: dict[str, float] = {
    "paper": 0.10,
    "academic": 0.08,
    "documentation": 0.07,
    "government": 0.08,
    "encyclopedia": 0.04,
    "web": 0.04,
}


def _normalize_text(text: str) -> str:
    """Normalize whitespace, quotes, dashes, and case for deterministic quote matching."""
    cleaned = (
        text.replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2013", "-")
        .replace("\u2014", "-")
        .replace("\xa0", " ")
    )
    return re.sub(r"\s+", " ", cleaned).strip().lower()


def _source_authority(src: Source) -> float:
    url_lower = (src.url or "").lower()
    if "pmc.ncbi.nlm.nih.gov" in url_lower or "arxiv.org" in url_lower or "doi.org/" in url_lower:
        return 0.10
    if "wikipedia.org" in url_lower:
        return 0.04
    return _SOURCE_AUTHORITY_WEIGHTS.get(src.source_type, 0.05)


def check_quote_grounding(quote: str, source: Source | None) -> tuple[GroundedStatus, float]:
    """Deterministically verify whether `quote` appears in `source` text (0 LLM tokens)."""
    if not quote or not source:
        return "ungrounded", 0.0

    haystack_raw = f"{source.full_content or ''}\n{source.content_snippet or ''}"
    haystack = _normalize_text(haystack_raw)
    needle = _normalize_text(quote)

    # Strip trailing ellipsis produced by fallback/summarization
    needle_stripped = needle.rstrip(". ").strip()
    if not haystack or len(needle_stripped) < 8:
        return "ungrounded", 0.0

    if needle_stripped in haystack:
        return "verbatim", 1.0

    # Ordered word overlap check for minor OCR/HTML formatting differences
    q_words = [w for w in re.findall(r"[a-z0-9]+", needle_stripped) if len(w) > 2]
    if not q_words:
        return "ungrounded", 0.0

    h_words = set(re.findall(r"[a-z0-9]+", haystack))
    matched = sum(1 for w in q_words if w in h_words)
    ratio = matched / len(q_words)

    if ratio >= 0.80:
        return "partial", round(ratio * 0.85, 3)
    if ratio >= 0.55:
        return "partial", round(ratio * 0.65, 3)
    return "ungrounded", round(ratio * 0.35, 3)


def ground_evidence_quotes(sources: list[Source], evidence: list[Evidence]) -> None:
    """Mutate each Evidence item with deterministic quote-grounding status and score."""
    src_map = {s.source_id: s for s in sources}
    for ev in evidence:
        status, score = check_quote_grounding(ev.quote, src_map.get(ev.source_id))
        ev.grounded_status = status
        ev.grounded_score = score


def _resolve_claim_evidence(
    claim: Claim,
    evidence: list[Evidence],
    ev_node_ids: dict[int, str],
    verification: VerificationResult | None = None,
    ev_id_counts: dict[str, int] | None = None,
) -> list[tuple[str, Evidence]]:
    """Resolve Evidence items belonging to `claim` or cited by `verification`, guarding colliding legacy IDs."""
    wanted_ev_ids = set(claim.evidence_ids)
    verif_ev_ids = (
        (set(verification.evidence_ids) | set(verification.contradicting_evidence_ids))
        if verification is not None
        else set()
    )
    wanted_src_ids = set(claim.source_ids)
    counts = ev_id_counts or {}
    matches: list[tuple[str, Evidence]] = []

    for idx, ev in enumerate(evidence):
        if ev.evidence_id in wanted_ev_ids:
            # Disambiguate colliding ev_001 IDs across subquestions using source_id / subquestion_id
            if wanted_src_ids and ev.source_id not in wanted_src_ids and ev.subquestion_id != claim.subquestion_id:
                continue
            matches.append((ev_node_ids[idx], ev))
        elif ev.evidence_id in verif_ev_ids:
            is_unique_id = counts.get(ev.evidence_id, 0) <= 1
            if is_unique_id or ev.subquestion_id == claim.subquestion_id or ev.source_id in wanted_src_ids:
                matches.append((ev_node_ids[idx], ev))
        elif claim.claim_id in ev.supports_claims and (
            ev.subquestion_id == claim.subquestion_id or ev.source_id in wanted_src_ids
        ):
            matches.append((ev_node_ids[idx], ev))

    return matches


_QUESTION_STOPWORDS = frozenset({
    "what", "which", "where", "when", "whom", "whose", "does", "have", "been", "with",
    "from", "that", "this", "these", "those", "into", "about", "under", "over", "between",
    "versus", "effects", "effect", "clinical", "trial", "trials", "peer", "reviewed",
    "benchmarks", "benchmark", "production", "published", "evidence", "empirical",
    "improve", "improves", "proving", "prove", "evaluating", "study", "studies",
})


def _extract_topic_terms(question: str) -> list[str]:
    """Extract meaningful domain terms from the research question."""
    return [
        t for t in re.findall(r"[a-z0-9]+", question.lower())
        if (len(t) >= 3 or t.isdigit()) and t not in _QUESTION_STOPWORDS
    ]


def compute_question_relevance(
    question: str,
    claim: Claim,
    linked_sources: list[Source],
    linked_evidence: list[Evidence],
) -> tuple[float, bool]:
    """Check in pure Python whether the claim/sources actually address the research question.

    Returns (relevance_factor in [0.25, 1.0], is_off_topic).
    """
    terms = _extract_topic_terms(question)
    if not terms:
        return 1.0, False

    corpus_parts = [claim.statement]
    corpus_parts.extend(s.title for s in linked_sources if s.title)
    corpus_parts.extend(e.quote for e in linked_evidence if e.quote)
    haystack = _normalize_text(" ".join(corpus_parts))

    unique_terms = set(terms)
    matched = sum(1 for t in unique_terms if re.search(rf"\b{re.escape(t)}\b", haystack))

    if matched == 0:
        return 0.25, True
    if matched == 1 and len(unique_terms) >= 4:
        return 0.75, False
    return 1.0, False


def build_provenance_graph(
    sources: list[Source],
    evidence: list[Evidence],
    claims: list[Claim],
    verifications: list[VerificationResult],
    *,
    question: str = "",
) -> dict[str, Any]:
    """Compute deterministic Support Scores and assemble the Claim-Evidence Provenance Graph."""
    ground_evidence_quotes(sources, evidence)

    src_map = {s.source_id: s for s in sources}
    verif_map = {v.claim_id: v for v in verifications}

    # Guarantee unique graph node IDs even on legacy runs with duplicate ev_001 IDs
    ev_id_counts: dict[str, int] = {}
    ev_node_ids: dict[int, str] = {}
    for idx, ev in enumerate(evidence):
        count = ev_id_counts.get(ev.evidence_id, 0) + 1
        ev_id_counts[ev.evidence_id] = count
        ev_node_ids[idx] = ev.evidence_id if count == 1 else f"{ev.evidence_id}__{ev.source_id}"

    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []

    for s in sources:
        nodes.append({
            "id": s.source_id,
            "kind": "source",
            "label": s.title[:90] if s.title else s.url,
            "title": s.title,
            "url": s.url,
            "source_type": s.source_type,
            "authority_weight": _source_authority(s),
        })

    for idx, ev in enumerate(evidence):
        nid = ev_node_ids[idx]
        nodes.append({
            "id": nid,
            "display_id": ev.evidence_id,
            "kind": "evidence",
            "label": ev.quote[:110] + ("..." if len(ev.quote) > 110 else ""),
            "quote": ev.quote,
            "location": ev.location or "Source Text",
            "source_id": ev.source_id,
            "grounded_status": ev.grounded_status,
            "grounded_score": ev.grounded_score,
        })
        if ev.source_id in src_map:
            edges.append({
                "source": ev.source_id,
                "target": nid,
                "relation": "CONTAINS_QUOTE",
            })

    corroborated_claims = 0
    single_source_claims = 0
    off_topic_claims = 0
    support_scores: list[float] = []
    claim_sources_map: dict[str, set[str]] = {}

    for claim in claims:
        v = verif_map.get(claim.claim_id)
        status = v.status if v else claim.verification_status
        verdict_base = _VERDICT_WEIGHTS.get(status, 0.10)

        linked_ev = _resolve_claim_evidence(claim, evidence, ev_node_ids, verification=v, ev_id_counts=ev_id_counts)
        contradicting_ids = set(v.contradicting_evidence_ids) if v else set()

        distinct_sources: set[str] = set(s_id for s_id in claim.source_ids if s_id in src_map)
        supporting_grounded_sources: set[str] = set()
        grounded_vals: list[float] = []

        for nid, ev in linked_ev:
            if ev.source_id in src_map:
                distinct_sources.add(ev.source_id)
                if ev.evidence_id not in contradicting_ids and ev.grounded_status in ("verbatim", "partial"):
                    supporting_grounded_sources.add(ev.source_id)
            grounded_vals.append(ev.grounded_score)
            rel = "CONTRADICTS" if ev.evidence_id in contradicting_ids else "SUPPORTS"
            edges.append({
                "source": nid,
                "target": claim.claim_id,
                "relation": rel,
            })

        avg_ground = (sum(grounded_vals) / len(grounded_vals)) if grounded_vals else 0.0
        quote_grounding_pts = round(avg_ground * 0.20, 3)

        num_sources = len(distinct_sources)
        num_corrob_sources = len(supporting_grounded_sources)
        if num_corrob_sources >= 2 and status != "contradicted":
            corroboration_pts = 0.15
            corroborated_claims += 1
        elif num_corrob_sources == 1:
            corroboration_pts = 0.05
            single_source_claims += 1
        else:
            corroboration_pts = 0.0
            single_source_claims += 1

        max_auth = max((_source_authority(src_map[sid]) for sid in distinct_sources), default=0.0)
        authority_pts = round(max_auth, 3)

        linked_src_objs = [src_map[sid] for sid in distinct_sources if sid in src_map]
        linked_ev_objs = [ev for _, ev in linked_ev]
        rel_factor, is_off_topic = compute_question_relevance(
            question, claim, linked_src_objs, linked_ev_objs
        )
        if is_off_topic:
            off_topic_claims += 1

        raw_score = min(1.0, max(0.0, verdict_base + quote_grounding_pts + corroboration_pts + authority_pts))
        total_score = round(raw_score * rel_factor, 3)
        breakdown = {
            "verdict_base": verdict_base,
            "quote_grounding": quote_grounding_pts,
            "corroboration": corroboration_pts,
            "source_authority": authority_pts,
            "question_relevance": rel_factor,
        }

        claim.confidence = total_score
        if v is not None:
            v.support_score = total_score
            v.score_breakdown = breakdown

        support_scores.append(total_score)
        claim_sources_map[claim.claim_id] = distinct_sources

        nodes.append({
            "id": claim.claim_id,
            "kind": "claim",
            "label": claim.statement[:110] + ("..." if len(claim.statement) > 110 else ""),
            "statement": claim.statement,
            "status": status,
            "support_score": total_score,
            "score_breakdown": breakdown,
            "off_topic": is_off_topic,
            "source_count": num_sources,
            "evidence_count": len(linked_ev),
        })

    # Connect claims that share an underlying source (cross-claim provenance links)
    claim_ids = [c.claim_id for c in claims]
    for i in range(len(claim_ids)):
        for j in range(i + 1, len(claim_ids)):
            c1, c2 = claim_ids[i], claim_ids[j]
            shared = claim_sources_map[c1] & claim_sources_map[c2]
            if shared:
                edges.append({
                    "source": c1,
                    "target": c2,
                    "relation": "SHARED_SOURCE",
                    "shared_sources": sorted(shared),
                })

    total_ev = len(evidence)
    grounded_ev = sum(1 for e in evidence if e.grounded_status in ("verbatim", "partial"))
    verbatim_ev = sum(1 for e in evidence if e.grounded_status == "verbatim")
    total_cl = len(claims)
    supported_cl = sum(
        1 for c in claims if (verif_map[c.claim_id].status if c.claim_id in verif_map else c.verification_status) == "supported"
    )

    metrics = {
        "total_sources": len(sources),
        "total_evidence": total_ev,
        "total_claims": total_cl,
        "total_edges": len(edges),
        "quote_fidelity_rate": round(grounded_ev / total_ev, 3) if total_ev else 0.0,
        "verbatim_quote_rate": round(verbatim_ev / total_ev, 3) if total_ev else 0.0,
        "corroboration_rate": round(corroborated_claims / total_cl, 3) if total_cl else 0.0,
        "single_source_rate": round(single_source_claims / total_cl, 3) if total_cl else 0.0,
        "off_topic_rate": round(off_topic_claims / total_cl, 3) if total_cl else 0.0,
        "supported_rate": round(supported_cl / total_cl, 3) if total_cl else 0.0,
        "avg_support_score": round(sum(support_scores) / len(support_scores), 3) if support_scores else 0.0,
    }

    return {
        "nodes": nodes,
        "edges": edges,
        "metrics": metrics,
    }
