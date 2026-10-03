from cryonix.agents.base import BaseAgent
from cryonix.domain.models.source import Source
from cryonix.domain.models.evidence import Evidence
from cryonix.domain.models.claim import Claim


class EvidenceAgent(BaseAgent):
    """Extracts compact evidence snippets and atomic factual claims from sources (Section 5.3 & 13-14)."""

    async def extract(
        self,
        sources: list[Source],
        subquestion_id: str,
    ) -> tuple[list[Evidence], list[Claim]]:
        if not sources:
            return [], []

        source_summaries = "\n".join(
            f"[{s.source_id}] {s.title} ({s.url})\nContent snippet: {s.content_snippet}\nText extract: {s.full_content or ''}"
            for s in sources
        )

        system_prompt = (
            "You are the Cryonix Evidence Agent. Your responsibility is to analyze retrieved sources and "
            "extract (1) compact verifiable evidence snippets with exact quotes and locations, and "
            "(2) atomic factual claims supported by those snippets. Output strict JSON:\n"
            "{\n"
            '  "evidence": [{"evidence_id": "ev_001", "source_id": "src_...", "quote": "...", "location": "...", "subquestion_id": "...", "supports_claims": ["claim_..."], "relevance": "high"}],\n'
            '  "claims": [{"claim_id": "claim_001", "statement": "...", "importance": "HIGH|MEDIUM|LOW", "subquestion_id": "...", "source_ids": ["src_..."], "evidence_ids": ["ev_..."]}]\n'
            "}"
        )
        user_prompt = f"Extract evidence and claims for subquestion {subquestion_id} from sources:\n{source_summaries}"
        raw_output = await self.call_llm(system_prompt, user_prompt, max_tokens=1500)
        data = self.parse_json_safely(raw_output)

        evidence_list = [
            Evidence(
                evidence_id=ev.get("evidence_id", f"ev_{i+1:03d}"),
                source_id=ev.get("source_id", sources[0].source_id),
                quote=ev.get("quote", ""),
                location=ev.get("location"),
                subquestion_id=subquestion_id,
                supports_claims=ev.get("supports_claims", []),
                relevance=ev.get("relevance", "high"),
            )
            for i, ev in enumerate(data.get("evidence", []))
        ]

        claims_list = [
            Claim(
                claim_id=cl.get("claim_id", f"claim_{i+1:03d}"),
                statement=cl.get("statement", ""),
                importance=cl.get("importance", "MEDIUM"),
                subquestion_id=subquestion_id,
                source_ids=cl.get("source_ids", []),
                evidence_ids=cl.get("evidence_ids", []),
                verification_status="unverified",
            )
            for i, cl in enumerate(data.get("claims", []))
        ]

        return evidence_list, claims_list
