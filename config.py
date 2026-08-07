"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import find_dotenv, load_dotenv


DEFAULT_MONDAY_API_URL = "https://api.monday.com/v2"


def _load_environment() -> None:
    """Load .env from the current directory or an ancestor without failing."""
    discovered = find_dotenv(usecwd=True)
    if discovered:
        load_dotenv(discovered)

    project_root = Path(__file__).resolve().parent.parent
    root_env = project_root / ".env"
    if root_env.exists():
        load_dotenv(root_env, override=False)


@dataclass(frozen=True)
class Settings:
    """Typed configuration for the BI agent."""

    monday_api_token: str | None
    monday_api_url: str
    deals_board_id: str | None
    workorder_board_id: str | None
    monday_item_page_limit: int
    cache_ttl_seconds: int
    openai_api_key: str | None
    openai_model: str
    anthropic_api_key: str | None
    anthropic_model: str
    groq_api_key: str | None
    groq_model: str
    llm_provider: str
    secret_key: str
    flask_debug: bool
    allowed_origins: list[str]

    @property
    def has_monday_token(self) -> bool:
        return bool(self.monday_api_token)

    @property
    def has_board_ids(self) -> bool:
        return bool(self.deals_board_id and self.workorder_board_id)


def _clean_optional(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return value or None


def _int_env(name: str, default: int) -> int:
    value = os.getenv(name)
    if not value:
        return default
    try:
        parsed = int(value)
    except ValueError:
        return default
    return parsed if parsed > 0 else default


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings loaded from environment variables."""
    _load_environment()
    llm_provider = _clean_optional(os.getenv("LLM_PROVIDER")) or "auto"
    raw_origins = _clean_optional(os.getenv("ALLOWED_ORIGINS"))
    if raw_origins:
        origins = [o.strip() for o in raw_origins.split(",") if o.strip()]
    else:
        origins = ["http://localhost:5000", "http://127.0.0.1:5000", "http://localhost:8000", "http://127.0.0.1:8000"]

    return Settings(
        monday_api_token=_clean_optional(os.getenv("MONDAY_API_TOKEN")),
        monday_api_url=_clean_optional(os.getenv("MONDAY_API_URL")) or DEFAULT_MONDAY_API_URL,
        deals_board_id=_clean_optional(os.getenv("DEALS_BOARD_ID") or os.getenv("DEAL_BOARD_ID")),
        workorder_board_id=_clean_optional(
            os.getenv("WORKORDER_BOARD_ID") or os.getenv("WORK_ORDER_BOARD_ID")
        ),
        monday_item_page_limit=_int_env("MONDAY_ITEM_PAGE_LIMIT", 250),
        cache_ttl_seconds=_int_env("CACHE_TTL_SECONDS", 300),
        openai_api_key=_clean_optional(os.getenv("OPENAI_API_KEY")),
        openai_model=_clean_optional(os.getenv("OPENAI_MODEL")) or "gpt-4o-mini",
        anthropic_api_key=_clean_optional(os.getenv("ANTHROPIC_API_KEY")),
        anthropic_model=_clean_optional(os.getenv("ANTHROPIC_MODEL")) or "claude-3-5-sonnet-latest",
        groq_api_key=_clean_optional(os.getenv("GROQ_API_KEY")),
        groq_model=_clean_optional(os.getenv("GROQ_MODEL")) or "llama-3.3-70b-versatile",
        llm_provider=llm_provider.lower(),
        secret_key=_clean_optional(os.getenv("SECRET_KEY")) or secrets.token_hex(32),
        flask_debug=os.getenv("FLASK_DEBUG", "false").lower() in ("true", "1", "yes"),
        allowed_origins=origins,
    )


def reset_settings_cache() -> None:
    """Clear cached settings, useful for tests or long-running local sessions."""
    get_settings.cache_clear()

