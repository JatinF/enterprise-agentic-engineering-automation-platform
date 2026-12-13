"""Configuration for siliconforge-ai, loaded from environment variables / .env (pydantic-settings v2)."""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Dict, List, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

CsvList = Annotated[List[str], NoDecode]

DEFAULT_SECRET_KEY = "dev-insecure-secret-change-me"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- service -----------------------------------------------------------------
    environment: Literal["development", "test", "staging", "production"] = "development"
    debug: bool = False
    secret_key: str = DEFAULT_SECRET_KEY
    log_level: str = "INFO"
    cors_origins: CsvList = ["http://localhost:3000", "http://127.0.0.1:3000"]
    trusted_hosts: CsvList = []

    # --- auth --------------------------------------------------------------------
    # API keys: "key:subject:role:tenant" entries, comma separated, e.g.
    #   API_KEYS="k1:alice:engineer:acme,k2:bob:approver:acme"
    api_keys: str = ""
    jwt_algorithm: str = "HS256"
    jwt_audience: str = "siliconforge-api"
    rate_limit_per_minute: int = 600

    # --- persistence -------------------------------------------------------------
    # SQLAlchemy URL for audit/approval persistence; empty = in-memory only.
    database_url: str = ""
    # Workflow checkpointer: memory | sqlite | postgres
    checkpointer: Literal["memory", "sqlite", "postgres"] = "memory"
    checkpoint_sqlite_path: str = "siliconforge_checkpoints.db"
    checkpoint_postgres_url: str = ""

    # --- orchestration -----------------------------------------------------------
    orchestrator: Literal["langgraph", "crewai"] = "langgraph"
    agent_timeout_seconds: float = 30.0
    agent_max_retries: int = 1
    require_human_approval: bool = True
    allowed_repository_roots: CsvList = Field(default_factory=list)

    # --- RAG / vector store ------------------------------------------------------
    vector_backend: Literal["memory", "pinecone", "weaviate", "milvus"] = "memory"
    vector_collection: str = "engineering-knowledge"
    embedding_dimension: int = 384
    max_ingest_chars: int = 200_000

    # --- model gateway -----------------------------------------------------------
    # offline = deterministic local adapter (default, no network); live = use configured providers.
    llm_mode: Literal["offline", "live"] = "offline"
    llm_timeout_seconds: float = 60.0
    llm_max_retries: int = 2
    llm_planning: bool = False
    anthropic_api_key: str = ""
    openai_api_key: str = ""
    gemini_api_key: str = ""
    openai_compatible_base_url: str = ""  # Ollama / vLLM, e.g. http://localhost:11434/v1
    model_overrides: Dict[str, str] = Field(default_factory=dict)  # routing tier -> "provider:model"

    # --- observability -----------------------------------------------------------
    otel_exporter_otlp_endpoint: str = ""
    otel_service_name: str = "siliconforge-api"

    @field_validator("cors_origins", "trusted_hosts", "allowed_repository_roots", mode="before")
    @classmethod
    def _split_csv(cls, v):
        if isinstance(v, str):
            return [p.strip() for p in v.split(",") if p.strip()]
        return v

    @model_validator(mode="after")
    def _production_guards(self) -> "Settings":
        if self.environment == "production":
            if self.secret_key == DEFAULT_SECRET_KEY or len(self.secret_key) < 32:
                raise ValueError("SECRET_KEY must be set to a strong (>=32 char) value in production")
            if self.debug:
                raise ValueError("DEBUG must be false in production")
            if self.checkpointer == "memory":
                raise ValueError("CHECKPOINTER=memory is not durable; use sqlite or postgres in production")
        if self.checkpointer == "postgres" and not self.checkpoint_postgres_url:
            raise ValueError("CHECKPOINT_POSTGRES_URL is required when CHECKPOINTER=postgres")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
