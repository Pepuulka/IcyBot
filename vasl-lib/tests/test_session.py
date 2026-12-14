import json

import pytest
from conftest import FakeResponse, FakeSession

from vasl.session import SessionClient


def test_login_solves_captcha_and_retries(monkeypatch):
    monkeypatch.delenv("VASL_TOKEN", raising=False)
    calls = []

    def fake_solver(*args, **kwargs):
        calls.append((args, kwargs))
        return "cap-token"

    monkeypatch.setattr("vasl.session._solve_captcha", fake_solver)

    session = FakeSession(
        [
            FakeResponse(
                400,
                {"error": "CAPTCHA_REQUIRED", "message": "captcha required"},
            ),
            FakeResponse(200, {"token": "jwt.token.value", "user": {"userId": "9"}}),
            FakeResponse(200, {"displayName": "user"}),
        ]
    )
    client = SessionClient(session=session)
    client.login("user", "pass")

    assert client.token == "jwt.token.value"
    assert client.user_id is None or isinstance(client.user_id, str)
    first = json.loads(session.calls[0]["data"])
    second = json.loads(session.calls[1]["data"])
    assert "capToken" not in first
    assert second["capToken"] == "cap-token"
    assert calls, "the captcha solver should have been used"
    # The retry happens before a token exists; later calls must carry it.
    assert "Authorization" not in session.calls[1]["headers"]
    client.me()
    assert session.last_call["headers"]["Authorization"] == "Bearer jwt.token.value"


def test_authenticated_calls_fail_locally_without_a_token(monkeypatch):
    monkeypatch.delenv("VASL_TOKEN", raising=False)
    session = FakeSession([])
    client = SessionClient(session=session)

    with pytest.raises(Exception) as excinfo:
        client.me()

    assert "no session token" in str(excinfo.value)
    assert session.calls == [], "no request should reach the network"


def test_login_is_not_blocked_by_the_token_preflight(monkeypatch):
    monkeypatch.delenv("VASL_TOKEN", raising=False)
    session = FakeSession([FakeResponse(200, {"token": "t"})])
    SessionClient(session=session).login("user", "pass")
    assert session.calls[0]["url"].endswith("/auth/login")


def test_login_without_captcha_does_not_solve(monkeypatch):
    monkeypatch.delenv("VASL_TOKEN", raising=False)

    def boom(*args, **kwargs):  # pragma: no cover - should never run
        raise AssertionError("captcha solver must not run")

    monkeypatch.setattr("vasl.session._solve_captcha", boom)
    session = FakeSession([FakeResponse(200, {"token": "t"})])
    client = SessionClient(session=session)
    client.login("user", "pass")
    assert client.token == "t"


def test_resolve_file_url_variants():
    client = SessionClient("t", session=FakeSession([]))

    assert (
        client.resolve_file_url("https://cdn.example/a.mp3")
        == "https://cdn.example/a.mp3"
    )
    assert (
        client.resolve_file_url("/uploads/vasls/1/a.png")
        == "https://cdn.v-storage.cloud/vasls/1/a.png"
    )
    assert (
        client.resolve_file_url("/api/chat/download?u=k")
        == "https://api2.vasl.social/api/chat/download?u=k"
    )
    assert client.resolve_file_url("vasls/1/a.mp3", "a.mp3") == (
        "https://api2.vasl.social/api/chat/download?u=vasls%2F1%2Fa.mp3&name=a.mp3"
    )
    assert client.resolve_file_url("") is None


def test_playable_url_uses_filename_then_file_lookup():
    session = FakeSession([FakeResponse(200, {"data": {"filename": "/uploads/x.mp3"}})])
    client = SessionClient("t", session=session)
    assert (
        client.playable_url({"filename": "/uploads/a.mp3"})
        == "https://cdn.v-storage.cloud/a.mp3"
    )
    assert (
        client.playable_url({"_id": "f1", "mimeType": "audio/mpeg"})
        == "https://cdn.v-storage.cloud/x.mp3"
    )


def test_join_room_and_messages():
    session = FakeSession(
        [
            FakeResponse(200, {"ok": True}),
            FakeResponse(200, {"data": {"messages": [{"content": "hi"}]}}),
        ]
    )
    client = SessionClient("t", session=session)
    client.join_room("room/1")
    messages = client.room_messages("room/1")

    assert "room%2F1" in session.calls[0]["url"]
    assert messages == [{"content": "hi"}]


def test_upload_full_cycle():
    session = FakeSession(
        [
            FakeResponse(
                200,
                {
                    "uploadUrl": "https://storage.example/put",
                    "key": "k1",
                    "publicUrl": "https://cdn.v-storage.cloud/k1",
                },
            ),
            FakeResponse(200, {"id": "file-1"}),
        ]
    )
    client = SessionClient("t", session=session)
    result = client.upload(b"abc", filename="a.txt")

    assert result.file_id == "file-1"
    assert session.put_calls[0]["url"] == "https://storage.example/put"
    assert json.loads(session.calls[1]["data"]) == {"key": "k1"}


def test_download_only_sends_token_to_the_api_origin():
    session = FakeSession([])
    session._get_responses = [
        FakeResponse(200, content=b"abc"),
        FakeResponse(200, content=b"xyz"),
    ]
    client = SessionClient("secret-token", session=session)

    client.download("https://cdn.v-storage.cloud/file.mp3")
    assert "Authorization" not in session.get_calls[0]["headers"]

    client.download("https://api2.vasl.social/api/chat/download?u=k")
    assert session.get_calls[1]["headers"]["Authorization"] == "Bearer secret-token"


def test_auth_session_error_is_raised(monkeypatch):
    monkeypatch.delenv("VASL_TOKEN", raising=False)
    session = FakeSession(
        [FakeResponse(401, {"error": "INVALID_SESSION", "message": "dead"})]
    )
    client = SessionClient("t", session=session, retries=0)
    with pytest.raises(Exception) as excinfo:
        client.auth_session()
    assert getattr(excinfo.value, "code", "") == "INVALID_SESSION"


def test_music_search_returns_songs():
    session = FakeSession(
        [FakeResponse(200, {"data": {"songs": [{"_id": "s1", "name": "x"}]}})]
    )
    client = SessionClient("t", session=session)
    songs = client.music_search("x")
    assert songs == [{"_id": "s1", "name": "x"}]
    assert "search=x" in session.last_call["url"]
    assert "limit=8" in session.last_call["url"]


# -- chat endpoints, music defaults, download robustness, auth probing -----


def test_resolve_room_passthrough_never_hits_the_network():
    session = FakeSession([])
    client = SessionClient("t", session=session)
    assert client.resolve_room("room_abc") == "room_abc"
    assert client.resolve_room("  room_xyz  ") == "room_xyz"
    assert session.calls == []


def test_resolve_room_fetches_and_unwraps_every_shape():
    session = FakeSession(
        [
            FakeResponse(200, {"roomId": "room_1"}),
            FakeResponse(200, {"data": {"roomId": "room_2"}}),
            FakeResponse(200, {"room": {"_id": "room_3"}}),
            FakeResponse(200, {"data": {"room": {"id": "room_4"}}}),
            FakeResponse(200, {"nope": True}),
        ]
    )
    client = SessionClient("t", session=session)

    assert client.resolve_room("music-lovers") == "room_1"
    assert client.resolve_room("a/b") == "room_2"
    assert client.resolve_room("third") == "room_3"
    assert client.resolve_room("fourth") == "room_4"
    assert client.resolve_room("missing") is None
    assert "/chat/rooms/resolve/a%2Fb" in session.calls[1]["url"]


def test_edit_and_delete_message_use_the_web_client_calls():
    session = FakeSession(
        [FakeResponse(200, {"ok": True}), FakeResponse(200, {"ok": True})]
    )
    client = SessionClient("t", session=session)

    client.edit_message("m 1", "new text")
    client.delete_message("m/2")

    edit = session.calls[0]
    assert edit["method"] == "PUT"
    assert edit["url"].endswith("/chat/messages")
    assert json.loads(edit["data"]) == {"messageId": "m 1", "newText": "new text"}

    delete = session.calls[1]
    assert delete["method"] == "DELETE"
    assert delete["url"].endswith("/chat/messages/m%2F2")


def test_music_search_picks_the_documented_sort_defaults():
    session = FakeSession(
        [
            FakeResponse(200, {"data": {"songs": []}}),
            FakeResponse(200, {"data": {"songs": []}}),
            FakeResponse(200, {"data": {"songs": []}}),
        ]
    )
    client = SessionClient("t", session=session)

    client.music_search(None)
    client.music_search("shajarian")
    client.music_search("shajarian", sort_by="newest")

    assert "sortBy=popular" in session.calls[0]["url"]
    assert "sortBy=relevance" in session.calls[1]["url"]
    assert "sortBy=newest" in session.calls[2]["url"]


def test_user_by_mention_strips_the_at_sign_from_the_query():
    session = FakeSession(
        [FakeResponse(200, {"data": {"users": [{"displayName": "Ali"}]}})]
    )
    client = SessionClient("t", session=session)
    assert client.user_by_mention("@Ali")["displayName"] == "Ali"
    assert "q=Ali" in session.calls[0]["url"]


def test_download_writes_a_part_file_then_replaces_and_closes(tmp_path):
    session = FakeSession([])
    response = FakeResponse(200, content=b"abc")
    session._get_responses = [response]
    client = SessionClient("secret", session=session)
    target = tmp_path / "song.mp3"

    assert client.download("https://api2.vasl.social/api/x", str(target)) == str(target)
    assert target.read_bytes() == b"abc"
    assert not (tmp_path / "song.mp3.part").exists()
    assert response.closed is True


def test_download_wraps_transport_failures():
    import requests

    from vasl.errors import TransportError

    class BrokenSession:
        def get(self, *args, **kwargs):
            raise requests.ConnectionError("reset by peer")

    client = SessionClient("t", session=BrokenSession())
    with pytest.raises(TransportError):
        client.download("https://cdn.example/a.mp3")

    # The raw session stays alive; only the per-request response is closed.
    assert client._raw_session is not None


def test_is_authenticated_only_false_for_a_dead_or_missing_token(monkeypatch):
    monkeypatch.delenv("VASL_TOKEN", raising=False)
    no_token = SessionClient(session=FakeSession([]))
    assert no_token.is_authenticated() is False

    dead = SessionClient(
        "t",
        session=FakeSession(
            [FakeResponse(401, {"error": "INVALID_SESSION", "message": "dead"})]
        ),
        retries=0,
    )
    assert dead.is_authenticated() is False

    alive = SessionClient("t", session=FakeSession([FakeResponse(200, {"ok": True})]))
    assert alive.is_authenticated() is True


def test_is_authenticated_lets_network_errors_propagate():
    import requests

    from vasl.errors import ServerError, TransportError

    class Boom(FakeSession):
        def __init__(self, exc):
            super().__init__([])
            self.exc = exc

        def request(self, *args, **kwargs):
            raise self.exc

    flaky = SessionClient("t", session=Boom(requests.Timeout("slow")))
    with pytest.raises(TransportError):
        flaky.is_authenticated()

    broken = SessionClient(
        "t",
        session=FakeSession([FakeResponse(503, {"error": {"message": "down"}})]),
        retries=0,
    )
    with pytest.raises(ServerError):
        broken.is_authenticated()


def test_login_passes_the_transport_timeout_to_the_captcha_solver(monkeypatch):
    captured = {}

    def fake_solver(*args, **kwargs):
        captured.update(kwargs)
        return "cap-token"

    monkeypatch.setattr("vasl.session._solve_captcha", fake_solver)
    session = FakeSession(
        [
            FakeResponse(400, {"error": "CAPTCHA_REQUIRED", "message": "captcha"}),
            FakeResponse(200, {"token": "jwt"}),
        ]
    )
    client = SessionClient(session=session, timeout=7.5)
    client.login("user", "pass")

    assert captured["timeout"] == 7.5
    assert captured["workers"] == 1


def test_change_password_sends_the_bundle_body():
    session = FakeSession(
        [
            FakeResponse(200, {"ok": True}),
            FakeResponse(200, {"ok": True}),
            FakeResponse(200, {"ok": True}),
        ]
    )
    client = SessionClient("t", session=session)

    client.change_password("new-pass", current_password="old-pass")
    client.change_password("new-pass", sign_out_others=False)
    client.change_password("new-pass", old_password="old-pass")

    assert session.calls[0]["method"] == "PUT"
    assert session.calls[0]["url"].endswith("/user/profile/password")
    assert json.loads(session.calls[0]["data"]) == {
        "newPassword": "new-pass",
        "currentPassword": "old-pass",
        "signOutOthers": True,
    }
    assert json.loads(session.calls[1]["data"]) == {
        "newPassword": "new-pass",
        "signOutOthers": False,
    }
    assert json.loads(session.calls[2]["data"]) == {
        "newPassword": "new-pass",
        "currentPassword": "old-pass",
        "signOutOthers": True,
    }


def test_change_password_keeps_the_positional_old_password_compatible():
    session = FakeSession([FakeResponse(200, {"ok": True})])
    client = SessionClient("t", session=session)

    client.change_password("new-pass", "old-pass")

    assert json.loads(session.calls[0]["data"])["currentPassword"] == "old-pass"


def test_change_password_rejects_conflicting_alias_values():
    client = SessionClient("t", session=FakeSession([]))

    with pytest.raises(TypeError, match="current_password"):
        client.change_password("new-pass", current_password="one", old_password="two")
