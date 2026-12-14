from __future__ import annotations

import json
import os

import pytest

from vasl.cli import ensure_room_membership, load_credentials, save_credentials
from vasl.errors import ConflictError, VaslError


def test_save_credentials_creates_the_file_with_0600(tmp_path, monkeypatch):
    path = tmp_path / "credentials.json"
    monkeypatch.setattr("vasl.cli.CREDENTIALS_PATH", path)

    opened = []
    real_open = os.open

    def recording_open(file, flags, mode=0o777):
        opened.append((str(file), flags, mode))
        return real_open(file, flags, mode)

    monkeypatch.setattr("vasl.cli.os.open", recording_open)
    save_credentials({"token": "secret-token", "user_id": "42"})

    assert opened, "os.open must be used so the mode applies at creation"
    _, flags, mode = opened[0]
    assert mode == 0o600
    assert flags & os.O_CREAT and flags & os.O_TRUNC and flags & os.O_WRONLY
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "token": "secret-token",
        "user_id": "42",
    }
    assert not path.with_suffix(".tmp").exists()
    assert load_credentials()["token"] == "secret-token"


def test_ensure_room_membership_joins_and_swallows_already_member():
    calls = []

    class Client:
        def __init__(self, error=None):
            self.error = error

        def join_room(self, room_id):
            calls.append(room_id)
            if self.error:
                raise self.error
            return {"ok": True}

    ensure_room_membership(Client(), "room_1")
    ensure_room_membership(Client(ConflictError("already a member")), "room_2")
    ensure_room_membership(Client(VaslError("شما عضو این روم هستید")), "room_3")

    assert calls == ["room_1", "room_2", "room_3"]


def test_ensure_room_membership_does_not_hide_other_errors():
    class Client:
        def join_room(self, room_id):
            raise VaslError("room is private")

    with pytest.raises(VaslError):
        ensure_room_membership(Client(), "room_1")
