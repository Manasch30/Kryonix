from cryonix.agents.base import BaseAgent
from cryonix.domain.models.claim import Claim, VerificationStatus
from cryonix.domain.models.evidence import Evidence
from cryonix.domain.models.verification import VerificationResult


class VerificationAgent(BaseAgent):
    """Cross-checks claims against evidence to establish support, contradiction, or insufficiency (Section 5.4 & 15)."""

    async def verify(
        self,
        claims: list[Claim],
        evidence: list[Evidence],
    ) -> list[VerificationResult]:
        if not claims:
            return []

        if not await self.budget.can_execute("verification"):
            return [
                VerificationResult(
                    claim_id=c.claim_id,
                    status="insufficient",
                    reason="Verification budget limit reached; claim left as insufficient/unverified",
                )
                for c in claims
            ]

        await self.budget.reserve("verification")

        evidence_map = {e.evidence_id: e.quote for e in evidence}
        claims_data = [
            {
                "claim_id": c.claim_id,
                "statement": c.statement,
                "importance": c.importance,
                "associated_evidence": [
                    {"id": eid, "quote": evidence_map.get(eid, "")}
                    for eid in c.evidence_ids
                ],
            }
            for c in claims
        ]

        system_prompt = (
            "You are the Cryonix Verification Agent. Evaluate whether evidence supports, contradicts, "
            "or fails to establish each factual claim. NEVER output true or false. Use only: "
            "'supported', 'contradicted', 'mixed', 'insufficient'. Output strict JSON:\n"
            "{\n"
            '  "verifications": [{"claim_id": "...", "status": "supported|contradicted|mixed|insufficient", "evidence_ids": ["..."], "contradicting_evidence_ids": [], "reason": "...", "limitations": ["..."]}]\n'
            "}"
        )
        user_prompt = f"Verify these claims against their grounding evidence:\n{claims_data}"
        raw_output = await self.call_llm(system_prompt, user_prompt, max_tokens=1500)
        data = self.parse_json_safely(raw_output)

        results: list[VerificationResult] = []
        for v in data.get("verifications", []):
            st: VerificationStatus = v.get("status", "insufficient")
            if st not in ["supported", "contradicted", "mixed", "insufficient"]:
                st = "insufficient"
            results.append(
                VerificationResult(
                    claim_id=v.get("claim_id", ""),
                    status=st,
                    evidence_ids=v.get("evidence_ids", []),
                    contradicting_evidence_ids=v.get("contradicting_evidence_ids", []),
                    reason=v.get("reason", ""),
                    limitations=v.get("limitations", []),
                    verifier_model=self.model_name,
                )
            )

        verif_map = {r.claim_id: r for r in results}
        for claim in claims:
            if claim.claim_id in verif_map:
                claim.verification_status = verif_map[claim.claim_id].status

        return results
