import json

import pytest
from conftest import FakeResponse, FakeSession

from vasl.devapi import DevClient
from vasl.errors import APIError, SessionExpiredError


def test_bearer_auth_sends_full_key():
    session = FakeSession([FakeResponse(200, {"level": 1, "scopes": []})])
    api = DevClient("vsk_live_abc_secret", session=session)
    api.me()

    call = session.last_call
    assert call["method"] == "GET"
    assert call["url"] == "https://api2.vasl.social/api/v1/me"
    assert call["headers"]["Authorization"] == "Bearer vsk_live_abc_secret"


def test_signed_auth_sends_only_key_id_and_signs_full_wire_path():
    session = FakeSession([FakeResponse(200, {"level": 2})])
    api = DevClient("vsk_live_abc_secret", signed=True, session=session)
    api.me()

    headers = session.last_call["headers"]
    assert "Authorization" not in headers
    assert headers["X-Vasl-Key"] == "vsk_live_abc"
    assert headers["X-Vasl-Signature"].startswith("v1=")
    assert headers["X-Vasl-Timestamp"].isdigit()

    # The signature must cover /api/v1/me (the on-the-wire path), not /me.
    from vasl.signing import canonical_string

    base = canonical_string(
        "GET",
        "/api/v1/me",
        b"",
        headers["X-Vasl-Timestamp"],
        headers["X-Vasl-Nonce"],
    )
    import hashlib
    import hmac

    expected = "v1=" + hmac.new(b"secret", base.encode(), hashlib.sha256).hexdigest()
    assert headers["X-Vasl-Signature"] == expected


def test_signed_auth_requires_full_key():
    with pytest.raises(ValueError):
        DevClient("no-secret-part", signed=True)


def test_search_returns_items_from_nested_payload():
    session = FakeSession(
        [FakeResponse(200, {"data": {"tracks": [{"id": "1"}, {"id": "2"}]}})]
    )
    api = DevClient("vsk_live_abc_secret", session=session)
    tracks = api.search.tracks(artist="Shajarian", limit=2)

    assert [t["id"] for t in tracks] == ["1", "2"]
    assert "artist=Shajarian" in session.last_call["url"]
    assert "limit=2" in session.last_call["url"]


def test_chat_send_posts_content_json():
    session = FakeSession([FakeResponse(200, {"ok": True})])
    api = DevClient("vsk_live_abc_secret", session=session)
    api.chat.send("room1", "hello")

    call = session.last_call
    assert call["method"] == "POST"
    assert call["url"].endswith("/chat/rooms/room1/messages")
    assert json.loads(call["data"]) == {"content": "hello"}


def test_upload_full_cycle():
    session = FakeSession(
        [
            FakeResponse(
                200,
                {
                    "upload": {
                        "uploadUrl": "https://storage.example/put",
                        "key": "vasls/1/file.mp3",
                        "publicUrl": "https://cdn.v-storage.cloud/vasls/1/file.mp3",
                    }
                },
            ),
            FakeResponse(200, {"file": {"id": "f1"}}),
        ]
    )
    api = DevClient("vsk_live_abc_secret", session=session)
    result = api.uploads.upload(b"ID3data", filename="song.mp3")

    assert result.file_id == "f1"
    assert result.public_url == "https://cdn.v-storage.cloud/vasls/1/file.mp3"
    assert session.put_calls[0]["url"] == "https://storage.example/put"
    assert session.put_calls[0]["headers"]["Content-Type"] == "audio/mpeg"
    assert session.put_calls[0]["data"] == b"ID3data"
    # The 2026-11 docs use the snake_case contract.
    assert json.loads(session.calls[0]["data"]) == {
        "filename": "song.mp3",
        "mime_type": "audio/mpeg",
        "file_size": 7,
    }
    assert json.loads(session.calls[-1]["data"]) == {"storage_key": "vasls/1/file.mp3"}


def test_upload_falls_back_to_camel_case_when_rejected():
    session = FakeSession(
        [
            FakeResponse(200, {"uploadUrl": "https://s.example/put", "key": "k1"}),
            FakeResponse(
                400,
                {"error": {"code": "validation_error", "message": "bad body"}},
            ),
            FakeResponse(200, {"file": {"id": "f1"}}),
        ]
    )
    api = DevClient("vsk_live_abc_secret", session=session)
    result = api.uploads.upload(b"data", filename="a.txt", name="A", tags=["x"])

    assert result.file_id == "f1"
    assert json.loads(session.calls[-1]["data"]) == {
        "key": "k1",
        "name": "A",
        "tags": ["x"],
    }


def test_upload_batch_posts_the_file_list():
    session = FakeSession([FakeResponse(200, {"results": [{"ok": True}]})])
    api = DevClient("vsk_live_abc_secret", session=session)
    api.uploads.batch(
        [{"filename": "a.mp3", "mime_type": "audio/mpeg", "file_size": 3}]
    )

    call = session.last_call
    assert call["method"] == "POST"
    assert call["url"].endswith("/uploads/batch")
    assert json.loads(call["data"])["files"][0]["filename"] == "a.mp3"


def test_upload_rejects_a_presign_without_targets():
    session = FakeSession([FakeResponse(200, {"key": "k1"})])
    api = DevClient("vsk_live_abc_secret", session=session)

    with pytest.raises(APIError):
        api.uploads.upload(b"data", filename="a.txt")

    assert session.put_calls == []


def test_paginate_follows_offsets_until_short_page():
    session = FakeSession(
        [
            FakeResponse(200, {"data": [{"id": "1"}, {"id": "2"}]}),
            FakeResponse(200, {"data": [{"id": "3"}]}),
        ]
    )
    api = DevClient("vsk_live_abc_secret", session=session)
    ids = [item["id"] for item in api.paginate("/vasls", limit=2)]

    assert ids == ["1", "2", "3"]
    assert "offset=0" in session.calls[0]["url"]
    assert "offset=2" in session.calls[1]["url"]


def test_expired_session_error_propagates_from_client():
    session = FakeSession(
        [
            FakeResponse(
                401,
                {"error": {"code": "session_token_not_accepted", "message": "x"}},
            )
        ]
    )
    api = DevClient("vsk_live_abc_secret", session=session, retries=0)
    with pytest.raises(SessionExpiredError):
        api.me()


def test_missing_key_fails_locally_without_a_request(monkeypatch):
    monkeypatch.delenv("VASL_API_KEY", raising=False)
    session = FakeSession([])
    api = DevClient(session=session)

    with pytest.raises(Exception) as excinfo:
        api.me()

    assert "no API key" in str(excinfo.value)
    assert session.calls == []


def test_key_can_come_from_environment(monkeypatch):
    monkeypatch.setenv("VASL_API_KEY", "vsk_live_env_secret")
    api = DevClient(session=FakeSession([]))
    assert api.api_key == "vsk_live_env_secret"


# -- encoded path segments, absolute URLs and server-capped pagination -----


def test_dynamic_segments_are_percent_encoded():
    session = FakeSession(
        [
            FakeResponse(200, {"ok": True}),  # music.artist
            FakeResponse(200, {"ok": True}),  # chat.room
            FakeResponse(200, {"ok": True}),  # users.get
        ]
    )
    api = DevClient("vsk_live_abc_secret", session=session)

    api.music.artist("AC/DC")
    api.chat.room("room/1")
    api.users.get("@م")

    assert "/music/artists/AC%2FDC" in session.calls[0]["url"]
    assert "/chat/rooms/room%2F1" in session.calls[1]["url"]
    assert "/users/@%D9%85" in session.calls[2]["url"]


def test_signed_request_signs_the_wire_path_of_an_encoded_segment():
    session = FakeSession([FakeResponse(200, {"ok": True})])
    api = DevClient("vsk_live_abc_secret", signed=True, session=session)

    api.music.artist("محمد رضا")

    call = session.calls[0]
    assert "%D9%85" in call["url"]
    assert "%20" in call["url"]

    import hashlib
    import hmac
    from urllib.parse import urlsplit

    from vasl.signing import canonical_string

    headers = call["headers"]
    base = canonical_string(
        "GET",
        urlsplit(call["url"]).path,
        b"",
        headers["X-Vasl-Timestamp"],
        headers["X-Vasl-Nonce"],
    )
    expected = "v1=" + hmac.new(b"secret", base.encode(), hashlib.sha256).hexdigest()
    assert headers["X-Vasl-Signature"] == expected


def test_paginate_advances_by_items_when_the_server_caps_the_page():
    def page(ids):
        return FakeResponse(200, {"data": [{"id": i} for i in ids]})

    session = FakeSession([page(range(20)), page(range(20, 40)), page(range(40, 45))])
    api = DevClient("vsk_live_abc_secret", session=session)
    ids = [item["id"] for item in api.paginate("/vasls", limit=50)]

    assert ids == list(range(45))
    assert "offset=0" in session.calls[0]["url"]
    assert "offset=20" in session.calls[1]["url"]
    assert "offset=40" in session.calls[2]["url"]
    assert len(session.calls) == 3


def test_paginate_stops_on_the_empty_page_after_an_exact_multiple():
    def page(ids):
        return FakeResponse(200, {"data": [{"id": i} for i in ids]})

    session = FakeSession([page([1, 2]), page([])])
    api = DevClient("vsk_live_abc_secret", session=session)
    assert [item["id"] for item in api.paginate("/vasls", limit=2)] == [1, 2]
    assert len(session.calls) == 2


def test_paginate_keeps_a_repeated_full_page_when_limit_is_larger():
    def page(ids):
        return FakeResponse(200, {"data": [{"id": i} for i in ids]})

    # Server caps every page at 3 even though 10 were requested; a full page
    # must never be mistaken for the last one.
    session = FakeSession([page([1, 2, 3]), page([4, 5, 6]), page([7])])
    api = DevClient("vsk_live_abc_secret", session=session)
    assert [item["id"] for item in api.paginate("/vasls", limit=10)] == [
        1,
        2,
        3,
        4,
        5,
        6,
        7,
    ]
