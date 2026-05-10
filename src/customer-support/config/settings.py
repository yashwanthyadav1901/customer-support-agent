"""
Application settings loaded from environment variables / .env file.
All values have sensible defaults so the app runs without a full .env present.
"""

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── Anthropic ──────────────────────────────────────────────────────────────
    anthropic_api_key: SecretStr = Field(default="sk-ant-placeholder")
    claude_model: str = Field(default="claude-sonnet-4-20250514")
    thinking_budget_tokens: int = Field(default=8000, ge=1024, le=32000)
    max_tokens: int = Field(default=16000, ge=1024)

    # ── Agent ──────────────────────────────────────────────────────────────────
    confidence_threshold: float = Field(default=0.75, ge=0.0, le=1.0)
    max_retries: int = Field(default=3, ge=1, le=10)

    # ── Bug tracker ───────────────────────────────────────────────────────────
    bug_tracker_url: str = Field(default="https://api.example.com/bugs")
    bug_tracker_token: SecretStr = Field(default="placeholder")

    # ── Email ─────────────────────────────────────────────────────────────────
    smtp_host: str = Field(default="smtp.example.com")
    smtp_port: int = Field(default=587)
    smtp_user: str = Field(default="support@example.com")
    smtp_password: SecretStr = Field(default="placeholder")
    email_from: str = Field(default="support@example.com")

    # ── Logging ───────────────────────────────────────────────────────────────
    log_level: str = Field(default="INFO")
    log_format: str = Field(default="json")


# Singleton – import this everywhere instead of instantiating Settings() again.
settings = Settings()