"""Infrastructure configuration via pydantic-settings."""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class DatabaseSettings(BaseSettings):
    """Database connection settings."""

    model_config = SettingsConfigDict(env_prefix="WF_DB_")

    host: str = "localhost"
    port: int = 5432
    user: str = "workflow"
    password: str = "workflow"
    name: str = "workflow"

    @property
    def dsn(self) -> str:
        """PostgreSQL connection string for asyncpg."""
        return f"postgresql+asyncpg://{self.user}:{self.password}@{self.host}:{self.port}/{self.name}"

    @property
    def sync_dsn(self) -> str:
        """PostgreSQL connection string for psycopg2 (Alembic)."""
        return f"postgresql://{self.user}:{self.password}@{self.host}:{self.port}/{self.name}"


class AuthSettings(BaseSettings):
    """Authentication settings."""

    model_config = SettingsConfigDict(env_prefix="WF_AUTH_")

    static_token: str = Field(default="dev-token-change-me")
    default_owner_id: str = "owner_default"
    default_tenant_id: str = "tenant_default"


class LangfuseSettings(BaseSettings):
    """Langfuse tracing settings (optional)."""

    model_config = SettingsConfigDict(env_prefix="WF_LANGFUSE_")

    enabled: bool = False
    public_key: str | None = None
    secret_key: str | None = None
    host: str = "https://cloud.langfuse.com"


class ModelSettings(BaseSettings):
    """LLM model settings."""

    model_config = SettingsConfigDict(env_prefix="WF_MODEL_")

    provider: str = "anthropic"
    name: str = "claude-sonnet-4-20250514"
    api_key: str | None = None
    max_tokens: int = 4096
    temperature: float = 0.7


class AppSettings(BaseSettings):
    """Application-level settings."""

    model_config = SettingsConfigDict(env_prefix="WF_")

    debug: bool = False
    log_level: str = "INFO"
    log_format: str = "json"  # 'json' or 'console'


class Settings(BaseSettings):
    """Root settings aggregating all subsections."""

    model_config = SettingsConfigDict(env_prefix="WF_")

    app: AppSettings = Field(default_factory=AppSettings)
    db: DatabaseSettings = Field(default_factory=DatabaseSettings)
    auth: AuthSettings = Field(default_factory=AuthSettings)
    langfuse: LangfuseSettings = Field(default_factory=LangfuseSettings)
    model: ModelSettings = Field(default_factory=ModelSettings)


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()
