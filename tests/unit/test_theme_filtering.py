import json
import pytest
from kryonix.agents.planner import PlannerAgent
from kryonix.agents.researcher import ResearchAgent, _count_theme_matches
from kryonix.budgets.manager import BudgetManager
from kryonix.domain.models.claim import Claim
from kryonix.domain.models.plan import SubQuestion
from kryonix.orchestration.pipeline import _select_balanced_claims
from kryonix.providers.base import FetchedSource, LLMResponse, SearchResult, UsageInfo
from kryonix.providers.llm.mock import MockLLMProvider


@pytest.mark.asyncio
async def test_planner_extracts_core_theme_and_target_entities():
    class _ThemePlannerLLM:
        async def generate(self, messages, *, model, max_tokens=1500, temperature=0.0, tools=None, response_format=None):
            return LLMResponse(
                content=json.dumps({
                    "research_question": "Microservices vs modular monolith in small teams",
                    "core_theme": "Software architecture trade-offs between microservices and modular monoliths",
                    "target_entities": ["microservices", "modular monolith", "deployment velocity"],
                    "subquestions": [
                        {"id": "sq-1", "question": "Deployment latency?", "priority": "high", "search_strategy": ["microservices modular monolith deployment"]}
                    ],
                }),
                model=model,
                usage=UsageInfo(prompt_tokens=10, completion_tokens=20, total_tokens=30),
            )

    planner = PlannerAgent("Planner", "Plan", _ThemePlannerLLM(), BudgetManager(), "deepseek-v4.1-flash")
    plan = await planner.plan("Microservices vs modular monolith in small teams")
    assert "microservices" in plan.target_entities
    assert "Software architecture" in plan.core_theme


def test_count_theme_matches_rejects_unrelated_papers():
    anchors = ["microservices", "modular monolith", "deployment velocity"]
    assert _count_theme_matches("The NUbots Team Description Paper 2014 RoboCup robot", anchors) == 0
    assert _count_theme_matches("From Microservice to Monolith: Empirical Migration Study", anchors) >= 2


@pytest.mark.asyncio
async def test_researcher_filters_off_topic_candidates_and_retries_next_query():
    class _DriftSearch:
        last_errors = []

        async def search(self, query: str, *, limit: int = 5):
            if "bad" in query:
                return [
                    SearchResult(url="https://arxiv.org/html/1403.6946v1", title="The NUbots Team Description Paper", snippet="RoboCup soccer robots coordination.", score=0.95)
                ]
            return [
                SearchResult(url="https://arxiv.org/html/2308.15281", title="From Microservice to Monolith", snippet="Empirical study on microservices vs monolith architecture.", score=0.90)
            ]

    class _OkFetch:
        async def fetch(self, url: str, *, timeout_seconds=None):
            return FetchedSource(url=url, canonical_url=url, title="Paper", text="Microservices vs monolith study body text " * 5, status_code=200)

    agent = ResearchAgent("Researcher", "Search", MockLLMProvider(), BudgetManager(), "mock", _DriftSearch(), _OkFetch())
    sq = SubQuestion(id="sq-1", question="Architecture?", priority="high", search_strategy=["bad query", "good query"])
    sources = await agent.research_subquestion(sq, existing_urls=set(), limit=1, target_entities=["microservices", "monolith"])

    assert len(sources) == 1
    assert "2308.15281" in sources[0].url
    assert any("Rejected off-topic search hit" in w for w in agent.last_warnings)


def test_select_balanced_claims_preserves_subquestion_diversity_and_importance():
    claims = [
        Claim(claim_id="c1", statement="s1", importance="LOW", subquestion_id="sq-1"),
        Claim(claim_id="c2", statement="s2", importance="HIGH", subquestion_id="sq-1"),
        Claim(claim_id="c3", statement="s3", importance="MEDIUM", subquestion_id="sq-1"),
        Claim(claim_id="c4", statement="s4", importance="CRITICAL", subquestion_id="sq-4"),
        Claim(claim_id="c5", statement="s5", importance="HIGH", subquestion_id="sq-5"),
    ]
    selected = _select_balanced_claims(claims, max_claims=3)
    sq_ids = {c.subquestion_id for c in selected}
    assert sq_ids == {"sq-1", "sq-4", "sq-5"}
    assert selected[0].claim_id == "c2"  # HIGH beats LOW within sq-1
