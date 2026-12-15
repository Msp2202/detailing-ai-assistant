"""Environment configuration and JSON loading helpers for the local project."""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parent.parent


class ConfigurationError(ValueError):
    """Raised when project configuration or business data is invalid."""


def _positive_integer(name: str, default: int, minimum: int = 1) -> int:
    raw_value = os.getenv(name, str(default))
    try:
        value = int(raw_value)
    except ValueError as exc:
        raise ConfigurationError(f"{name} must be an integer.") from exc

    if value < minimum:
        raise ConfigurationError(f"{name} must be at least {minimum}.")

    return value


def _positive_float(name: str, default: float) -> float:
    raw_value = os.getenv(name, str(default))
    try:
        value = float(raw_value)
    except ValueError as exc:
        raise ConfigurationError(f"{name} must be a number.") from exc

    if not math.isfinite(value) or value <= 0:
        raise ConfigurationError(f"{name} must be greater than zero.")

    return value


def _boolean(name: str, default: bool) -> bool:
    raw_value = os.getenv(name, str(default)).strip().lower()
    if raw_value in {"true", "1", "yes", "on"}:
        return True
    if raw_value in {"false", "0", "no", "off"}:
        return False
    raise ConfigurationError(f"{name} must be a boolean value.")


@dataclass(frozen=True)
class Settings:
    app_name: str
    app_env: str
    llm_enabled: bool
    llm_provider: str
    llm_base_url: str
    llm_api_key: str
    llm_model: str
    llm_timeout_seconds: float
    llm_max_output_tokens: int
    chat_max_input_chars: int
    chat_history_messages: int
    chat_session_ttl_minutes: int
    chat_max_sessions: int


def load_settings() -> Settings:
    """Read local settings without requiring an LLM key during preparation."""
    return Settings(
        app_name=os.getenv("APP_NAME", "Detailing Center MSP AI Assistant"),
        app_env=os.getenv("APP_ENV", "development"),
        llm_enabled=_boolean("LLM_ENABLED", False),
        llm_provider=os.getenv("LLM_PROVIDER", "1app").strip(),
        llm_base_url=os.getenv("LLM_BASE_URL", "https://1app.ru/v1").strip(),
        llm_api_key=os.getenv("LLM_API_KEY", ""),
        llm_model=os.getenv("LLM_MODEL", "gpt-6.2-sol").strip(),
        llm_timeout_seconds=_positive_float("LLM_TIMEOUT_SECONDS", 60),
        llm_max_output_tokens=_positive_integer("LLM_MAX_OUTPUT_TOKENS", 500),
        chat_max_input_chars=_positive_integer("CHAT_MAX_INPUT_CHARS", 1000),
        chat_history_messages=_history_message_limit(),
        chat_session_ttl_minutes=_positive_integer("CHAT_SESSION_TTL_MINUTES", 60),
        chat_max_sessions=_positive_integer("CHAT_MAX_SESSIONS", 20),
    )


def _history_message_limit() -> int:
    value = _positive_integer("CHAT_HISTORY_MESSAGES", 8, minimum=2)
    if value % 2:
        raise ConfigurationError("CHAT_HISTORY_MESSAGES must be an even number.")
    return value


def load_json(path: str | Path) -> Any:
    """Load UTF-8 JSON and raise an actionable error without leaking contents."""
    json_path = Path(path)
    if not json_path.is_absolute():
        json_path = PROJECT_ROOT / json_path

    try:
        with json_path.open("r", encoding="utf-8") as data_file:
            return json.load(data_file)
    except OSError as exc:
        raise ConfigurationError(f"Cannot read JSON file: {json_path.name}.") from exc
    except json.JSONDecodeError as exc:
        raise ConfigurationError(
            f"Invalid JSON in {json_path.name} at line {exc.lineno}, column {exc.colno}."
        ) from exc
