import pytest
from conftest import FakeResponse, FakeSession

from vasl.errors import AuthenticationError, ServerError
from vasl.http import Transport


def test_get_retries_rate_limit_then_succeeds():
    session = FakeSession(
        [
            FakeResponse(
                429,
                {"error": {"code": "rate_limit_exceeded", "message": "slow"}},
                headers={"Retry-After": "0"},
            ),
            FakeResponse(200, {"ok": True}),
        ]
    )
    transport = Transport("https://api.example/api", session=session, retries=1)

    assert transport.get("/ping") == {"ok": True}
    assert len(session.calls) == 2


def test_post_is_not_retried_on_server_error():
    session = FakeSession([FakeResponse(500, {"error": {"message": "boom"}})])
    transport = Transport("https://api.example/api", session=session, retries=3)

    with pytest.raises(ServerError):
        transport.post("/messages", json_body={"content": "hi"})

    assert len(session.calls) == 1, "POST must never be replayed automatically"


def test_auth_preflight_fails_before_any_request():
    session = FakeSession([])

    def require_auth():
        raise AuthenticationError("missing token")

    transport = Transport(
        "https://api.example/api", session=session, require_auth=require_auth
    )

    with pytest.raises(AuthenticationError):
        transport.get("/profile")

    assert session.calls == []


def test_public_request_skips_the_auth_preflight():
    session = FakeSession([FakeResponse(200, {"ok": True})])

    def require_auth():  # pragma: no cover - must not run
        raise AssertionError("preflight must be skipped for auth=False")

    transport = Transport(
        "https://api.example/api", session=session, require_auth=require_auth
    )

    assert transport.post("/auth/login", json_body={}, auth=False) == {"ok": True}
    assert len(session.calls) == 1


# -- idempotent PUT/DELETE, absolute URLs, upload session cleanup ----------


def test_put_is_retried_on_rate_limit():
    session = FakeSession(
        [
            FakeResponse(
                429,
                {"error": {"code": "rate_limit_exceeded", "message": "slow"}},
                headers={"Retry-After": "0"},
            ),
            FakeResponse(200, {"ok": True}),
        ]
    )
    transport = Transport(
        "https://api.example/api", session=session, retries=1, backoff=0
    )

    assert transport.request_json("PUT", "/chat/messages", json_body={"x": 1}) == {
        "ok": True
    }
    assert len(session.calls) == 2
    assert session.calls[0]["method"] == "PUT"


def test_delete_is_retried_on_server_error():
    session = FakeSession(
        [FakeResponse(500, {"error": {"message": "boom"}}), FakeResponse(204, None)]
    )
    transport = Transport(
        "https://api.example/api", session=session, retries=1, backoff=0
    )

    assert transport.delete("/chat/messages/m1") is None
    assert len(session.calls) == 2


def test_absolute_url_is_not_prefixed_and_signs_its_own_path():
    session = FakeSession([FakeResponse(200, {"ok": True})])
    transport = Transport(
        "https://api.example/api/v1",
        auth=None,
        session=session,
    )

    assert transport._url("https://cdn.example/x?a=1") == "https://cdn.example/x?a=1"
    assert transport._wire_path("https://cdn.example/x?a=1") == "/x?a=1"
    assert transport._wire_path("/me?b=2") == "/api/v1/me?b=2"


def test_put_object_closes_a_temporary_session(monkeypatch):
    closed = []

    class RecordingSession:
        def put(self, url, **kwargs):
            return FakeResponse(200, {})

        def close(self):
            closed.append(True)

    monkeypatch.setattr("vasl.http.requests.Session", RecordingSession)
    from vasl.http import put_object

    assert put_object("https://storage.example/x", b"data", "audio/mpeg") == 200
    assert closed == [True]


def test_put_object_leaves_an_injected_session_open():
    closed = []

    class RecordingSession:
        def put(self, url, **kwargs):
            return FakeResponse(200, {})

        def close(self):
            closed.append(True)

    from vasl.http import put_object

    put_object(
        "https://storage.example/x",
        b"data",
        "audio/mpeg",
        session=RecordingSession(),
    )
    assert closed == []


def test_signed_absolute_url_signature_covers_its_own_path():
    import hashlib
    import hmac
    from urllib.parse import urlsplit

    from vasl.http import SignedAuth
    from vasl.signing import canonical_string

    session = FakeSession([FakeResponse(200, {"ok": True})])
    transport = Transport(
        "https://api.example/api/v1",
        auth=SignedAuth("vsk_live_abc_secret"),
        session=session,
    )
    transport.get("https://cdn.example/x?a=1")

    call = session.calls[0]
    assert call["url"] == "https://cdn.example/x?a=1"
    headers = call["headers"]
    base = canonical_string(
        "GET",
        urlsplit(call["url"]).path + "?a=1",
        b"",
        headers["X-Vasl-Timestamp"],
        headers["X-Vasl-Nonce"],
    )
    expected = "v1=" + hmac.new(b"secret", base.encode(), hashlib.sha256).hexdigest()
    assert headers["X-Vasl-Signature"] == expected
