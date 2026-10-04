import re
from kryonix.agents.base import BaseAgent
from kryonix.domain.models.claim import Claim
from kryonix.domain.models.evidence import Evidence
from kryonix.domain.models.source import Source
from kryonix.domain.models.verification import VerificationResult
from kryonix.domain.models.report import ResearchReport, Finding


class ReportAgent(BaseAgent):
    """Synthesizes verified findings into a structured, cited research report (Section 5.5 & 17)."""

    async def generate_report(
        self,
        run_id: str,
        question: str,
        sources: list[Source],
        evidence: list[Evidence],
        claims: list[Claim],
        verifications: list[VerificationResult],
    ) -> ResearchReport:
        verified_count = sum(1 for c in claims if c.verification_status == "supported")
        mixed_count = sum(1 for c in claims if c.verification_status == "mixed")
        insufficient_count = sum(1 for c in claims if c.verification_status in ["insufficient", "unverified"])

        system_prompt = (
            "You are the Kryonix Report Agent. Synthesize verified research material into a professional, "
            "rigorous markdown report following Section 17 format exactly:\n"
            "# Research Report: <Title>\n"
            "## Executive Summary\n"
            "## Research Question\n"
            "## Scope & Method\n"
            "## Findings\n"
            "### Finding 1 — ...\n"
            "## Conflicting Evidence\n"
            "## Limitations\n"
            "## Sources\n"
            "Ensure all factual statements include bracketed source/evidence citations e.g. [src_..., claim_...]. "
            "Do NOT include conversational meta-text, planning notes, or raw thinking."
        )
        user_prompt = (
            f"Generate report for question: '{question}'\n"
            f"Sources ({len(sources)}): {[s.source_id + ': ' + s.title for s in sources]}\n"
            f"Claims ({len(claims)}): {[c.claim_id + ': ' + c.statement + ' (' + c.verification_status + ')' for c in claims]}\n"
            f"Evidence count: {len(evidence)}"
        )

        raw_markdown = await self.call_llm(system_prompt, user_prompt, max_tokens=4000)

        # Strip any thinking tags
        markdown = re.sub(r"<think>.*?</think>", "", raw_markdown, flags=re.DOTALL).strip()
        if not markdown:
            markdown = raw_markdown.strip()

        # If model outputted chain-of-thought before the main title, slice from the main markdown header
        header_idx = markdown.find("# Research Report:")
        if header_idx != -1:
            markdown = markdown[header_idx:].strip()
        elif markdown.find("# ") != -1:
            markdown = markdown[markdown.find("# "):].strip()

        findings = [
            Finding(
                finding_id=f"f-{i+1}",
                topic=f"Finding on {c.statement[:40]}...",
                summary=c.statement,
                claim_ids=[c.claim_id],
                status=c.verification_status,
            )
            for i, c in enumerate(claims[:5])
        ]

        conflicts = [
            v.reason for v in verifications
            if v.status in ["mixed", "contradicted"]
        ]

        limitations = [
            "Evidence gathered reflects publicly accessible technical documentation, benchmarks, and articles.",
            "Verification status is bounded to explicit textual support extracted from retrieved sources.",
        ]

        return ResearchReport(
            run_id=run_id,
            title=f"Research Report: {question}",
            research_question=question,
            executive_summary=f"Synthesized findings for '{question}'. Verified claims: {verified_count}, Divergent/Mixed: {mixed_count}, Insufficient: {insufficient_count}.",
            scope_and_method="Multi-agent decomposition, public retrieval, evidence isolation, and independent verification.",
            findings=findings,
            conflicting_evidence=conflicts,
            limitations=limitations,
            sources=sources,
            claims=claims,
            markdown_content=markdown,
        )
