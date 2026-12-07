import math
import re
from kryonix.agents.base import BaseAgent
from kryonix.domain.models.claim import Claim, VerificationStatus
from kryonix.domain.models.evidence import Evidence
from kryonix.domain.models.verification import VerificationResult

_VALID_STATUSES: frozenset[str] = frozenset({"supported", "contradicted", "mixed", "insufficient"})
_CLAIM_STOPWORDS: frozenset[str] = frozenset({
    "that", "with", "from", "this", "have", "were", "been", "they", "their",
    "which", "when", "where", "while", "during", "between", "among", "after",
    "before", "compared", "versus", "using", "also", "more", "than", "into",
})


def _content_terms(text: str) -> set[str]:
    return {
        t for t in re.findall(r"[a-z0-9]+", text.lower())
        if len(t) >= 4 and t not in _CLAIM_STOPWORDS
    }


def _select_evidence_for_claim(claim: Claim, evidence: list[Evidence], limit: int = 5) -> list[dict[str, str]]:
    """Select direct evidence plus top lexically related cross-source evidence for corroboration checks."""
    if not evidence:
        return []

    claim_terms = _content_terms(claim.statement)
    seen_ids: set[str] = set()
    chosen: list[Evidence] = []

    # 1. Direct evidence linked to the claim
    for ev in evidence:
        if ev.evidence_id in claim.evidence_ids and ev.evidence_id not in seen_ids:
            seen_ids.add(ev.evidence_id)
            chosen.append(ev)

    # 2. Candidate pool ranked by cross-source lexical overlap and subquestion affinity
    candidates: list[tuple[int, int, int, Evidence]] = []
    chosen_sources = {ev.source_id for ev in chosen}
    for ev in evidence:
        if ev.evidence_id in seen_ids:
            continue
        ev_terms = _content_terms(ev.quote)
        shared = len(claim_terms & ev_terms)
        same_sq = 1 if ev.subquestion_id == claim.subquestion_id else 0
        if shared >= 2 or same_sq:
            new_source = 1 if ev.source_id not in chosen_sources else 0
            candidates.append((new_source, shared, same_sq, ev))

    candidates.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    for _, _, _, ev in candidates:
        if len(chosen) >= limit:
            break
        seen_ids.add(ev.evidence_id)
        chosen_sources.add(ev.source_id)
        chosen.append(ev)

    if not chosen:
        chosen = evidence[: min(3, len(evidence))]

    return [{"id": ev.evidence_id, "source_id": ev.source_id, "quote": ev.quote} for ev in chosen]


class VerificationAgent(BaseAgent):
    """Evaluates factual claims against isolated evidence without assumptions (Section 5.4 & 15)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.last_warnings: list[str] = []

    async def _verify_batch(
        self,
        batch_claims: list[Claim],
        evidence: list[Evidence],
    ) -> list[VerificationResult]:
        if not await self.budget.can_execute("verification") or not await self.budget.can_execute("llm"):
            self.last_warnings.append(
                f"Verification budget limit prevented evaluating {len(batch_claims)} claim(s): {[c.claim_id for c in batch_claims]}"
            )
            return [
                VerificationResult(
                    claim_id=c.claim_id,
                    status="insufficient",
                    reason="Verification budget limit reached; claim left as insufficient pending review.",
                    verifier_model=self.model_name,
                )
                for c in batch_claims
            ]

        await self.budget.reserve("verification")

        claims_data = [
            {
                "claim_id": c.claim_id,
                "statement": c.statement,
                "associated_evidence": _select_evidence_for_claim(c, evidence),
            }
            for c in batch_claims
        ]

        system_prompt = (
            "You are the Kryonix Verification Agent. Evaluate whether evidence supports, contradicts, "
            "or fails to establish each factual claim. NEVER output true or false. Use only: "
            "supported, contradicted, mixed, insufficient. Add another source's evidence ID to `evidence_ids` "
            "ONLY when that quote independently confirms the same specific factual claim (never cite mere topic "
            "or background overlap). Put conflicting or boundary-negating evidence IDs in `contradicting_evidence_ids`, "
            "and note population, dosage, sample-size, or scope limitations. "
            "Return strict valid JSON conforming to:\n"
            "{\n"
            '  "verifications": [\n'
            "    {\n"
            '      "claim_id": "...",\n'
            '      "status": "supported|contradicted|mixed|insufficient",\n'
            '      "evidence_ids": ["..."],\n'
            '      "contradicting_evidence_ids": [],\n'
            '      "reason": "Detailed objective rationale citing evidence",\n'
            '      "limitations": ["..."]\n'
            "    }\n"
            "  ]\n"
            "}"
        )
        user_prompt = f"Verify each claim strictly against the provided evidence snippets:\n{claims_data}"
        data: dict = {}
        for attempt in range(2):
            if attempt > 0 and not await self.budget.can_execute("llm"):
                break
            raw_output = await self.call_llm(system_prompt, user_prompt, max_tokens=8000)
            parsed = self.parse_json_safely(raw_output)
            if isinstance(parsed, dict) and (parsed.get("verifications") or parsed.get("items")):
                data = parsed
                break

        verif_raw = data.get("verifications", [])
        if not isinstance(verif_raw, list):
            verif_raw = []

        items = data.get("items")
        if not verif_raw and isinstance(items, list):
            verif_raw = items

        verif_raw = [v for v in verif_raw if isinstance(v, dict)]

        results: list[VerificationResult] = []
        for i, c in enumerate(batch_claims):
            match = next((v for v in verif_raw if str(v.get("claim_id")) == c.claim_id), None)
            if not match and i < len(verif_raw):
                match = verif_raw[i]

            if match:
                raw_status = str(match.get("status", "insufficient")).lower().strip()
                st: VerificationStatus = raw_status if raw_status in _VALID_STATUSES else "insufficient"  # type: ignore

                ev_ids = match.get("evidence_ids", c.evidence_ids)
                if not isinstance(ev_ids, list):
                    ev_ids = [str(ev_ids)] if ev_ids else []

                contra_ids = match.get("contradicting_evidence_ids", [])
                if not isinstance(contra_ids, list):
                    contra_ids = [str(contra_ids)] if contra_ids else []

                limits = match.get("limitations", [])
                if not isinstance(limits, list):
                    limits = [str(limits)] if limits else []

                results.append(
                    VerificationResult(
                        claim_id=c.claim_id,
                        status=st,
                        evidence_ids=[str(x) for x in ev_ids],
                        contradicting_evidence_ids=[str(x) for x in contra_ids],
                        reason=str(match.get("reason", "Verified against provided evidence quotes.")),
                        limitations=[str(x) for x in limits],
                        verifier_model=self.model_name,
                    )
                )
            else:
                # Fail closed: unparsed verification must NEVER default to "supported"
                self.last_warnings.append(
                    f"VerificationAgent failed JSON parsing for {c.claim_id}; defaulted to insufficient pending review."
                )
                results.append(
                    VerificationResult(
                        claim_id=c.claim_id,
                        status="insufficient",
                        evidence_ids=c.evidence_ids,
                        contradicting_evidence_ids=[],
                        reason="Verification response could not be parsed cleanly; left as insufficient pending review.",
                        limitations=["Automated verification output failed JSON parsing and was withheld from support."],
                        verifier_model=self.model_name,
                    )
                )
        return results

    async def verify(
        self,
        claims: list[Claim],
        evidence: list[Evidence],
    ) -> list[VerificationResult]:
        self.last_warnings = []
        if not claims:
            return []

        avail_verif = max(
            0,
            getattr(self.budget, "max_verification_calls", 5)
            - getattr(getattr(self.budget, "_usage", None), "verification_calls", 0),
        )
        avail_llm = max(
            0,
            getattr(self.budget, "max_llm_calls", 15)
            - getattr(getattr(self.budget, "_usage", None), "llm_calls", 0),
        )
        max_batches = min(avail_verif, avail_llm, 4)

        if max_batches <= 0 or not await self.budget.can_execute("verification"):
            self.last_warnings.append(
                f"VerificationAgent skipped all {len(claims)} claim(s) due to exhausted verification/LLM budget."
            )
            results = [
                VerificationResult(
                    claim_id=c.claim_id,
                    status="insufficient",
                    reason="Verification budget limit reached; claim left as insufficient pending review.",
                    verifier_model=self.model_name,
                )
                for c in claims
            ]
        else:
            num_batches = min(max_batches, max(1, math.ceil(len(claims) / 3)))
            base_size, extra = divmod(len(claims), num_batches)
            batches = []
            offset = 0
            for idx in range(num_batches):
                size = base_size + (1 if idx < extra else 0)
                if size > 0:
                    batches.append(claims[offset : offset + size])
                    offset += size
            # Execute sequentially to avoid concurrent gateway rate limits while preserving small <=3-claim batches
            results = []
            for batch in batches:
                results.extend(await self._verify_batch(batch, evidence))

        verif_map = {r.claim_id: r for r in results}
        for claim in claims:
            if claim.claim_id in verif_map:
                claim.verification_status = verif_map[claim.claim_id].status

        return results
