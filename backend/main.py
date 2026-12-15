"""FastAPI application for the local MSP chat backend."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import asynccontextmanager
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.config import PROJECT_ROOT, Settings, load_settings
from backend.knowledge import (
    build_system_message,
    load_business_data,
    load_system_prompt,
)
from backend.llm import (
    LLMRateLimitError,
    LLMTimeoutError,
    LLMUnavailableError,
    LLMUpstreamError,
    create_provider,
)
from backend.sessions import SessionError, SessionStore


load_dotenv(PROJECT_ROOT / ".env", override=False)

ChatProvider = Callable[[list[dict[str, str]]], str]


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=1000)
    session_id: str | None = Field(default=None, max_length=36)

    @field_validator("message")
    @classmethod
    def validate_message(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Сообщение не должно быть пустым.")
        return value


def _error_response(status_code: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message}},
    )


def create_app(
    chat_provider: ChatProvider | None = None,
    settings: Settings | None = None,
    session_store: SessionStore | None = None,
) -> FastAPI:
    app_settings = settings or load_settings()
    configured_provider = (
        create_provider(app_settings)
        if chat_provider is None
        else chat_provider
    )
    store = session_store or SessionStore(
        max_sessions=app_settings.chat_max_sessions,
        history_messages=app_settings.chat_history_messages,
        ttl_seconds=app_settings.chat_session_ttl_minutes * 60,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        services, business = load_business_data()
        app.state.system_message = build_system_message(
            load_system_prompt(),
            services,
            business,
        )
        yield

    app = FastAPI(title=app_settings.app_name, lifespan=lifespan)
    app.state.settings = app_settings
    app.state.session_store = store
    app.state.chat_provider = configured_provider

    @app.exception_handler(SessionError)
    async def session_error_handler(_: Request, exc: SessionError) -> JSONResponse:
        return _error_response(exc.status_code, exc.code, str(exc))

    @app.exception_handler(RequestValidationError)
    async def request_validation_handler(
        _: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return _error_response(
            422,
            "INVALID_REQUEST",
            "Проверьте формат сообщения и идентификатора сессии.",
        )

    @app.get("/api/status")
    async def status() -> dict[str, bool]:
        return {"available": app.state.chat_provider is not None}

    @app.post("/api/chat")
    def chat(payload: ChatRequest) -> Any:
        provider: ChatProvider | None = app.state.chat_provider
        if provider is None:
            return _error_response(
                503,
                "LLM_UNAVAILABLE",
                "AI-чат временно недоступен. Попробуйте позже.",
            )

        session_id, history = store.begin(payload.session_id)
        messages = [
            dict(app.state.system_message),
            *history,
            {"role": "user", "content": payload.message},
        ]

        try:
            reply = provider(messages)
            if not isinstance(reply, str) or not reply.strip():
                return _error_response(
                    502,
                    "EMPTY_MODEL_RESPONSE",
                    "Не удалось получить ответ. Повторите запрос вручную.",
                )
            reply = reply.strip()
            if "+7 (000) 000-00-00" in reply:
                return _error_response(
                    502,
                    "UNSAFE_MODEL_RESPONSE",
                    "Ответ не прошёл проверку. Повторите запрос вручную.",
                )
            store.finish(session_id, payload.message, reply)
            return {"session_id": session_id, "reply": reply}
        except LLMTimeoutError:
            return _error_response(
                504,
                "UPSTREAM_TIMEOUT",
                "Сервис ответа не успел обработать запрос. Повторите его вручную.",
            )
        except LLMRateLimitError:
            return _error_response(
                429,
                "RATE_LIMITED",
                "Сервис временно ограничил число запросов. Повторите позже.",
            )
        except LLMUnavailableError:
            return _error_response(
                503,
                "LLM_UNAVAILABLE",
                "Сервис ответа временно недоступен. Повторите запрос позже.",
            )
        except LLMUpstreamError:
            return _error_response(
                502,
                "UPSTREAM_ERROR",
                "Не удалось получить ответ. Повторите запрос вручную.",
            )
        except TimeoutError:
            return _error_response(
                504,
                "UPSTREAM_TIMEOUT",
                "Сервис ответа не успел обработать запрос. Повторите его вручную.",
            )
        except Exception:
            return _error_response(
                502,
                "UPSTREAM_ERROR",
                "Не удалось получить ответ. Повторите запрос вручную.",
            )
        finally:
            store.finish(session_id, payload.message, None)

    @app.get("/", include_in_schema=False)
    async def frontend_index() -> FileResponse:
        return FileResponse(PROJECT_ROOT / "frontend" / "index.html")

    app.mount(
        "/",
        StaticFiles(directory=PROJECT_ROOT / "frontend"),
        name="frontend",
    )

    return app


app = create_app()
