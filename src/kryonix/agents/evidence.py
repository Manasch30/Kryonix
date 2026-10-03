from kryonix.agents.base import BaseAgent
from kryonix.domain.models.source import Source
from kryonix.domain.models.evidence import Evidence
from kryonix.domain.models.claim import Claim, ClaimImportance


class EvidenceAgent(BaseAgent):
    """Extracts compact evidence snippets and atomic factual claims from sources (Section 5.3 & 13-14)."""

    async def extract(
        self,
        sources: list[Source],
        subquestion_id: str,
    ) -> tuple[list[Evidence], list[Claim]]:
        if not sources:
            return [], []

        # Build concise summaries with truncated extracts
        source_blocks = []
        for s in sources:
            extract_snip = (s.full_content or s.content_snippet or "")[:2500]
            source_blocks.append(
                f"[{s.source_id}] {s.title} ({s.url})\nSummary: {s.content_snippet}\nExtract:\n{extract_snip}"
            )
        source_summaries = "\n---\n".join(source_blocks)

        system_prompt = (
            "You are the Kryonix Evidence Agent. Your responsibility is to analyze retrieved sources and "
            "extract (1) compact verifiable evidence snippets with exact quotes and locations, and "
            "(2) atomic factual claims supported by those snippets. Output strict JSON conforming to this schema:\n"
            "{\n"
            '  "evidence": [{"evidence_id": "ev_001", "source_id": "src_...", "quote": "...", "location": "...", "subquestion_id": "...", "supports_claims": ["claim_001"], "relevance": "high"}],\n'
            '  "claims": [{"claim_id": "claim_001", "statement": "...", "importance": "HIGH", "subquestion_id": "...", "source_ids": ["src_..."], "evidence_ids": ["ev_001"]}]\n'
            "}"
        )
        user_prompt = f"Extract evidence and claims for subquestion {subquestion_id} from sources:\n{source_summaries}"
        raw_output = await self.call_llm(system_prompt, user_prompt, max_tokens=4000)
        data = self.parse_json_safely(raw_output)
        if not isinstance(data, dict):
            data = {}

        ev_raw = data.get("evidence", [])
        cl_raw = data.get("claims", [])

        if not isinstance(ev_raw, list):
            ev_raw = []
        if not isinstance(cl_raw, list):
            cl_raw = []

        # If data has items list, extract dicts safely
        items = data.get("items")
        if isinstance(items, list):
            for it in items:
                if isinstance(it, dict):
                    if "quote" in it:
                        ev_raw.append(it)
                    elif "statement" in it:
                        cl_raw.append(it)

        # Filter strictly to dicts
        ev_raw = [ev for ev in ev_raw if isinstance(ev, dict)]
        cl_raw = [cl for cl in cl_raw if isinstance(cl, dict)]

        # Fallback if model failed to extract anything
        if not ev_raw and sources:
            src = sources[0]
            snip = (src.content_snippet or src.full_content or "Source content available")[:250]
            ev_raw = [{
                "evidence_id": "ev_001",
                "source_id": src.source_id,
                "quote": snip,
                "location": "Source Text",
                "subquestion_id": subquestion_id,
                "supports_claims": ["claim_001"],
                "relevance": "high",
            }]
            cl_raw = [{
                "claim_id": "claim_001",
                "statement": f"Findings reported in {src.title}: {snip[:120]}...",
                "importance": "MEDIUM",
                "subquestion_id": subquestion_id,
                "source_ids": [src.source_id],
                "evidence_ids": ["ev_001"],
            }]

        evidence_list = []
        for i, ev in enumerate(ev_raw):
            supports = ev.get("supports_claims", [])
            if not isinstance(supports, list):
                supports = [str(supports)] if supports else []
            evidence_list.append(
                Evidence(
                    evidence_id=str(ev.get("evidence_id", f"ev_{i+1:03d}")),
                    source_id=str(ev.get("source_id", sources[0].source_id)),
                    quote=str(ev.get("quote", "")),
                    location=str(ev.get("location", "Main text")),
                    subquestion_id=subquestion_id,
                    supports_claims=[str(x) for x in supports],
                    relevance=str(ev.get("relevance", "high")),
                )
            )

        claims_list: list[Claim] = []
        for i, cl in enumerate(cl_raw):
            raw_imp = str(cl.get("importance", "MEDIUM")).upper()
            if raw_imp not in ["LOW", "MEDIUM", "HIGH", "CRITICAL"]:
                raw_imp = "MEDIUM"

            src_ids = cl.get("source_ids", [sources[0].source_id])
            if not isinstance(src_ids, list):
                src_ids = [str(src_ids)] if src_ids else [sources[0].source_id]

            ev_ids = cl.get("evidence_ids", [evidence_list[0].evidence_id if evidence_list else "ev_001"])
            if not isinstance(ev_ids, list):
                ev_ids = [str(ev_ids)] if ev_ids else []

            claims_list.append(
                Claim(
                    claim_id=str(cl.get("claim_id", f"claim_{i+1:03d}")),
                    statement=str(cl.get("statement", "")),
                    importance=raw_imp,  # type: ignore
                    subquestion_id=subquestion_id,
                    source_ids=[str(s) for s in src_ids],
                    evidence_ids=[str(e) for e in ev_ids],
                    verification_status="unverified",
                )
            )

        return evidence_list, claims_list
