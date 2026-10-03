import pytest
from kryonix.budgets.manager import BudgetManager, BudgetExhaustedError


@pytest.mark.asyncio
async def test_budget_reservation_and_exhaustion():
    bm = BudgetManager(max_llm_calls=2)

    assert await bm.can_execute("llm") is True
    await bm.reserve("llm")
    assert await bm.can_execute("llm") is True
    await bm.reserve("llm")

    # Limit reached
    assert await bm.can_execute("llm") is False
    with pytest.raises(BudgetExhaustedError) as exc_info:
        await bm.reserve("llm")
    assert "Budget exhausted for 'llm'" in str(exc_info.value)


@pytest.mark.asyncio
async def test_budget_token_tracking_and_summary():
    bm = BudgetManager(max_llm_calls=5, max_search_calls=3)

    await bm.reserve("llm")
    await bm.record_tokens(tokens_in=150, tokens_out=75)
    await bm.record_cache_hit()

    summary = bm.get_summary()
    assert summary["usage"]["llm_calls"] == 1
    assert summary["usage"]["tokens_input"] == 150
    assert summary["usage"]["tokens_output"] == 75
    assert summary["usage"]["cache_hits"] == 1
    assert summary["remaining"]["llm_calls"] == 4
