"""Minimal backend contract tests with a local LLM substitute."""

from __future__ import annotations

import asyncio
import unittest
import uuid
from dataclasses import replace

import httpx

from backend.knowledge import load_business_data
from backend.config import load_settings
from backend.llm import LLMRateLimitError, LLMUnavailableError, LLMUpstreamError
from backend.main import create_app
from backend.sessions import (
    SessionBusy,
    SessionCapacityReached,
    SessionExpired,
    SessionStore,
)


class FakeChatProvider:
    def __init__(self):
        self.calls: list[list[dict[str, str]]] = []
        self.next_reply = "Тестовый ответ."
        self.next_error: Exception | None = None

    def __call__(self, messages: list[dict[str, str]]) -> str:
        self.calls.append(messages)
        if self.next_error is not None:
            error = self.next_error
            self.next_error = None
            raise error
        return self.next_reply


class BackendContractTests(unittest.TestCase):
    def setUp(self):
        self.provider = FakeChatProvider()
        self.app = create_app(chat_provider=self.provider)

    def request(self, method: str, path: str, app=None, **kwargs):
        selected_app = app or self.app

        async def send_request():
            transport = httpx.ASGITransport(app=selected_app)
            async with selected_app.router.lifespan_context(selected_app):
                async with httpx.AsyncClient(
                    transport=transport,
                    base_url="http://test",
                ) as client:
                    return await client.request(method, path, **kwargs)

        return asyncio.run(send_request())

    def test_status_and_knowledge_data(self):
        response = self.request("GET", "/api/status")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"available": True})

        services, business = load_business_data()
        self.assertEqual(len(services["services"]), 12)
        self.assertEqual(business["schedule"]["opens_at"], "09:00")
        self.assertFalse(business["contacts"]["phone"]["expose_to_assistant"])

    def test_disabled_provider_makes_chat_unavailable(self):
        disabled_settings = replace(load_settings(), llm_enabled=False)
        disabled_app = create_app(settings=disabled_settings)
        response = self.request(
            "POST",
            "/api/chat",
            app=disabled_app,
            json={"message": "Здравствуйте"},
        )
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["error"]["code"], "LLM_UNAVAILABLE")

    def test_new_session_and_context_are_isolated(self):
        first = self.request("POST", "/api/chat", json={"message": "Первый вопрос"})
        second = self.request("POST", "/api/chat", json={"message": "Другой разговор"})
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        first_id = first.json()["session_id"]
        second_id = second.json()["session_id"]
        self.assertNotEqual(first_id, second_id)

        self.request(
            "POST",
            "/api/chat",
            json={"message": "Уточнение", "session_id": first_id},
        )
        self.assertEqual(
            [message["role"] for message in self.provider.calls[-1]].count("system"),
            1,
        )
        self.assertEqual(self.provider.calls[-1][0]["role"], "system")
        self.assertEqual(
            [
                message["content"]
                for message in self.provider.calls[-1]
                if message["role"] != "system"
            ],
            ["Первый вопрос", "Тестовый ответ.", "Уточнение"],
        )

        self.request(
            "POST",
            "/api/chat",
            json={"message": "Уточнение другой темы", "session_id": second_id},
        )
        self.assertEqual(
            [
                message["content"]
                for message in self.provider.calls[-1]
                if message["role"] != "system"
            ],
            ["Другой разговор", "Тестовый ответ.", "Уточнение другой темы"],
        )

    def test_empty_invalid_and_oversized_requests_do_not_call_provider(self):
        for payload in (
            {"message": "   "},
            {"message": "x" * 1001},
            {"message": "Вопрос", "session_id": "not-a-uuid"},
        ):
            with self.subTest(payload=payload):
                response = self.request("POST", "/api/chat", json=payload)
                self.assertEqual(response.status_code, 422)
        self.assertEqual(self.provider.calls, [])

    def test_unknown_session_is_rejected(self):
        response = self.request(
            "POST",
            "/api/chat",
            json={"message": "Вопрос", "session_id": str(uuid.uuid4())},
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["error"]["code"], "SESSION_EXPIRED")
        self.assertEqual(self.provider.calls, [])

    def test_failed_response_is_not_committed_and_can_be_retried(self):
        self.provider.next_error = TimeoutError()
        failed = self.request("POST", "/api/chat", json={"message": "Вопрос"})
        self.assertEqual(failed.status_code, 504)

        retry = self.request("POST", "/api/chat", json={"message": "Вопрос"})
        self.assertEqual(retry.status_code, 200)
        self.assertEqual(len(self.provider.calls), 2)
        self.assertEqual(self.provider.calls[1][0]["role"], "system")
        self.assertEqual(
            [message["content"] for message in self.provider.calls[1][1:]],
            ["Вопрос"],
        )

    def test_provider_errors_map_to_safe_api_responses(self):
        cases = (
            (LLMRateLimitError(), 429, "RATE_LIMITED"),
            (LLMUnavailableError(), 503, "LLM_UNAVAILABLE"),
            (LLMUpstreamError(), 502, "UPSTREAM_ERROR"),
        )
        for error, status_code, error_code in cases:
            with self.subTest(error=error.__class__.__name__):
                self.provider.next_error = error
                response = self.request(
                    "POST",
                    "/api/chat",
                    json={"message": "Вопрос"},
                )
                self.assertEqual(response.status_code, status_code)
                self.assertEqual(response.json()["error"]["code"], error_code)

    def test_empty_and_unsafe_replies_are_not_committed(self):
        for reply in ("  ", "Позвоните +7 (000) 000-00-00"):
            self.provider.next_reply = reply
            response = self.request("POST", "/api/chat", json={"message": "Вопрос"})
            self.assertEqual(response.status_code, 502)

        self.provider.next_reply = "Безопасный тестовый ответ."
        retry = self.request("POST", "/api/chat", json={"message": "Вопрос"})
        self.assertEqual(retry.status_code, 200)
        self.assertEqual(self.provider.calls[-1][0]["role"], "system")
        self.assertEqual(
            [message["content"] for message in self.provider.calls[-1][1:]],
            ["Вопрос"],
        )

    def test_session_store_capacity_history_and_expiration(self):
        now = [0.0]
        store = SessionStore(
            max_sessions=1,
            history_messages=2,
            ttl_seconds=10,
            clock=lambda: now[0],
        )
        session_id, _ = store.begin(None)
        store.finish(session_id, "Вопрос 1", "Ответ 1")
        store.begin(session_id)
        store.finish(session_id, "Вопрос 2", "Ответ 2")
        _, history = store.begin(session_id)
        self.assertEqual(
            [message["content"] for message in history],
            ["Вопрос 2", "Ответ 2"],
        )
        store.finish(session_id, "Вопрос 3", "Ответ 3")

        with self.assertRaises(SessionCapacityReached):
            store.begin(None)

        now[0] = 11
        with self.assertRaises(SessionExpired):
            store.begin(session_id)

    def test_session_rejects_concurrent_request(self):
        store = SessionStore()
        session_id, _ = store.begin(None)
        with self.assertRaises(SessionBusy):
            store.begin(session_id)
        store.finish(session_id, "Вопрос", "Ответ")


if __name__ == "__main__":
    unittest.main()
