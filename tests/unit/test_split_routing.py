from kryonix.config.settings import KryonixSettings
from kryonix.orchestration.pipeline import ResearchOrchestrator


def test_split_routing_explicit_extractor_url_uses_gemini_key():
    settings = KryonixSettings(
        _env_file=None,
        llm_provider="agentrouter",
        agentrouter_api_key="ar-secret",
        agentrouter_base_url="https://agentrouter.org/v1",
        gemini_api_key="gem-secret",
        extractor_base_url="https://generativelanguage.googleapis.com/v1beta/openai",
    )
    orch = ResearchOrchestrator(settings=settings)
    primary, _, _ = orch._resolve_providers("live")
    extractor = orch._resolve_extractor_llm("live", primary)

    assert primary.base_url == "https://agentrouter.org/v1"
    assert primary.api_key == "ar-secret"
    assert extractor.base_url == "https://generativelanguage.googleapis.com/v1beta/openai"
    assert extractor.api_key == "gem-secret"
    assert extractor.user_agent == "Kryonix/0.1.0"
    assert primary.user_agent == "RooCode/0.15.0"


def test_split_routing_autodetects_gemini_extractor_without_extractor_url():
    settings = KryonixSettings(
        _env_file=None,
        llm_provider="agentrouter",
        agentrouter_api_key="ar-secret",
        agentrouter_base_url="https://agentrouter.org/v1",
        gemini_api_key="gem-secret",
    )
    orch = ResearchOrchestrator(settings=settings)
    primary, _, _ = orch._resolve_providers("live")
    extractor = orch._resolve_extractor_llm("live", primary)

    assert extractor.base_url == "https://generativelanguage.googleapis.com/v1beta/openai"
    assert extractor.api_key == "gem-secret"


def test_split_routing_single_provider_and_mock_keep_primary():
    gemini_only = KryonixSettings(
        _env_file=None,
        llm_provider="gemini",
        gemini_api_key="gem-secret",
        agentrouter_base_url="https://generativelanguage.googleapis.com/v1beta/openai",
    )
    orch = ResearchOrchestrator(settings=gemini_only)
    primary, _, _ = orch._resolve_providers("live")
    assert orch._resolve_extractor_llm("live", primary) is primary

    mock_primary, _, _ = orch._resolve_providers("mock")
    assert orch._resolve_extractor_llm("mock", mock_primary) is mock_primary
