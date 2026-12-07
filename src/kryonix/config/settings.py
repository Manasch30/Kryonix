from functools import lru_cache
from pathlib import Path
from typing import Literal
from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class KryonixSettings(BaseSettings):
    """Central configuration for Kryonix research engine."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Core Execution Modes (Section 32)
    kryonix_mode: Literal["mock", "live", "hybrid"] = Field(
        default="mock",
        alias="KRYONIX_MODE",
        description="Execution mode: mock (zero-token offline), live, or hybrid",
    )
    kryonix_depth: Literal["economic", "fast", "standard", "deep"] = Field(
        default="standard",
        alias="KRYONIX_DEPTH",
        description="Research depth mode (Section 50)",
    )

    # LLM Gateway Configuration (Section 6)
    llm_provider: Literal["mock", "agentrouter", "gemini", "openai", "codecraft"] = Field(
        default="mock",
        alias="LLM_PROVIDER",
    )
    agentrouter_api_key: str | None = Field(
        default=None,
        alias="AGENTROUTER_API_KEY",
    )
    gemini_api_key: str | None = Field(
        default=None,
        alias="GEMINI_API_KEY",
    )
    agentrouter_base_url: str = Field(
        default="https://generativelanguage.googleapis.com/v1beta/openai",
        alias="AGENTROUTER_BASE_URL",
    )
    extractor_base_url: str | None = Field(
        default=None,
        alias="EXTRACTOR_BASE_URL",
        description="Optional dedicated OpenAI-compat base URL for EvidenceAgent extraction",
    )
    extractor_api_key: str | None = Field(
        default=None,
        alias="EXTRACTOR_API_KEY",
        description="Optional dedicated API key for EvidenceAgent extraction",
    )
    openalex_api_key: str | None = Field(
        default=None,
        alias="OPENALEX_API_KEY",
        description="Optional OpenAlex API key ($1/day free budget vs shared IP pool)",
    )

    # 3-Model Allocation Strategy (Section 6.2 & 66A.3)
    planner_model: str = Field(
        default="deepseek-v4-reasoner",
        alias="PLANNER_MODEL",
        description="Strong reasoning model for planning, difficult verification, reporting",
    )
    researcher_model: str = Field(
        default="deepseek-v4-flash",
        alias="RESEARCHER_MODEL",
        description="Fast/cost-effective model for retrieval, classification, extraction",
    )
    verifier_model: str = Field(
        default="deepseek-v4-verifier",
        alias="VERIFIER_MODEL",
        description="Independent model for critical and conflicting verification",
    )

    # Budget Limits (Section 66A.1)
    max_llm_calls: int = Field(default=15, alias="MAX_LLM_CALLS")
    max_search_calls: int = Field(default=12, alias="MAX_SEARCH_CALLS")
    max_source_fetches: int = Field(default=20, alias="MAX_SOURCE_FETCHES")
    max_sources: int = Field(default=20, alias="MAX_SOURCES")
    max_subquestions: int = Field(default=5, alias="MAX_SUBQUESTIONS")
    max_verification_calls: int = Field(default=5, alias="MAX_VERIFICATION_CALLS")
    max_retries_per_request: int = Field(default=2, alias="MAX_RETRIES_PER_REQUEST")
    max_concurrency: int = Field(default=3, alias="MAX_CONCURRENCY")
    max_run_seconds: int = Field(default=120, alias="MAX_RUN_SECONDS")

    # Paths, Logging & Deployment Security
    runs_dir: Path = Field(default=Path("./runs"), alias="RUNS_DIR")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    live_access_key: str | None = Field(
        default=None,
        alias="LIVE_ACCESS_KEY",
        description="Optional passcode required for live mode on public deployments",
    )
    cors_origins: str = Field(
        default="*",
        alias="CORS_ORIGINS",
        description="Comma-separated allowed CORS origins for separated frontend/backend hosting",
    )

    @model_validator(mode="after")
    def validate_provider_keys(self) -> "KryonixSettings":
        if self.kryonix_mode == "live" and self.llm_provider in ("agentrouter", "gemini", "openai"):
            key = self.agentrouter_api_key or self.gemini_api_key
            if not key or key == "your_agentrouter_api_key_here":
                raise ValueError("AGENTROUTER_API_KEY or GEMINI_API_KEY is required in live mode")
        return self


@lru_cache
def get_settings() -> KryonixSettings:
    """Cached accessor for application settings."""
    return KryonixSettings()
