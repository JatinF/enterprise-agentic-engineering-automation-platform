"""Configuration settings for the enterprise-agentic-engineering-automation-platform."""

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigurator


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # API Configuration
    secret_key: str = "your-secret-key-change-this-in-production"
    debug: bool = False
    environment: str = "development"

    # Database
    database_url: str = "postgresql://postgres:postgres@localhost:5432/enterprise"
    postgres_db: str = "enterprise"
    postgres_user: str = "postgres"
    postgres_password: str = "postgres"

    # Redis
    redis_url: str = "redis://localhost:6379/0"

    # Vector Databases
    pinecone_api_key: str = "your-pinecone-api-key"
    pinecone_environment: str = "us-east-1"
    weaviate_url: str = "http://localhost:8080"
    weaviate_api_key: str = ""
    milvus_host: str = "localhost"
    milvus_port: int = 19530
    milvus_token: str = ""

    # LLM Providers
    openai_api_key: str = "sk-your-openai-key"
    anthropic_api_key: str = "your-anthropic-key"
    gemini_api_key: str = "your-gemini-key"

    # Application
    cors_origins: list = ["http://localhost:3000", "http://127.0.0.1:3000"]
    trusted_hosts: list = []

    # Rate limiting
    rate_limit_default: str = "100/minute"
    rate_limit_authenticated: str = "1000/minute"

    # Model routing
    default_model: str = "claude-3-5-sonnet-20240620"
    fallback_model: str = "claude-3-haiku-20240307"

    # Tenant isolation
    default_tenant: str = "default"

    # Audit
    enable_audit_logging: bool = True

    # Feature flags
    enable_crewai: bool = True
    enable_langgraph: bool = True
    enable_rag: bool = True
    enable_human_approval: bool = True

    @field_validator("cors_origins", mode="after")
    @classmethod
    def validate_cors_origins(cls, v):
        if isinstance(v, str):
            return [origin.strip() for origin in v.split(",")]
        return v

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


# Singleton instance
settings = Settings()