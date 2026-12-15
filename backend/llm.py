"""OpenAI-compatible Chat Completions adapter for 1APP."""

from __future__ import annotations

from collections.abc import Callable
import logging
from typing import Any
from urllib.parse import urlsplit

import httpx

from backend.config import ConfigurationError, Settings


logger = logging.getLogger(__name__)


class LLMProviderError(Exception):
    """Base class for safe-to-handle provider errors."""


class LLMTimeoutError(LLMProviderError):
    pass


class LLMRateLimitError(LLMProviderError):
    pass


class LLMUnavailableError(LLMProviderError):
    pass


class LLMUpstreamError(LLMProviderError):
    pass


TransportFactory = Callable[[], httpx.BaseTransport]


class OpenAICompatibleChatProvider:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        timeout_seconds: float = 60,
        max_output_tokens: int = 500,
        transport_factory: TransportFactory | None = None,
    ):
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._timeout_seconds = timeout_seconds
        self._max_output_tokens = max_output_tokens
        self._transport_factory = transport_factory

    def __call__(self, messages: list[dict[str, str]]) -> str:
        request_body = {
            "model": self._model,
            "messages": messages,
            "max_completion_tokens": self._max_output_tokens,
        }
        client_options: dict[str, Any] = {
            "timeout": self._timeout_seconds,
            "follow_redirects": False,
            "trust_env": False,
        }
        if self._transport_factory is not None:
            client_options["transport"] = self._transport_factory()

        try:
            with httpx.Client(**client_options) as client:
                response = client.post(
                    f"{self._base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self._api_key}",
                        "Content-Type": "application/json",
                    },
                    json=request_body,
                )
        except httpx.TimeoutException as exc:
            logger.warning("LLM network exception: %s", type(exc).__name__)
            raise LLMTimeoutError from None
        except httpx.RequestError as exc:
            logger.warning("LLM network exception: %s", type(exc).__name__)
            raise LLMUnavailableError from None

        if response.is_error or response.is_redirect:
            logger.warning("LLM provider returned HTTP status %d", response.status_code)
        if response.status_code == 429:
            raise LLMRateLimitError
        if response.status_code in {401, 403}:
            raise LLMUnavailableError
        if response.is_error or response.is_redirect:
            raise LLMUpstreamError

        try:
            data = response.json()
            content = data["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError):
            logger.warning("LLM provider returned an invalid response with HTTP status %d", response.status_code)
            raise LLMUpstreamError from None

        if not isinstance(content, str) or not content.strip():
            logger.warning("LLM provider returned an empty response with HTTP status %d", response.status_code)
            raise LLMUpstreamError
        return content.strip()


def create_provider(settings: Settings) -> OpenAICompatibleChatProvider | None:
    if not settings.llm_enabled:
        return None

    if settings.llm_provider.lower() != "1app":
        raise ConfigurationError("LLM_PROVIDER must be 1app for the configured adapter.")
    if not settings.llm_base_url or not settings.llm_model or not settings.llm_api_key:
        raise ConfigurationError(
            "An API key, base URL, and model are required when LLM_ENABLED is true."
        )

    parsed_base_url = urlsplit(settings.llm_base_url)
    if (
        parsed_base_url.scheme != "https"
        or not parsed_base_url.netloc
        or parsed_base_url.username is not None
        or parsed_base_url.password is not None
        or parsed_base_url.query
        or parsed_base_url.fragment
    ):
        raise ConfigurationError("LLM_BASE_URL must be a clean HTTPS base URL.")

    return OpenAICompatibleChatProvider(
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key,
        model=settings.llm_model,
        timeout_seconds=settings.llm_timeout_seconds,
        max_output_tokens=settings.llm_max_output_tokens,
    )
