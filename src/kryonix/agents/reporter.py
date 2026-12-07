import re
from kryonix.agents.base import BaseAgent
from kryonix.domain.models.claim import Claim
from kryonix.domain.models.evidence import Evidence
from kryonix.domain.models.source import Source
from kryonix.domain.models.verification import VerificationResult
from kryonix.domain.models.report import ResearchReport, Finding


class ReportAgent(BaseAgent):
    """Synthesizes verified findings into a structured, cited research report (Section 5.5 & 17)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.last_warnings: list[str] = []

    async def generate_report(
        self,
        run_id: str,
        question: str,
        sources: list[Source],
        evidence: list[Evidence],
        claims: list[Claim],
        verifications: list[VerificationResult],
        *,
        run_warnings: list[str] | None = None,
    ) -> ResearchReport:
        self.last_warnings = []
        diagnostics = list(dict.fromkeys(w.strip() for w in (run_warnings or []) if w and w.strip()))
        verified_count = sum(1 for c in claims if c.verification_status == "supported")
        mixed_count = sum(1 for c in claims if c.verification_status == "mixed")
        insufficient_count = sum(1 for c in claims if c.verification_status in ["insufficient", "unverified"])

        # Never invoke LLM synthesis on empty context; report retrieval failures explicitly (Rule 9)
        if not sources or not evidence:
            fallback_md = self._build_structured_fallback(
                question=question,
                sources=sources,
                claims=claims,
                verifications=verifications,
                verified_count=verified_count,
                mixed_count=mixed_count,
                insufficient_count=insufficient_count,
                run_warnings=diagnostics,
            )
            return ResearchReport(
                run_id=run_id,
                title=f"Research Report: {question}",
                research_question=question,
                executive_summary=(
                    f"Incomplete retrieval for '{question}': retrieved {len(sources)} source(s) and "
                    f"{len(evidence)} evidence snippet(s). Explicit pipeline diagnostics were recorded."
                ),
                scope_and_method="Bounded retrieval aborted synthesis due to missing accessible evidence.",
                findings=[],
                conflicting_evidence=[],
                limitations=diagnostics or ["No accessible sources or extractable evidence were retrieved."],
                sources=sources,
                claims=claims,
                markdown_content=fallback_md,
            )

        ev_map = {e.evidence_id: e for e in evidence}
        ver_map = {v.claim_id: v for v in verifications}

        source_lines = [f"- [{s.source_id}] {s.title} ({s.url})" for s in sources]
        claim_bundles: list[str] = []
        for c in claims:
            v = ver_map.get(c.claim_id)
            ev_ids = list(dict.fromkeys((v.evidence_ids if v else []) + c.evidence_ids))
            contra_ids = v.contradicting_evidence_ids if v else []
            quote_lines = []
            for eid in ev_ids:
                ev = ev_map.get(eid)
                if ev:
                    cap = 900 if ("[TABLE]" in ev.quote or "|" in ev.quote) else 400
                    quote_lines.append(f'    * {eid} [{ev.source_id}] ({ev.location}): "{ev.quote[:cap]}"')
            for eid in contra_ids:
                ev = ev_map.get(eid)
                if ev:
                    cap = 900 if ("[TABLE]" in ev.quote or "|" in ev.quote) else 400
                    quote_lines.append(f'    * CONTRA {eid} [{ev.source_id}] ({ev.location}): "{ev.quote[:cap]}"')

            score_str = f"{round((v.support_score or 0.0) * 100)}%" if v else "N/A"
            reason_str = v.reason if v else "Not evaluated."
            lims = v.limitations if v and v.limitations else []
            claim_bundles.append(
                f"- [{c.claim_id}] ({c.verification_status.upper()}, Support Score {score_str}): {c.statement}\n"
                f"  Verifier Rationale: {reason_str}\n"
                f"  Limitations: {lims}\n"
                f"  Grounded Evidence:\n" + ("\n".join(quote_lines) if quote_lines else "    * None")
            )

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
            "- STRICT GROUNDING: Rely ONLY on the provided claims, verbatim evidence quotes, verifier rationales, and limitations below. NEVER invent unstated numbers, sample sizes, or study claims.\n"
            "- Every factual statement must cite bracketed IDs such as [src_..., claim_...].\n"
            "- Reflect `insufficient`, `mixed`, or `contradicted` uncertainty explicitly rather than smoothing over gaps.\n"
            "- When comparing 2+ systems, algorithms, or architectures, include a compact cited Markdown Comparison Table (`| System / Variant | Key Metrics & Properties | Scope / Dataset | Status |`) under `## Findings` populated ONLY from verified dossiers—label exact variants and write `Not evidenced` in any missing cell rather than guessing.\n"
            "- Explicitly report any Pipeline Warnings / Retrieval or Parsing Failures in `## Scope & Method` and `## Limitations`.\n"
            "- Keep each Finding concise (2–4 sentences or crisp bullets) so all 8 sections complete cleanly without truncation.\n"
            "- Never leave sections empty."
        )
        warnings_block = (
            "\n\nPipeline Diagnostics & Retrieval/Parsing Failures:\n" + "\n".join(f"- {w}" for w in diagnostics)
            if diagnostics
            else ""
        )
        user_prompt = (
            f"Generate a grounded report for question: '{question}'\n\n"
            f"Sources ({len(sources)}):\n" + "\n".join(source_lines) + "\n\n"
            f"Verified Claim Dossiers ({len(claims)}):\n" + "\n".join(claim_bundles) + warnings_block
        )

        raw_markdown = await self.call_llm(system_prompt, user_prompt, max_tokens=14000)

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

        # Guard against leaked reasoning scratchpads, placeholder headings, or mid-generation truncation
        is_scratchpad = (
            "<Title>" in markdown
            or "Need include" in markdown
            or "## Executive Summary\n## Research Question" in markdown
            or "## Findings" not in markdown
        )
        is_truncated = "## Limitations" not in markdown or "## Sources" not in markdown

        if is_scratchpad:
            self.last_warnings.append("ReportAgent output resembled scratchpad or lacked Findings; used structured fallback report.")
            markdown = self._build_structured_fallback(
                question=question,
                sources=sources,
                claims=claims,
                verifications=verifications,
                verified_count=verified_count,
                mixed_count=mixed_count,
                insufficient_count=insufficient_count,
                run_warnings=diagnostics + self.last_warnings,
            )
        elif is_truncated:
            self.last_warnings.append(
                "ReportAgent output truncated before closing required sections (Limitations/Sources); appended deterministic closing sections."
            )
            # Trim incomplete trailing fragment if it stopped mid-sentence without punctuation
            lines_clean = markdown.rstrip().splitlines()
            if lines_clean and not lines_clean[-1].strip().endswith((".", "!", "?", "`", "]", ")", "|")):
                lines_clean[-1] = lines_clean[-1].rstrip() + " *(truncated due to output limit)*"
            tail_lines = ["\n".join(lines_clean), ""]
            if "## Conflicting Evidence" not in markdown:
                tail_lines.append("## Conflicting Evidence")
                conflicts_list = [v for v in verifications if v.status in ["mixed", "contradicted"]]
                if conflicts_list:
                    tail_lines.extend(f"- [{v.claim_id}] {v.reason}" for v in conflicts_list)
                else:
                    tail_lines.append("No direct contradictions were flagged across verified claims.")
                tail_lines.append("")
            if "## Limitations" not in markdown:
                tail_lines.append("## Limitations")
                for w in diagnostics + self.last_warnings:
                    tail_lines.append(f"- **Pipeline Diagnostic:** {w}")
                tail_lines.append("- Report synthesis truncated mid-stream and was deterministically completed from verified dossiers.")
                tail_lines.append("")
            if "## Sources" not in markdown:
                tail_lines.append("## Sources")
                for s in sources:
                    tail_lines.append(f"- [{s.source_id}] **{s.title}** — {s.url}")
            markdown = "\n".join(tail_lines)

        findings = [
            Finding(
                finding_id=f"f-{i+1}",
                topic=f"Finding on {c.statement[:40]}...",
                summary=c.statement,
                claim_ids=[c.claim_id],
                status=c.verification_status,
            )
            for i, c in enumerate(claims)
        ]

        conflicts = [
            v.reason for v in verifications
            if v.status in ["mixed", "contradicted"]
        ]

        observed_limits: list[str] = list(diagnostics)
        seen_lims: set[str] = set(observed_limits)
        for v in verifications:
            for lim in v.limitations:
                clean_lim = lim.strip()
                if clean_lim and clean_lim not in seen_lims:
                    seen_lims.add(clean_lim)
                    observed_limits.append(clean_lim)
        limitations = observed_limits[:12] if observed_limits else [
            "Evidence gathered reflects publicly accessible peer-reviewed papers and technical documentation.",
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
        run_warnings: list[str] | None = None,
    ) -> str:
        """Build a clean, cited Section 17 markdown report if the LLM leaked reasoning or retrieval failed."""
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

        lim_lines = ["", "## Limitations"]
        if run_warnings:
            for w in run_warnings:
                lim_lines.append(f"- **Pipeline Diagnostic:** {w}")
        lim_lines.extend([
            "- Findings are bounded to publicly accessible peer-reviewed papers and technical documentation retrieved during this run.",
            "- Claims marked `insufficient` lacked complete quantitative or methodological detail in the extracted passage.",
            "",
            "## Sources",
        ])
        lines.extend(lim_lines)
        if not sources:
            lines.append("- No accessible sources were retrieved.")
        for s in sources:
            lines.append(f"- [{s.source_id}] **{s.title}** — {s.url}")
        return "\n".join(lines)
