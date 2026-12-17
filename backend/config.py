"""Environment configuration and JSON loading helpers for the local project."""

from __future__ import annotations

import json
import math
import os
from collections import ChainMap
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dotenv import dotenv_values


PROJECT_ROOT = Path(__file__).resolve().parent.parent


class ConfigurationError(ValueError):
    """Raised when project configuration or business data is invalid."""


def _positive_integer(values: Mapping[str, str], name: str, default: int, minimum: int = 1) -> int:
    raw_value = values.get(name, str(default))
    try:
        value = int(raw_value)
    except ValueError as exc:
        raise ConfigurationError(f"{name} must be an integer.") from exc

    if value < minimum:
        raise ConfigurationError(f"{name} must be at least {minimum}.")

    return value


def _positive_float(values: Mapping[str, str], name: str, default: float) -> float:
    raw_value = values.get(name, str(default))
    try:
        value = float(raw_value)
    except ValueError as exc:
        raise ConfigurationError(f"{name} must be a number.") from exc

    if not math.isfinite(value) or value <= 0:
        raise ConfigurationError(f"{name} must be greater than zero.")

    return value


def _boolean(values: Mapping[str, str], name: str, default: bool) -> bool:
    raw_value = values.get(name, str(default)).strip().lower()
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
    llm_api_key: str = field(repr=False)
    llm_model: str
    llm_timeout_seconds: float
    llm_max_output_tokens: int
    chat_max_input_chars: int
    chat_history_messages: int
    chat_session_ttl_minutes: int
    chat_max_sessions: int


def _read_env(path: Path) -> dict[str, str]:
    try:
        with path.open(encoding="utf-8") as stream:
            return {
                name: value
                for name, value in dotenv_values(stream=stream, interpolate=False).items()
                if value is not None
            }
    except (OSError, UnicodeError, ValueError):
        raise ConfigurationError("Cannot read the configured environment file.") from None


def load_settings(project_root: Path = PROJECT_ROOT) -> Settings:
    development = (
        "VERCEL" not in os.environ
        and os.getenv("APP_ENV", "development").strip().lower() == "development"
    )
    local_path = project_root / ".env.local"
    local = _read_env(local_path) if development and local_path.exists() else {}
    if "LLM_API_KEY" in local:
        raise ConfigurationError("LLM_API_KEY must be kept outside .env.local.")

    values = ChainMap(os.environ, local)
    enabled = _boolean(values, "LLM_ENABLED", False)
    api_key = os.getenv("LLM_API_KEY", "")
    source = values.get("AI_SECRETS_FILE", "")
    if development and enabled and "LLM_API_KEY" not in os.environ and source:
        try:
            path = Path(source)
            external = path.is_absolute() and not path.resolve().is_relative_to(project_root.resolve())
        except (OSError, RuntimeError, ValueError):
            external = False
        if not external:
            raise ConfigurationError("AI_SECRETS_FILE must be an absolute path outside the project.")
        api_key = _read_env(path).get("LLM_API_KEY", "")
        if not api_key.strip():
            raise ConfigurationError("The configured secret source must define LLM_API_KEY.")

    return Settings(
        app_name=values.get("APP_NAME", "Detailing Center MSP AI Assistant"),
        app_env=values.get("APP_ENV", "development"),
        llm_enabled=enabled,
        llm_provider=values.get("LLM_PROVIDER", "1app").strip(),
        llm_base_url=values.get("LLM_BASE_URL", "https://1app.ru/v1").strip(),
        llm_api_key=api_key,
        llm_model=values.get("LLM_MODEL", "gpt-6-sol").strip(),
        llm_timeout_seconds=_positive_float(values, "LLM_TIMEOUT_SECONDS", 60),
        llm_max_output_tokens=_positive_integer(values, "LLM_MAX_OUTPUT_TOKENS", 500),
        chat_max_input_chars=_positive_integer(values, "CHAT_MAX_INPUT_CHARS", 1000),
        chat_history_messages=_history_message_limit(values),
        chat_session_ttl_minutes=_positive_integer(values, "CHAT_SESSION_TTL_MINUTES", 60),
        chat_max_sessions=_positive_integer(values, "CHAT_MAX_SESSIONS", 20),
    )


def _history_message_limit(values: Mapping[str, str]) -> int:
    value = _positive_integer(values, "CHAT_HISTORY_MESSAGES", 8, minimum=2)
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
