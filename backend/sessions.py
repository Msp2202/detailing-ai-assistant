"""Bounded in-memory conversation sessions."""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Callable


class SessionError(Exception):
    status_code = 400
    code = "SESSION_ERROR"

    def __init__(self, message: str):
        super().__init__(message)


class InvalidSessionId(SessionError):
    status_code = 422
    code = "INVALID_SESSION_ID"


class SessionExpired(SessionError):
    status_code = 404
    code = "SESSION_EXPIRED"


class SessionBusy(SessionError):
    status_code = 409
    code = "SESSION_BUSY"


class SessionCapacityReached(SessionError):
    status_code = 503
    code = "SESSION_CAPACITY"


@dataclass
class _Session:
    history: list[dict[str, str]] = field(default_factory=list)
    last_activity: float = field(default_factory=time.monotonic)
    busy: bool = False


class SessionStore:
    def __init__(
        self,
        max_sessions: int = 20,
        history_messages: int = 8,
        ttl_seconds: float = 3600,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._max_sessions = max_sessions
        self._history_messages = history_messages
        self._ttl_seconds = ttl_seconds
        self._clock = clock
        self._sessions: dict[str, _Session] = {}
        self._lock = threading.Lock()

    def begin(self, session_id: str | None) -> tuple[str, list[dict[str, str]]]:
        if session_id is not None:
            session_id = self._validate_id(session_id)

        now = self._clock()
        with self._lock:
            self._remove_expired(now)
            if session_id is None:
                if len(self._sessions) >= self._max_sessions:
                    raise SessionCapacityReached("Сейчас не удаётся открыть новый диалог.")
                session_id = str(uuid.uuid4())
                session = _Session(last_activity=now)
                self._sessions[session_id] = session
            else:
                session = self._sessions.get(session_id)
                if session is None:
                    raise SessionExpired("Сессия не найдена или завершилась. Начните новый диалог.")

            if session.busy:
                raise SessionBusy("Предыдущий запрос в этом диалоге ещё обрабатывается.")

            session.busy = True
            session.last_activity = now
            return session_id, list(session.history)

    def finish(
        self,
        session_id: str,
        user_message: str,
        assistant_message: str | None,
    ) -> None:
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                return

            if assistant_message:
                session.history.extend(
                    [
                        {"role": "user", "content": user_message},
                        {"role": "assistant", "content": assistant_message},
                    ]
                )
                session.history = session.history[-self._history_messages :]

            session.busy = False
            session.last_activity = self._clock()

    @staticmethod
    def _validate_id(session_id: str) -> str:
        try:
            parsed = uuid.UUID(session_id)
        except (ValueError, AttributeError) as exc:
            raise InvalidSessionId("Идентификатор сессии имеет неверный формат.") from exc

        if parsed.version != 4 or str(parsed) != session_id:
            raise InvalidSessionId("Идентификатор сессии должен быть UUID v4.")
        return session_id

    def _remove_expired(self, now: float) -> None:
        expired_ids = [
            session_id
            for session_id, session in self._sessions.items()
            if not session.busy and now - session.last_activity >= self._ttl_seconds
        ]
        for session_id in expired_ids:
            del self._sessions[session_id]
