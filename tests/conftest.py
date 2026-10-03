import pytest
from cryonix.config.settings import CryonixSettings
from cryonix.budgets.manager import BudgetManager
from cryonix.providers.llm.mock import MockLLMProvider
from cryonix.providers.search.mock import MockSearchProvider
from cryonix.providers.source.mock import MockSourceFetchProvider


@pytest.fixture
def mock_settings(tmp_path):
    return CryonixSettings(
        CRYONIX_MODE="mock",
        CRYONIX_DEPTH="standard",
        RUNS_DIR=tmp_path / "runs",
        MAX_LLM_CALLS=10,
        MAX_SEARCH_CALLS=8,
        MAX_SOURCE_FETCHES=10,
        MAX_VERIFICATION_CALLS=5,
    )


@pytest.fixture
def mock_llm():
    return MockLLMProvider()


@pytest.fixture
def mock_search():
    return MockSearchProvider()


@pytest.fixture
def mock_source_fetcher():
    return MockSourceFetchProvider()


@pytest.fixture
def budget_manager():
    return BudgetManager(
        max_llm_calls=5,
        max_search_calls=4,
        max_source_fetches=6,
        max_verification_calls=3,
        max_run_seconds=10,
    )
