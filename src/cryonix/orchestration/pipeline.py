import asyncio
import uuid
from datetime import datetime, timezone
from typing import Any, Callable
from cryonix.config.settings import CryonixSettings, get_settings
from cryonix.budgets.manager import BudgetManager
from cryonix.domain.models.run import RunContext
from cryonix.providers.base import LLMProvider, SearchProvider, SourceFetchProvider
from cryonix.providers.llm.mock import MockLLMProvider
from cryonix.providers.search.mock import MockSearchProvider
from cryonix.providers.source.mock import MockSourceFetchProvider
from cryonix.agents.planner import PlannerAgent
from cryonix.agents.researcher import ResearchAgent
from cryonix.agents.evidence import EvidenceAgent
from cryonix.agents.verifier import VerificationAgent
from cryonix.agents.reporter import ReportAgent
from cryonix.storage.run_store import RunStore


class ResearchOrchestrator:
    """Core multi-agent pipeline orchestrator (Sections 7 & 39)."""

    def __init__(
        self,
        settings: CryonixSettings | None = None,
        llm_provider: LLMProvider | None = None,
        search_provider: SearchProvider | None = None,
        source_fetcher: SourceFetchProvider | None = None,
        run_store: RunStore | None = None,
    ):
        self.settings = settings or get_settings()
        self.run_store = run_store or RunStore(self.settings.runs_dir)

        # Provider initialization
        self.llm_provider = llm_provider or MockLLMProvider()
        self.search_provider = search_provider or MockSearchProvider()
        self.source_fetcher = source_fetcher or MockSourceFetchProvider()

    async def execute(
        self,
        question: str,
        *,
        mode: str | None = None,
        depth: str | None = None,
        on_step: Callable[[str, str], None] | None = None,
    ) -> RunContext:
        """Execute the 5-step bounded research loop end-to-end."""
        effective_mode = mode or self.settings.cryonix_mode
        effective_depth = depth or self.settings.cryonix_depth

        run_id = f"run_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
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
            llm=self.llm_provider,
            budget=budget,
            model_name=self.settings.planner_model,
        )
        researcher = ResearchAgent(
            name="ResearchAgent",
            role_description="Retrieve public source candidates",
            llm=self.llm_provider,
            budget=budget,
            model_name=self.settings.researcher_model,
            search_provider=self.search_provider,
            source_fetcher=self.source_fetcher,
        )
        evidence_agent = EvidenceAgent(
            name="EvidenceAgent",
            role_description="Extract compact evidence and claims",
            llm=self.llm_provider,
            budget=budget,
            model_name=self.settings.researcher_model,
        )
        verifier = VerificationAgent(
            name="VerificationAgent",
            role_description="Verify claims against evidence",
            llm=self.llm_provider,
            budget=budget,
            model_name=self.settings.verifier_model,
        )
        reporter = ReportAgent(
            name="ReportAgent",
            role_description="Synthesize structured cited report",
            llm=self.llm_provider,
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
            if on_step:
                on_step("researching", "completed")

            # 3. Evidence extraction
            ctx.status = "extracting"
            if on_step:
                on_step("evidence_extraction", "started")
            # Group sources by subquestion and extract
            for subq in plan.subquestions:
                sub_sources = [s for s in ctx.sources if s.subquestion_id == subq.id]
                ev_list, cl_list = await evidence_agent.extract(sub_sources or ctx.sources[:2], subq.id)
                ctx.evidence.extend(ev_list)
                ctx.claims.extend(cl_list)
            if on_step:
                on_step("evidence_extraction", "completed")

            # 4. Verification
            ctx.status = "verifying"
            if on_step:
                on_step("verification", "started")
            verifications = await verifier.verify(ctx.claims, ctx.evidence)
            ctx.verifications.extend(verifications)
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

        return ctx
