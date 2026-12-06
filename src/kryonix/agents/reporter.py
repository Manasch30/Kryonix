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
            "rigorous markdown report using these exact section headings:\n"
            "1. # Research Report: [Concise Title]\n"
            "2. ## Executive Summary\n"
            "3. ## Research Question\n"
            "4. ## Scope & Method\n"
            "5. ## Findings (with ### Finding 1 — ... subsections)\n"
            "6. ## Conflicting Evidence\n"
            "7. ## Limitations\n"
            "8. ## Sources\n"
            "Rules:\n"
            "- Output ONLY the final polished Markdown report. Do NOT include planning notes, outlines, or raw thinking.\n"
            "- Every factual statement must cite bracketed IDs such as [src_..., claim_...].\n"
            "- Never leave sections empty."
        )
        user_prompt = (
            f"Generate report for question: '{question}'\n"
            f"Sources ({len(sources)}): {[s.source_id + ': ' + s.title for s in sources]}\n"
            f"Claims ({len(claims)}): {[c.claim_id + ': ' + c.statement + ' (' + c.verification_status + ')' for c in claims]}\n"
            f"Evidence count: {len(evidence)}"
        )

        raw_markdown = await self.call_llm(system_prompt, user_prompt, max_tokens=8000)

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

        # Guard against leaked reasoning scratchpads or placeholder headings
        is_scratchpad = (
            "<Title>" in markdown
            or "Need include" in markdown
            or "## Executive Summary\n## Research Question" in markdown
            or "## Findings" not in markdown
        )
        if is_scratchpad:
            markdown = self._build_structured_fallback(
                question=question,
                sources=sources,
                claims=claims,
                verifications=verifications,
                verified_count=verified_count,
                mixed_count=mixed_count,
                insufficient_count=insufficient_count,
            )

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

    @staticmethod
    def _build_structured_fallback(
        *,
        question: str,
        sources: list[Source],
        claims: list[Claim],
        verifications: list[VerificationResult],
        verified_count: int,
        mixed_count: int,
        insufficient_count: int,
    ) -> str:
        """Build a clean, cited Section 17 markdown report if the LLM leaked reasoning."""
        verif_map = {v.claim_id: v for v in verifications}
        lines = [
            f"# Research Report: {question}",
            "",
            "## Executive Summary",
            f"This report synthesizes **{len(sources)}** retrieved sources and **{len(claims)}** extracted claims "
            f"(**{verified_count}** supported, **{mixed_count}** mixed, **{insufficient_count}** insufficient).",
            "",
            "## Research Question",
            f"**{question}**",
            "",
            "## Scope & Method",
            f"Bounded multi-agent pipeline: query decomposition, public retrieval across {len(sources)} sources, "
            f"verbatim evidence extraction, and independent claim verification.",
            "",
            "## Findings",
        ]
        if not claims:
            lines.append("No verifiable claims were extracted from the retrieved sources.")
        else:
            for idx, c in enumerate(claims, 1):
                v = verif_map.get(c.claim_id)
                src_refs = ", ".join(c.source_ids) if c.source_ids else "no source"
                lines.append(f"### Finding {idx} — {c.verification_status.upper()} [{c.claim_id}; {src_refs}]")
                lines.append(f"{c.statement} [{c.claim_id}]")
                if v and v.reason:
                    lines.append(f"- **Verification:** {v.reason}")
                lines.append("")

        lines.extend(["## Conflicting Evidence"])
        conflicts = [v for v in verifications if v.status in ["mixed", "contradicted"]]
        if conflicts:
            for v in conflicts:
                lines.append(f"- [{v.claim_id}] {v.reason}")
        else:
            lines.append("No direct contradictions were flagged across verified claims.")

        lines.extend([
            "",
            "## Limitations",
            "- Findings are bounded to publicly accessible open-access papers and encyclopedic sources retrieved during this run.",
            "- Claims marked `insufficient` lacked complete quantitative or methodological detail in the extracted passage.",
            "",
            "## Sources",
        ])
        for s in sources:
            lines.append(f"- [{s.source_id}] **{s.title}** — {s.url}")
        return "\n".join(lines)
