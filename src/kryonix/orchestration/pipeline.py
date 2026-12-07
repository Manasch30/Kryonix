import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from kryonix.agents.evidence import EvidenceAgent
from kryonix.agents.planner import PlannerAgent
from kryonix.agents.reporter import ReportAgent
from kryonix.agents.researcher import ResearchAgent
from kryonix.agents.verifier import VerificationAgent
from kryonix.budgets.manager import BudgetManager
from kryonix.config.settings import KryonixSettings, get_settings
from kryonix.domain.models.run import RunContext
from kryonix.domain.services.provenance import build_provenance_graph
from kryonix.observability.logger import TerminalLogger
from kryonix.providers.base import LLMProvider, SearchProvider, SourceFetchProvider
from kryonix.providers.llm.agentrouter import AgentRouterProvider
from kryonix.providers.llm.mock import MockLLMProvider
from kryonix.providers.search.duckduckgo import DuckDuckGoSearchProvider
from kryonix.providers.search.mock import MockSearchProvider
from kryonix.providers.source.http import HttpSourceFetchProvider
from kryonix.providers.source.mock import MockSourceFetchProvider
from kryonix.storage.run_store import RunStore


DEPTH_PROFILES: dict[str, dict[str, int | bool]] = {
    "economic": {
        "max_subquestions": 3,
        "sources_per_subq": 2,
        "extract_chars": 4500,
        "max_claims": 5,
        "use_bm25": True,
        "batch_evidence": True,
    },
    "fast": {
        "max_subquestions": 2,
        "sources_per_subq": 1,
        "extract_chars": 2500,
        "max_claims": 4,
        "use_bm25": False,
        "batch_evidence": False,
    },
    "standard": {
        "max_subquestions": 4,
        "sources_per_subq": 2,
        "extract_chars": 4500,
        "max_claims": 6,
        "use_bm25": True,
        "batch_evidence": False,
    },
    "deep": {
        "max_subquestions": 5,
        "sources_per_subq": 2,
        "extract_chars": 6000,
        "max_claims": 10,
        "use_bm25": True,
        "batch_evidence": False,
    },
}


_IMPORTANCE_RANK: dict[str, int] = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}


def _select_balanced_claims(claims: list, max_claims: int) -> list:
    """Round-robin select highest-importance claims across subquestions up to `max_claims`."""
    if len(claims) <= max_claims:
        return claims
    buckets: dict[str, list] = {}
    for c in claims:
        buckets.setdefault(c.subquestion_id, []).append(c)
    for sq_claims in buckets.values():
        sq_claims.sort(key=lambda c: _IMPORTANCE_RANK.get(str(c.importance).upper(), 2))

    selected: list = []
    sq_keys = list(buckets.keys())
    while len(selected) < max_claims and any(buckets.values()):
        for sq_id in sq_keys:
            if buckets[sq_id] and len(selected) < max_claims:
                selected.append(buckets[sq_id].pop(0))
    return selected


class ResearchOrchestrator:
    """Core multi-agent pipeline orchestrator (Sections 7 & 39)."""

    def __init__(
        self,
        settings: KryonixSettings | None = None,
        llm_provider: LLMProvider | None = None,
        search_provider: SearchProvider | None = None,
        source_fetcher: SourceFetchProvider | None = None,
        run_store: RunStore | None = None,
    ):
        self.settings = settings or get_settings()
        self.run_store = run_store or RunStore(self.settings.runs_dir)
        self.llm_provider = llm_provider
        self.search_provider = search_provider
        self.source_fetcher = source_fetcher

    def _resolve_providers(self, mode: str) -> tuple[LLMProvider, SearchProvider, SourceFetchProvider]:
        """Resolve LLM, Search, and Source fetchers dynamically based on mode (live vs mock)."""
        is_live = mode == "live" or (mode == "hybrid" and self.settings.llm_provider in ("agentrouter", "gemini", "openai"))

        # LLM
        if self.llm_provider is not None:
            llm = self.llm_provider
        elif is_live:
            llm = AgentRouterProvider(settings=self.settings)
        else:
            llm = MockLLMProvider()

        # Search
        if self.search_provider is not None:
            search = self.search_provider
        elif is_live:
            search = DuckDuckGoSearchProvider(openalex_api_key=self.settings.openalex_api_key)
        else:
            search = MockSearchProvider()

        # Source Fetcher
        if self.source_fetcher is not None:
            fetcher = self.source_fetcher
        elif is_live:
            fetcher = HttpSourceFetchProvider()
        else:
            fetcher = MockSourceFetchProvider()

        return llm, search, fetcher

    def _resolve_extractor_llm(self, mode: str, primary_llm: LLMProvider) -> LLMProvider:
        """Route EvidenceAgent to a fast non-reasoning model while keeping reasoning for Verifier/Planner."""
        if self.llm_provider is not None or mode != "live":
            return primary_llm
        ext_url = self.settings.extractor_base_url
        ext_key = self.settings.extractor_api_key
        if not ext_url and self.settings.gemini_api_key and self.settings.agentrouter_api_key:
            ext_url = "https://generativelanguage.googleapis.com/v1beta/openai"
        if ext_url and "generativelanguage.googleapis.com" in ext_url.lower() and not ext_key:
            ext_key = self.settings.gemini_api_key
        if ext_url or ext_key:
            return AgentRouterProvider(
                settings=self.settings,
                api_key=ext_key or self.settings.gemini_api_key or self.settings.agentrouter_api_key,
                base_url=ext_url or self.settings.agentrouter_base_url,
            )
        return primary_llm

    async def execute(
        self,
        question: str,
        *,
        run_id: str | None = None,
        mode: str | None = None,
        depth: str | None = None,
        on_step: Callable[[str, str], None] | None = None,
        verbose: bool = True,
    ) -> RunContext:
        """Execute the 5-step bounded research loop end-to-end."""
        effective_mode = mode or self.settings.kryonix_mode
        effective_depth = depth or self.settings.kryonix_depth
        llm, search, fetcher = self._resolve_providers(effective_mode)
        extractor_llm = self._resolve_extractor_llm(effective_mode, llm)

        run_id = run_id or f"run_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
        run_dir = self.settings.runs_dir / run_id
        run_dir.mkdir(parents=True, exist_ok=True)

        logger = TerminalLogger(run_id=run_id, log_file=run_dir / "execution.log", verbose=verbose)
        logger.log_event("Init", f"Starting research run [mode={effective_mode}, depth={effective_depth}]")
        logger.log_event("Init", f"Question: \"{question}\"")

        ctx = RunContext(
            run_id=run_id,
            research_question=question,
            mode=effective_mode,
            depth=effective_depth,
            status="pending",
        )

        budget = BudgetManager(
            max_llm_calls=self.settings.max_llm_calls,
            max_search_calls=self.settings.max_search_calls,
            max_source_fetches=self.settings.max_source_fetches,
            max_sources=self.settings.max_sources,
            max_subquestions=self.settings.max_subquestions,
            max_verification_calls=self.settings.max_verification_calls,
            max_retries_per_request=self.settings.max_retries_per_request,
            max_concurrency=self.settings.max_concurrency,
            max_run_seconds=self.settings.max_run_seconds,
        )

        # Specialized Kryonix Agents
        planner = PlannerAgent(
            name="PlannerAgent",
            role_description="Decompose question into subquestions",
            llm=llm,
            budget=budget,
            model_name=self.settings.planner_model,
        )
        researcher = ResearchAgent(
            name="ResearchAgent",
            role_description="Retrieve public source candidates",
            llm=llm,
            budget=budget,
            model_name=self.settings.researcher_model,
            search_provider=search,
            source_fetcher=fetcher,
        )
        evidence_agent = EvidenceAgent(
            name="EvidenceAgent",
            role_description="Extract compact evidence and claims",
            llm=extractor_llm,
            budget=budget,
            model_name=self.settings.researcher_model,
        )
        verifier = VerificationAgent(
            name="VerificationAgent",
            role_description="Verify claims against evidence",
            llm=llm,
            budget=budget,
            model_name=self.settings.verifier_model,
        )
        reporter = ReportAgent(
            name="ReportAgent",
            role_description="Synthesize structured cited report",
            llm=llm,
            budget=budget,
            model_name=self.settings.planner_model,
        )

        profile = DEPTH_PROFILES.get(effective_depth, DEPTH_PROFILES["standard"])
        max_subq = min(int(profile["max_subquestions"]), self.settings.max_subquestions)
        sources_per_subq = int(profile["sources_per_subq"])
        extract_chars = int(profile["extract_chars"])
        max_claims = int(profile["max_claims"])
        use_bm25 = bool(profile["use_bm25"])
        batch_evidence = bool(profile["batch_evidence"])

        try:
            # 1. Planning
            ctx.status = "planning"
            if on_step:
                on_step("planning", "started")
            plan = await planner.plan(question, max_subquestions=max_subq)
            ctx.plan = plan
            if plan.core_theme or plan.target_entities:
                logger.log_event(
                    "Planner",
                    f"Core theme: {plan.core_theme or 'N/A'}",
                    details=[f"Target entities: {plan.target_entities}"] if plan.target_entities else None,
                )
            logger.log_subquestions(plan.subquestions)
            if on_step:
                on_step("planning", "completed")

            # 2. Researching (Retrieval)
            ctx.status = "researching"
            if on_step:
                on_step("researching", "started")
            existing_urls: set[str] = set()
            for subq in plan.subquestions:
                sub_sources = await researcher.research_subquestion(
                    subq,
                    existing_urls,
                    limit=sources_per_subq,
                    target_entities=plan.target_entities,
                    core_theme=plan.core_theme,
                )
                ctx.sources.extend(sub_sources)
                for w in getattr(researcher, "last_warnings", []) or []:
                    if w not in ctx.warnings:
                        ctx.warnings.append(w)
                        logger.log_warning("Researcher", w)
                logger.log_sources_found(subq.id, sub_sources)
            if not ctx.sources:
                msg = "CRITICAL: Zero accessible sources were retrieved across all subquestions."
                ctx.warnings.append(msg)
                logger.log_warning("Researcher", msg)
            if on_step:
                on_step("researching", "completed")

            # 3. Evidence extraction
            ctx.status = "extracting"
            if on_step:
                on_step("evidence_extraction", "started")
            if batch_evidence and ctx.sources:
                # Economic mode: batch sources into 2 calls max to minimize reasoning-token overhead
                mid = max(1, (len(ctx.sources) + 1) // 2)
                batches = [ctx.sources[:mid], ctx.sources[mid:]] if len(ctx.sources) > 1 else [ctx.sources]
                for idx, batch in enumerate(batches):
                    if not batch:
                        continue
                    subq_label = plan.subquestions[min(idx, len(plan.subquestions) - 1)].id
                    ev_list, cl_list = await evidence_agent.extract(
                        batch,
                        subq_label,
                        query_hint=question,
                        max_chars=extract_chars,
                        use_bm25=use_bm25,
                    )
                    ctx.evidence.extend(ev_list)
                    ctx.claims.extend(cl_list)
                    for w in getattr(evidence_agent, "last_warnings", []) or []:
                        if w not in ctx.warnings:
                            ctx.warnings.append(w)
                            logger.log_warning("Evidence", w)
                    logger.log_evidence_extracted(f"batch-{idx + 1}", len(ev_list), len(cl_list))
            else:
                for subq in plan.subquestions:
                    sub_sources = [s for s in ctx.sources if s.subquestion_id == subq.id]
                    hint = f"{subq.question} {' '.join(subq.search_strategy)}"
                    ev_list, cl_list = await evidence_agent.extract(
                        sub_sources or ctx.sources[:2],
                        subq.id,
                        query_hint=hint,
                        max_chars=extract_chars,
                        use_bm25=use_bm25,
                    )
                    ctx.evidence.extend(ev_list)
                    ctx.claims.extend(cl_list)
                    for w in getattr(evidence_agent, "last_warnings", []) or []:
                        if w not in ctx.warnings:
                            ctx.warnings.append(w)
                            logger.log_warning("Evidence", w)
                    logger.log_evidence_extracted(subq.id, len(ev_list), len(cl_list))
            if not ctx.evidence:
                msg = "CRITICAL: Zero evidence snippets could be extracted; downstream report cannot establish claims."
                if msg not in ctx.warnings:
                    ctx.warnings.append(msg)
                    logger.log_warning("Evidence", msg)
            if on_step:
                on_step("evidence_extraction", "completed")

            # Assign globally unique evidence IDs across subquestions so links never collide
            ev_id_remap: dict[tuple[str, str], str] = {}
            for idx, ev in enumerate(ctx.evidence, start=1):
                new_ev_id = f"ev_{idx:03d}"
                ev_id_remap[(ev.subquestion_id, ev.evidence_id)] = new_ev_id
                ev.evidence_id = new_ev_id

            # Deduplicate, balance across subquestions by importance, then assign global claim IDs
            raw_unique = []
            seen_statements = set()
            for c in ctx.claims:
                c.evidence_ids = [ev_id_remap.get((c.subquestion_id, eid), eid) for eid in c.evidence_ids]
                stmt_key = c.statement.strip().lower()
                if stmt_key and stmt_key not in seen_statements:
                    seen_statements.add(stmt_key)
                    raw_unique.append(c)

            selected_claims = _select_balanced_claims(raw_unique, max_claims)
            claim_id_remap: dict[tuple[str, str], str] = {}
            for idx, c in enumerate(selected_claims, start=1):
                new_cl_id = f"claim_{idx:03d}"
                claim_id_remap[(c.subquestion_id, c.claim_id)] = new_cl_id
                c.claim_id = new_cl_id
            for ev in ctx.evidence:
                ev.supports_claims = [
                    claim_id_remap[(ev.subquestion_id, cid)]
                    for cid in ev.supports_claims
                    if (ev.subquestion_id, cid) in claim_id_remap
                ]
            ctx.claims = selected_claims

            # 4. Verification
            ctx.status = "verifying"
            if on_step:
                on_step("verification", "started")
            verifications = await verifier.verify(ctx.claims, ctx.evidence)
            for w in getattr(verifier, "last_warnings", []) or []:
                if w not in ctx.warnings:
                    ctx.warnings.append(w)
                    logger.log_warning("Verifier", w)
            ctx.verifications.extend(verifications)
            ctx.provenance_graph = build_provenance_graph(
                ctx.sources, ctx.evidence, ctx.claims, ctx.verifications, question=question
            )
            cl_map = {c.claim_id: c.statement for c in ctx.claims}
            for v in verifications:
                logger.log_verification_result(v.claim_id, cl_map.get(v.claim_id, ""), v.status, v.reason)
            g_metrics = ctx.provenance_graph.get("metrics", {})
            logger.log_event(
                "Verifier",
                f"Provenance Graph: Quote Fidelity {int(g_metrics.get('quote_fidelity_rate', 0)*100)}% | "
                f"Avg Support Score {int(g_metrics.get('avg_support_score', 0)*100)}%",
            )
            if on_step:
                on_step("verification", "completed")

            # 5. Report synthesis
            ctx.status = "reporting"
            if on_step:
                on_step("report_generation", "started")
            report = await reporter.generate_report(
                run_id=run_id,
                question=question,
                sources=ctx.sources,
                evidence=ctx.evidence,
                claims=ctx.claims,
                verifications=ctx.verifications,
                run_warnings=ctx.warnings,
            )
            for w in getattr(reporter, "last_warnings", []) or []:
                if w not in ctx.warnings:
                    ctx.warnings.append(w)
                    logger.log_warning("Reporter", w)
            ctx.report = report
            ctx.status = "completed"
            logger.log_event("Reporter", f"Synthesized report with {len(report.findings)} findings & citations")
            if on_step:
                on_step("report_generation", "completed")

        except Exception as e:
            ctx.status = "failed"
            ctx.error_message = str(e)
            logger.log_event("Error", f"Pipeline execution failed: {e}")
            raise e
        finally:
            ctx.updated_at = datetime.now(timezone.utc)
            ctx.budget_summary = budget.get_summary()
            self.run_store.save_run(ctx)
            logger.log_budget_summary(ctx.budget_summary)
            logger.log_event("Storage", f"All artifacts saved to {run_dir}")

        return ctx
