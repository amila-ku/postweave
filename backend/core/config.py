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


ChannelProviderName = Literal["direct", "postforme"]
"""Who holds a channel's platform tokens (ADR-016); mirrors ``ChannelProvider``."""

_DEFAULT_CHANNEL_PROVIDER_ROUTING: dict[str, ChannelProviderName] = {
    "twitter": "direct",
    "instagram": "postforme",
    "facebook": "postforme",
    "tiktok": "postforme",
}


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

    # ---- Refresh-token cookie (ADR-017) -------------------------------------
    # The refresh token travels only in this HttpOnly cookie, never in a body.
    auth_cookie_name: str = "postweave_refresh"
    # Leave unset for a host-only cookie. Set (e.g. "postweave.com") only if the
    # API and app live on different subdomains of one site.
    auth_cookie_domain: str | None = None
    # None = Secure everywhere except ENVIRONMENT=local (plain-http localhost).
    auth_cookie_secure: bool | None = None

    @field_validator("auth_cookie_domain", mode="before")
    @classmethod
    def _blank_cookie_domain_is_unset(cls, v: object) -> object:
        """``AUTH_COOKIE_DOMAIN=`` (empty) means host-only, not ``Domain=``."""
        return None if isinstance(v, str) and not v.strip() else v

    @property
    def refresh_cookie_secure(self) -> bool:
        """Whether the refresh cookie gets the ``Secure`` attribute."""
        if self.auth_cookie_secure is not None:
            return self.auth_cookie_secure
        return self.environment != "local"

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
    anthropic_model: str = "claude-haiku-5-5"
    # Output cap per compose request; thinking counts toward it. Lower it for a
    # model with a smaller output limit (e.g. 4096 on Claude 3 Haiku).
    anthropic_max_tokens: int = Field(default=16000, ge=1)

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

    # ---- Post for Me unified social API (ADR-016) -----------------------------
    # One server-side API key for the whole Post for Me project. On a
    # Quickstart project Post for Me's own approved platform apps are used,
    # so no Meta / TikTok app review is needed on our side. An empty key makes
    # the Post for Me gateways fail with a clear error (never a silent stub).
    postforme_api_key: SecretStr = SecretStr("")
    # Value Post for Me sends in the ``Post-For-Me-Webhook-Secret`` header;
    # returned once when the webhook is created (dashboard or POST /v1/webhooks).
    postforme_webhook_secret: SecretStr = SecretStr("")
    postforme_base_url: str = "https://api.postforme.dev"
    # Leave EMPTY on Quickstart: system credentials reject redirect overrides
    # and the redirect URL is set once in the Post for Me dashboard
    # (point it at <frontend>/channels/postforme/return). With your own app
    # credentials you may set a per-platform URL; ``{platform}`` is formatted
    # with our platform literal.
    postforme_redirect_url_override: str = ""
    # Instagram login flavour: "instagram" (Instagram Login — professional
    # account, no Facebook Page needed) or "facebook" (Facebook Login).
    postforme_instagram_connection_type: Literal["instagram", "facebook"] = "instagram"
    postforme_publish_poll_timeout_seconds: int = 120
    postforme_publish_poll_interval_seconds: int = 3

    # ---- Channel provider routing (ADR-016) ------------------------------------
    # Which provider NEW connections for each platform use. Existing channels
    # keep the provider stored on their row until reconnected, so a platform
    # can move to a direct integration gradually. Env form:
    # CHANNEL_PROVIDER_ROUTING='{"twitter":"direct","instagram":"postforme",...}'
    channel_provider_routing: dict[str, ChannelProviderName] = Field(
        default_factory=lambda: dict(_DEFAULT_CHANNEL_PROVIDER_ROUTING)
    )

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
