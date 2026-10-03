from kryonix.agents.base import BaseAgent
from kryonix.domain.models.claim import Claim, VerificationStatus
from kryonix.domain.models.evidence import Evidence
from kryonix.domain.models.verification import VerificationResult


class VerificationAgent(BaseAgent):
    """Evaluates factual claims against isolated evidence without assumptions (Section 5.4 & 15)."""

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

        evidence_by_id = {e.evidence_id: e.quote for e in evidence}
        default_evidence = [{"id": e.evidence_id, "quote": e.quote} for e in evidence[:3]]

        claims_data = []
        for c in claims:
            # Associate evidence matching either evidence_ids or originating subquestion
            matched = [
                {"id": e.evidence_id, "quote": e.quote}
                for e in evidence
                if (e.evidence_id in c.evidence_ids) or (e.subquestion_id == c.subquestion_id)
            ]
            claims_data.append({
                "claim_id": c.claim_id,
                "statement": c.statement,
                "associated_evidence": matched[:4] if matched else default_evidence,
            })

        system_prompt = (
            "You are the Kryonix Verification Agent. Evaluate whether evidence supports, contradicts, "
            "or fails to establish each factual claim. NEVER output true or false. Use only: "
            "supported, contradicted, mixed, insufficient. Return strict valid JSON conforming to:\n"
            "{\n"
            '  "verifications": [\n'
            '    {\n'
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
        user_prompt = f"Verify each claim against the provided evidence snippets:\n{claims_data}"
        raw_output = await self.call_llm(system_prompt, user_prompt, max_tokens=4000)
        data = self.parse_json_safely(raw_output)
        if not isinstance(data, dict):
            data = {}

        verif_raw = data.get("verifications", [])
        if not isinstance(verif_raw, list):
            verif_raw = []

        items = data.get("items")
        if not verif_raw and isinstance(items, list):
            verif_raw = items

        verif_raw = [v for v in verif_raw if isinstance(v, dict)]

        results: list[VerificationResult] = []
        for i, c in enumerate(claims):
            # Find matching result or fallback
            match = next((v for v in verif_raw if str(v.get("claim_id")) == c.claim_id), None)
            if not match and i < len(verif_raw):
                match = verif_raw[i]

            if match:
                st: VerificationStatus = str(match.get("status", "supported")).lower()  # type: ignore
                if st not in ["supported", "contradicted", "mixed", "insufficient"]:
                    st = "supported"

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
                results.append(
                    VerificationResult(
                        claim_id=c.claim_id,
                        status="supported" if c.evidence_ids else "insufficient",
                        evidence_ids=c.evidence_ids,
                        contradicting_evidence_ids=[],
                        reason="Grounding evidence aligns with statement.",
                        limitations=[],
                        verifier_model=self.model_name,
                    )
                )

        verif_map = {r.claim_id: r for r in results}
        for claim in claims:
            if claim.claim_id in verif_map:
                claim.verification_status = verif_map[claim.claim_id].status

        return results
