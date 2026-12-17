"""System Prompt and business-data projection tests."""

from __future__ import annotations

import asyncio
import json
import unittest

import httpx

from backend.knowledge import (
    build_system_message,
    load_business_data,
    load_system_prompt,
)
from backend.main import create_app


CONTEXT_MARKER = "Утверждённые бизнес-данные в JSON. Используй их как единственный источник фактов:\n"


class FakeChatProvider:
    def __init__(self):
        self.calls: list[list[dict[str, str]]] = []

    def __call__(self, messages: list[dict[str, str]]) -> str:
        self.calls.append(messages)
        return "Тестовый ответ."


class SystemPromptTests(unittest.TestCase):
    def test_prompt_and_business_context_include_approved_facts_only(self):
        services, business = load_business_data()
        prompt = load_system_prompt()
        system_message = build_system_message(prompt, services, business)

        self.assertEqual(system_message["role"], "system")
        self.assertIn("виртуальный AI-администратор", prompt)
        self.assertIn("не выдумывай", prompt.lower())
        self.assertIn("не предусмотрена", prompt)
        self.assertIn("действующих каналов связи нет", prompt)
        self.assertIn('кнопке «Записаться на услугу»', prompt)
        self.assertIn("не создаёшь записи", prompt)
        self.assertIn("не подтверждаешь бронирование", prompt)
        self.assertIn("не сообщай о доступности конкретного времени", prompt.lower())
        self.assertNotIn("+7 (000) 000-00-00", system_message["content"])

        serialized_context = system_message["content"].split(CONTEXT_MARKER, 1)[1]
        context = json.loads(serialized_context)
        self.assertEqual(len(context["services"]["services"]), 12)
        self.assertEqual(context["business"]["schedule"]["opens_at"], "09:00")
        self.assertEqual(context["business"]["schedule"]["closes_at"], "20:00")
        self.assertNotIn("phone", context["business"]["contacts"])
        self.assertEqual(context["business"]["contacts"]["address"]["label"], "DEMO")
        self.assertEqual(context["business"]["contacts"]["email"]["label"], "DEMO")

    def test_chat_receives_one_system_message_before_session_history(self):
        provider = FakeChatProvider()
        app = create_app(chat_provider=provider)

        async def send_chat_requests():
            transport = httpx.ASGITransport(app=app)
            async with app.router.lifespan_context(app):
                async with httpx.AsyncClient(
                    transport=transport,
                    base_url="http://test",
                ) as client:
                    first = await client.post(
                        "/api/chat",
                        json={"message": "Первый вопрос"},
                    )
                    second = await client.post(
                        "/api/chat",
                        json={
                            "message": "Уточнение",
                            "session_id": first.json()["session_id"],
                        },
                    )
            return first, second

        first, second = asyncio.run(send_chat_requests())
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        messages = provider.calls[-1]
        self.assertEqual([message["role"] for message in messages].count("system"), 1)
        self.assertEqual(messages[0]["role"], "system")
        self.assertEqual(
            [message["role"] for message in messages[1:]],
            ["user", "assistant", "user"],
        )


if __name__ == "__main__":
    unittest.main()
