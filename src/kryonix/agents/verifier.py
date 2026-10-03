from kryonix.agents.base import BaseAgent
from kryonix.domain.models.claim import Claim, VerificationStatus
from kryonix.domain.models.evidence import Evidence
from kryonix.domain.models.verification import VerificationResult


class VerificationAgent(BaseAgent):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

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
        default_evidence = [{"id": e.evidence_id, "quote": e.quote} for e in evidence[:2]]

        claims_data = [
            {
                "claim_id": c.claim_id,
                "statement": c.statement,
                "associated_evidence": [
                    {"id": eid, "quote": evidence_map.get(eid, "")}
                    for eid in c.evidence_ids if eid in evidence_map
                ] or default_evidence,
            }
            for c in claims
        ]

        system_prompt = (
            "You are the Kryonix Verification Agent. Evaluate whether evidence supports, contradicts, "
            "or fails to establish each factual claim. NEVER output true or false. Use only: "
            "supported, contradicted, mixed, insufficient. Return strict valid JSON with key verifications: "
            "[{\"claim_id\": \"...\", \"status\": \"...\", \"evidence_ids\": [\"...\"], \"contradicting_evidence_ids\": [], \"reason\": \"...\", \"limitations\": []}]"
        )
        user_prompt = f"Verify each claim against the provided evidence snippets:\n{claims_data}"
        raw_output = await self.call_llm(system_prompt, user_prompt, max_tokens=3000)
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
                    reason=v.get("reason", "Verified against provided evidence"),
                    limitations=v.get("limitations", []),
                    verifier_model=self.model_name,
                )
            )

        verif_map = {r.claim_id: r for r in results}
        for claim in claims:
            if claim.claim_id in verif_map:
                claim.verification_status = verif_map[claim.claim_id].status

        return results
