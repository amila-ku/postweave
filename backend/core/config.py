"""Application settings via Pydantic BaseSettings.

All environment variables are read here. Other modules MUST import `settings`
rather than reading os.environ directly — this keeps secrets in one place
and gives us a typed, validated configuration surface.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["local", "staging", "production"]


class Settings(BaseSettings):
    """Top-level configuration loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ---- Environment ---------------------------------------------------------
    environment: Environment = "local"

    # ---- Database ------------------------------------------------------------
    database_url: str = Field(
        default="postgresql+asyncpg://postweave:postweave@localhost:5432/postweave"
    )
    db_pool_size: int = 12
    db_max_overflow: int = 18
    db_pool_timeout: int = 30

    # ---- Redis ---------------------------------------------------------------
    redis_url: str = "redis://localhost:6379/0"

    # ---- Security ------------------------------------------------------------
    secret_key: SecretStr = SecretStr("dev-only-secret-do-not-use-in-prod")
    encryption_key: SecretStr = SecretStr("")  # Fernet key

    # ---- Auth (ADR-003) ------------------------------------------------------
    jwt_private_key: SecretStr = SecretStr("")
    jwt_public_key: SecretStr = SecretStr("")
    jwt_access_token_expire_minutes: int = 15
    jwt_refresh_token_expire_days: int = 7
    jwt_algorithm: str = "RS256"
    jwt_issuer: str = "postweave"

    # ---- Telemetry -----------------------------------------------------------
    otel_exporter_otlp_endpoint: str = "http://localhost:4317"
    otel_service_name: str = "postweave-api"

    # ---- R2 media (ADR-004) --------------------------------------------------
    r2_account_id: str = ""
    r2_access_key_id: SecretStr = SecretStr("")
    r2_secret_access_key: SecretStr = SecretStr("")
    r2_bucket_name: str = "postweave-media"
    r2_public_cdn_url: str = ""

    # ---- Anthropic (compose agent — ADR-015) ---------------------------------
    anthropic_api_key: SecretStr = SecretStr("")
    anthropic_model: str = "claude-opus-4-7"

    # ---- Social platform OAuth -----------------------------------------------
    instagram_app_id: str = ""
    instagram_app_secret: SecretStr = SecretStr("")
    instagram_redirect_uri: str = "http://localhost:3000/auth/callback/instagram"

    facebook_app_id: str = ""
    facebook_app_secret: SecretStr = SecretStr("")
    facebook_redirect_uri: str = "http://localhost:3000/auth/callback/facebook"

    tiktok_client_key: str = ""
    tiktok_client_secret: SecretStr = SecretStr("")
    tiktok_redirect_uri: str = "http://localhost:3000/auth/callback/tiktok"

    twitter_client_id: str = ""
    twitter_client_secret: SecretStr = SecretStr("")
    twitter_redirect_uri: str = "http://localhost:3000/auth/callback/twitter"

    # ---- CORS ---------------------------------------------------------------
    cors_allowed_origins: str = "http://localhost:3000"

    @property
    def cors_origins_list(self) -> list[str]:
        """Parsed CORS origin allowlist. Wildcards forbidden in production."""
        origins = [o.strip() for o in self.cors_allowed_origins.split(",") if o.strip()]
        if self.environment == "production" and "*" in origins:
            raise ValueError("Wildcard CORS origin not allowed in production.")
        return origins

    @field_validator("encryption_key")
    @classmethod
    def _validate_encryption_key(cls, v: SecretStr) -> SecretStr:
        """Allow empty in local dev; warn-by-config in security layer."""
        return v

    # ---- Derived helpers -----------------------------------------------------
    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def is_local(self) -> bool:
        return self.environment == "local"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the singleton settings instance.

    Lazy-loaded so importing this module never crashes when env is missing
    during e.g. alembic offline mode generation.
    """
    return Settings()


# Convenience module-level handle. Prefer `get_settings()` in DI contexts.
settings: Settings = get_settings()
