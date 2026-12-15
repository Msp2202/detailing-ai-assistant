"""HTTPX transport tests for the 1APP-compatible adapter."""

from __future__ import annotations

import os
import unittest
import logging
from unittest.mock import patch

import httpx

from backend.config import ConfigurationError, load_settings
from backend.llm import (
    LLMRateLimitError,
    LLMTimeoutError,
    LLMUnavailableError,
    LLMUpstreamError,
    OpenAICompatibleChatProvider,
    create_provider,
)


class OpenAICompatibleProviderTests(unittest.TestCase):
    def make_provider(self, handler, **overrides):
        settings = {
            "base_url": "https://1app.ru/v1/",
            "api_key": "test-only-key",
            "model": "gpt-6.2-sol",
            "timeout_seconds": 60,
            "max_output_tokens": 500,
            "transport_factory": lambda: httpx.MockTransport(handler),
        }
        settings.update(overrides)
        return OpenAICompatibleChatProvider(**settings)

    def test_builds_chat_completions_request_and_extracts_reply(self):
        observed = {}

        def handler(request):
            observed["url"] = str(request.url)
            observed["authorization"] = request.headers["Authorization"]
            observed["body"] = request.read().decode("utf-8")
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {"message": {"role": "assistant", "content": "Ответ модели"}}
                    ]
                },
            )

        provider = self.make_provider(handler)
        messages = [
            {"role": "assistant", "content": "Предыдущий ответ"},
            {"role": "user", "content": "Уточняющий вопрос"},
        ]

        reply = provider(messages)

        self.assertEqual(reply, "Ответ модели")
        self.assertEqual(
            observed["url"],
            "https://1app.ru/v1/chat/completions",
        )
        self.assertEqual(observed["authorization"], "Bearer test-only-key")
        self.assertIn('"model":"gpt-6.2-sol"', observed["body"])
        self.assertIn('"max_completion_tokens":500', observed["body"])
        self.assertIn("Предыдущий ответ", observed["body"])
        self.assertIn("Уточняющий вопрос", observed["body"])

    def test_maps_rate_limit_and_auth_failures(self):
        cases = (
            (429, LLMRateLimitError),
            (401, LLMUnavailableError),
            (403, LLMUnavailableError),
            (500, LLMUpstreamError),
            (302, LLMUpstreamError),
        )
        for status_code, expected_error in cases:
            with self.subTest(status_code=status_code):
                provider = self.make_provider(
                    lambda _: httpx.Response(status_code, text="sensitive response")
                )
                with self.assertRaises(expected_error) as caught:
                    provider([{"role": "user", "content": "Вопрос"}])
                self.assertNotIn("sensitive", str(caught.exception))
                self.assertNotIn("test-only-key", str(caught.exception))

    def test_logs_only_network_exception_class_and_http_status(self):
        provider = self.make_provider(
            lambda _: httpx.Response(
                403,
                text="sensitive provider body and test-only-key",
            )
        )
        with self.assertLogs("backend.llm", level="WARNING") as captured:
            with self.assertRaises(LLMUnavailableError):
                provider([{"role": "user", "content": "private client message"}])

        joined_logs = "\n".join(captured.output)
        self.assertIn("HTTP status 403", joined_logs)
        self.assertNotIn("sensitive", joined_logs)
        self.assertNotIn("test-only-key", joined_logs)
        self.assertNotIn("private client message", joined_logs)

    def test_logs_network_exception_class_without_exception_details(self):
        def handler(_):
            raise httpx.ConnectError("private URL and test-only-key")

        provider = self.make_provider(handler)
        with self.assertLogs("backend.llm", level="WARNING") as captured:
            with self.assertRaises(LLMUnavailableError):
                provider([{"role": "user", "content": "private client message"}])

        joined_logs = "\n".join(captured.output)
        self.assertIn("ConnectError", joined_logs)
        self.assertNotIn("private URL", joined_logs)
        self.assertNotIn("test-only-key", joined_logs)
        self.assertNotIn("private client message", joined_logs)

    def test_rejects_invalid_or_empty_model_response(self):
        responses = (
            httpx.Response(200, text="not json"),
            httpx.Response(200, json={"choices": []}),
            httpx.Response(200, json={"choices": [{"message": {"content": "  "}}]}),
            httpx.Response(200, json={"choices": [{"message": {"content": None}}]}),
        )
        for response in responses:
            with self.subTest(response=response):
                provider = self.make_provider(lambda _, item=response: item)
                with self.assertRaises(LLMUpstreamError):
                    provider([{"role": "user", "content": "Вопрос"}])

    def test_maps_timeout_without_exposing_request_details(self):
        def handler(_):
            raise httpx.ReadTimeout("timeout details with test-only-key")

        provider = self.make_provider(handler)
        with self.assertRaises(LLMTimeoutError) as caught:
            provider([{"role": "user", "content": "Вопрос"}])
        self.assertNotIn("test-only-key", str(caught.exception))

    def test_default_configuration_is_selected_but_disabled(self):
        names = (
            "LLM_ENABLED",
            "LLM_PROVIDER",
            "LLM_BASE_URL",
            "LLM_API_KEY",
            "LLM_MODEL",
            "LLM_TIMEOUT_SECONDS",
            "LLM_MAX_OUTPUT_TOKENS",
        )
        with patch.dict(os.environ, {}, clear=False):
            for name in names:
                os.environ.pop(name, None)
            settings = load_settings()

        self.assertFalse(settings.llm_enabled)
        self.assertEqual(settings.llm_provider, "1app")
        self.assertEqual(settings.llm_base_url, "https://1app.ru/v1")
        self.assertEqual(settings.llm_model, "gpt-6.2-sol")
        self.assertEqual(settings.llm_timeout_seconds, 60)
        self.assertEqual(settings.llm_max_output_tokens, 500)
        self.assertEqual(settings.llm_api_key, "")
        self.assertIsNone(create_provider(settings))

    def test_enabled_provider_requires_complete_configuration(self):
        names = (
            "LLM_ENABLED",
            "LLM_PROVIDER",
            "LLM_BASE_URL",
            "LLM_API_KEY",
            "LLM_MODEL",
        )
        with patch.dict(os.environ, {}, clear=False):
            for name in names:
                os.environ.pop(name, None)
            os.environ["LLM_ENABLED"] = "true"
            settings = load_settings()

        with self.assertRaises(ConfigurationError):
            create_provider(settings)

    def test_enabled_provider_rejects_insecure_or_embedded_credentials_url(self):
        names = (
            "LLM_ENABLED",
            "LLM_PROVIDER",
            "LLM_BASE_URL",
            "LLM_API_KEY",
            "LLM_MODEL",
        )
        with patch.dict(os.environ, {}, clear=False):
            for name in names:
                os.environ.pop(name, None)
            os.environ.update(
                {
                    "LLM_ENABLED": "true",
                    "LLM_PROVIDER": "1app",
                    "LLM_API_KEY": "test-only-key",
                    "LLM_MODEL": "gpt-6.2-sol",
                    "LLM_BASE_URL": "http://1app.ru/v1",
                }
            )
            settings = load_settings()

        with self.assertRaises(ConfigurationError):
            create_provider(settings)


if __name__ == "__main__":
    unittest.main()
