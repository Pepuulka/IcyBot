from __future__ import annotations

import json
from typing import Any, Dict, List, Optional


class FakeResponse:
    def __init__(
        self,
        status_code: int = 200,
        payload: Any = None,
        *,
        headers: Optional[Dict[str, str]] = None,
        text: Optional[str] = None,
        content: Optional[bytes] = None,
        json_error: bool = False,
    ) -> None:
        self.status_code = status_code
        self._payload = payload
        self.headers = headers or {}
        self._json_error = json_error
        if text is not None:
            self._text = text
        elif payload is not None:
            self._text = json.dumps(payload)
        else:
            self._text = ""
        if content is not None:
            self.content = content
        else:
            self.content = self._text.encode() if self._text else b""
        self.closed = False

    @property
    def text(self) -> str:
        return self._text

    def json(self) -> Any:
        if self._json_error or self._payload is None:
            raise ValueError("no JSON")
        return self._payload

    def iter_content(self, chunk_size: int = 65536):
        for start in range(0, len(self.content), chunk_size):
            yield self.content[start : start + chunk_size]

    def close(self) -> None:
        self.closed = True


class FakeSession:
    """Minimal stand-in for ``requests.Session``."""

    def __init__(self, responses: Any = None) -> None:
        self.responses: List[Any] = list(responses or [])
        self.calls: List[Dict[str, Any]] = []
        self.put_calls: List[Dict[str, Any]] = []
        self.get_calls: List[Dict[str, Any]] = []
        self._put_responses: List[Any] = []
        self._get_responses: List[Any] = []

    # -- requests.Session surface -----------------------------------------

    def request(self, method: str, url: str, **kwargs: Any) -> FakeResponse:
        self.calls.append({"method": method, "url": url, **kwargs})
        if not self.responses:
            raise AssertionError(f"unexpected request {method} {url}")
        item = self.responses.pop(0)
        if callable(item):
            item = item(method, url, kwargs)
        return item

    def put(self, url: str, **kwargs: Any) -> FakeResponse:
        self.put_calls.append({"url": url, **kwargs})
        if self._put_responses:
            return self._put_responses.pop(0)
        return FakeResponse(200, {})

    def get(self, url: str, **kwargs: Any) -> FakeResponse:
        self.get_calls.append({"url": url, **kwargs})
        if self._get_responses:
            return self._get_responses.pop(0)
        raise AssertionError(f"unexpected GET {url}")

    def close(self) -> None:
        pass

    # -- helpers -----------------------------------------------------------

    @property
    def last_call(self) -> Dict[str, Any]:
        return self.calls[-1]


class FakeRealtime:
    """Duck-typed replacement for :class:`vasl.realtime.Realtime`."""

    def __init__(self, user_id: str = "42") -> None:
        self._user_id = user_id
        self.handlers: Dict[str, List[Any]] = {}
        self.ready_hooks: List[Any] = []
        self.subscribed: List[str] = []
        self.sent: List[Dict[str, Any]] = []
        self.connected = False
        self.join_chat_payloads: List[Any] = []

    @property
    def user_id(self) -> str:
        return self._user_id

    @property
    def rooms(self) -> List[str]:
        return list(self.subscribed)

    def on(self, event: str):
        def register(fn: Any) -> Any:
            self.handlers.setdefault(event, []).append(fn)
            return fn

        return register

    def on_ready(self):
        def register(fn: Any) -> Any:
            self.ready_hooks.append(fn)
            return fn

        return register

    def connect(self) -> "FakeRealtime":
        self.connected = True
        return self

    def subscribe(self, room_id: str) -> Dict[str, bool]:
        self.subscribed.append(room_id)
        return {"ok": True}

    def send_message(
        self, room_id: str, content: str, **kwargs: Any
    ) -> Dict[str, bool]:
        self.sent.append({"room_id": room_id, "content": content, **kwargs})
        return {"ok": True}

    def run_forever(self) -> None:  # pragma: no cover - not used in tests
        raise AssertionError("run_forever should not block tests")

    def close(self) -> None:
        self.connected = False

    def emit(self, event: str, payload: Any) -> None:
        for handler in self.handlers.get(event, []):
            handler(payload)


class FakeClient:
    """Duck-typed stand-in for :class:`vasl.session.SessionClient`."""

    def __init__(
        self, token: Optional[str] = "test-token", user_id: str = "42"
    ) -> None:
        self.token = token
        self.user_id = user_id
        self.joined: List[str] = []
        self.logged_in = False
        self.auth_session_calls = 0

    def auth_session(self) -> Dict[str, Any]:
        self.auth_session_calls += 1
        return {"ok": True, "user": {"userId": self.user_id}}

    def login(self, display_name: str, password: str, **kwargs: Any) -> Dict[str, Any]:
        self.logged_in = True
        self.token = "fresh-token"
        return {"token": "fresh-token", "user": {"userId": self.user_id}}

    def join_room(self, room_id: str) -> Dict[str, Any]:
        self.joined.append(room_id)
        return {"ok": True}
