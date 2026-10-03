import asyncio
import uuid
from datetime import datetime, timezone
from typing import Any, Callable
from kryonix.config.settings import KryonixSettings, get_settings
from kryonix.budgets.manager import BudgetManager
from kryonix.domain.models.run import RunContext
from kryonix.providers.base import LLMProvider, SearchProvider, SourceFetchProvider
from kryonix.providers.llm.mock import MockLLMProvider
from kryonix.providers.llm.agentrouter import AgentRouterProvider
from kryonix.providers.search.mock import MockSearchProvider
from kryonix.providers.source.mock import MockSourceFetchProvider
from kryonix.agents.planner import PlannerAgent
from kryonix.agents.researcher import ResearchAgent
from kryonix.agents.evidence import EvidenceAgent
from kryonix.agents.verifier import VerificationAgent
from kryonix.agents.reporter import ReportAgent
from kryonix.storage.run_store import RunStore
from kryonix.observability.logger import TerminalLogger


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

        # Provider initialization
        self.llm_provider = llm_provider
        self.search_provider = search_provider or MockSearchProvider()
        self.source_fetcher = source_fetcher or MockSourceFetchProvider()

    def _resolve_llm_provider(self, mode: str) -> LLMProvider:
        if self.llm_provider is not None:
            return self.llm_provider
        if mode == "live" or (mode == "hybrid" and self.settings.llm_provider == "agentrouter"):
            return AgentRouterProvider(settings=self.settings)
        return MockLLMProvider()

    async def execute(
        self,
        question: str,
        *,
        mode: str | None = None,
        depth: str | None = None,
        on_step: Callable[[str, str], None] | None = None,
        verbose: bool = True,
    ) -> RunContext:
        """Execute the 5-step bounded research loop end-to-end."""
        effective_mode = mode or self.settings.kryonix_mode
        effective_depth = depth or self.settings.kryonix_depth
        llm = self._resolve_llm_provider(effective_mode)

        run_id = f"run_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
        run_dir = self.settings.runs_dir / run_id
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

        # Agents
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
            search_provider=self.search_provider,
            source_fetcher=self.source_fetcher,
        )
        evidence_agent = EvidenceAgent(
            name="EvidenceAgent",
            role_description="Extract compact evidence and claims",
            llm=llm,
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

        try:
            # 1. Planning
            ctx.status = "planning"
            if on_step:
                on_step("planning", "started")
            plan = await planner.plan(question, max_subquestions=self.settings.max_subquestions)
            ctx.plan = plan
            logger.log_subquestions(plan.subquestions)
            if on_step:
                on_step("planning", "completed")

            # 2. Researching
            ctx.status = "researching"
            if on_step:
                on_step("researching", "started")
            existing_urls: set[str] = set()
            for subq in plan.subquestions:
                sub_sources = await researcher.research_subquestion(subq, existing_urls, limit=2)
                ctx.sources.extend(sub_sources)
                logger.log_sources_found(subq.id, sub_sources)
            if on_step:
                on_step("researching", "completed")

            # 3. Evidence extraction
            ctx.status = "extracting"
            if on_step:
                on_step("evidence_extraction", "started")
            for subq in plan.subquestions:
                sub_sources = [s for s in ctx.sources if s.subquestion_id == subq.id]
                ev_list, cl_list = await evidence_agent.extract(sub_sources or ctx.sources[:2], subq.id)
                ctx.evidence.extend(ev_list)
                ctx.claims.extend(cl_list)
                logger.log_evidence_extracted(subq.id, len(ev_list), len(cl_list))
            if on_step:
                on_step("evidence_extraction", "completed")

            # Deduplicate and normalize claims before verification (Section 66A.5 & 66A.8)
            unique_claims = []
            seen_statements = set()
            for c in ctx.claims:
                stmt_key = c.statement.strip().lower()
                if stmt_key and stmt_key not in seen_statements:
                    seen_statements.add(stmt_key)
                    c.claim_id = f"claim_{len(unique_claims) + 1:03d}"
                    unique_claims.append(c)
            ctx.claims = unique_claims[:4]

            # 4. Verification
            ctx.status = "verifying"
            if on_step:
                on_step("verification", "started")
            verifications = await verifier.verify(ctx.claims, ctx.evidence)
            ctx.verifications.extend(verifications)
            cl_map = {c.claim_id: c.statement for c in ctx.claims}
            for v in verifications:
                logger.log_verification_result(v.claim_id, cl_map.get(v.claim_id, ""), v.status, v.reason)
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
            )
            ctx.report = report
            ctx.status = "completed"
            logger.log_event("Reporter", f"Synthesized report with {len(report.findings)} findings & citations")
            if on_step:
                on_step("report_generation", "completed")

        except Exception as e:
            ctx.status = "failed"
            ctx.error_message = str(e)
            raise e
        finally:
            ctx.updated_at = datetime.now(timezone.utc)
            ctx.budget_summary = budget.get_summary()
            self.run_store.save_run(ctx)
            logger.log_budget_summary(ctx.budget_summary)
            logger.log_event("Storage", f"All artifacts saved to {run_dir}")

        return ctx
