import json
import pytest
from kryonix.agents.verifier import VerificationAgent, _select_evidence_for_claim
from kryonix.budgets.manager import BudgetManager
from kryonix.domain.models.claim import Claim
from kryonix.domain.models.evidence import Evidence
from kryonix.providers.base import LLMResponse, UsageInfo


class _StaticLLM:
    def __init__(self, outputs: list[str]):
        self.outputs = outputs
        self.calls: list[str] = []

    async def generate(self, messages, *, model, max_tokens=1500, temperature=0.0, tools=None, response_format=None):
        user_msg = messages[-1].content
        self.calls.append(user_msg)
        idx = min(len(self.calls) - 1, len(self.outputs) - 1)
        return LLMResponse(
            content=self.outputs[idx],
            model=model,
            usage=UsageInfo(prompt_tokens=10, completion_tokens=10, total_tokens=20),
        )


def _make_claim(idx: int, sq: str = "sq-1") -> Claim:
    return Claim(
        claim_id=f"claim_{idx:03d}",
        statement=f"Creatine supplementation improves working memory in task {idx}.",
        importance="HIGH",
        subquestion_id=sq,
        source_ids=[f"src_{idx}"],
        evidence_ids=[f"ev_{idx:03d}"],
    )


def _make_ev(idx: int, sq: str = "sq-1", src: str | None = None, quote: str | None = None) -> Evidence:
    return Evidence(
        evidence_id=f"ev_{idx:03d}",
        source_id=src or f"src_{idx}",
        quote=quote or f"Creatine improved working memory outcomes in task {idx}.",
        location="Results",
        subquestion_id=sq,
        supports_claims=[f"claim_{idx:03d}"],
        relevance="high",
    )


@pytest.mark.asyncio
async def test_verifier_fails_closed_on_unparsed_and_invalid_status():
    llm = _StaticLLM([
        "{not valid json",
        json.dumps({
            "verifications": [
                {"claim_id": "claim_001", "status": "true", "evidence_ids": ["ev_001"], "reason": "bad bool", "limitations": []}
            ]
        }),
    ])
    budget = BudgetManager(max_verification_calls=5, max_llm_calls=15)
    agent = VerificationAgent("VerificationAgent", "Verify", llm, budget, "deepseek-v4.1-flash")

    c1 = _make_claim(1)
    e1 = _make_ev(1)

    res_unparsed = await agent.verify([c1], [e1])
    assert res_unparsed[0].status == "insufficient"
    assert c1.verification_status == "insufficient"

    res_invalid = await agent.verify([c1], [e1])
    assert res_invalid[0].status == "insufficient"


@pytest.mark.asyncio
async def test_verifier_batches_deep_claims_within_budget():
    claims = [_make_claim(i) for i in range(1, 10)]
    evidence = [_make_ev(i) for i in range(1, 10)]

    outputs = []
    for batch_idx in range(3):
        start = batch_idx * 3 + 1
        outputs.append(json.dumps({
            "verifications": [
                {
                    "claim_id": f"claim_{j:03d}",
                    "status": "supported",
                    "evidence_ids": [f"ev_{j:03d}"],
                    "contradicting_evidence_ids": [],
                    "reason": "Direct match.",
                    "limitations": ["Small sample"],
                }
                for j in range(start, start + 3)
            ]
        }))

    llm = _StaticLLM(outputs)
    budget = BudgetManager(max_verification_calls=5, max_llm_calls=15)
    agent = VerificationAgent("VerificationAgent", "Verify", llm, budget, "deepseek-v4.1-flash")

    results = await agent.verify(claims, evidence)
    assert len(results) == 9
    assert len(llm.calls) == 3
    assert all(r.status == "supported" for r in results)


@pytest.mark.asyncio
async def test_verifier_balances_ten_claims_into_four_small_batches():
    claims = [_make_claim(i) for i in range(1, 11)]
    evidence = [_make_ev(i) for i in range(1, 11)]
    batch_sizes = [3, 3, 2, 2]
    outputs = []
    idx = 1
    for sz in batch_sizes:
        outputs.append(json.dumps({
            "verifications": [
                {
                    "claim_id": f"claim_{j:03d}",
                    "status": "supported",
                    "evidence_ids": [f"ev_{j:03d}"],
                    "contradicting_evidence_ids": [],
                    "reason": "Direct match.",
                    "limitations": ["Small sample"],
                }
                for j in range(idx, idx + sz)
            ]
        }))
        idx += sz

    llm = _StaticLLM(outputs)
    budget = BudgetManager(max_verification_calls=5, max_llm_calls=15)
    agent = VerificationAgent("VerificationAgent", "Verify", llm, budget, "deepseek-v4.1-flash")

    results = await agent.verify(claims, evidence)
    assert len(results) == 10
    assert len(llm.calls) == 4
    assert all(r.status == "supported" for r in results)


def test_select_evidence_links_cross_source_corroboration():
    claim = _make_claim(1, sq="sq-1")
    ev_direct = _make_ev(1, sq="sq-1", src="src_a", quote="Creatine supplementation improved working memory scores.")
    ev_cross = _make_ev(
        2,
        sq="sq-3",
        src="src_b",
        quote="A second randomized trial confirmed creatine supplementation raises working memory accuracy.",
    )
    selected = _select_evidence_for_claim(claim, [ev_direct, ev_cross], limit=5)
    selected_ids = {item["id"] for item in selected}
    assert "ev_001" in selected_ids
    assert "ev_002" in selected_ids
