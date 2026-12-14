import sys

import pytest

from vasl.errors import RealtimeUnavailableError, TransportError
from vasl.realtime import Realtime


class StubEio:
    def __init__(self, state="connected"):
        self.state = state
        self.disconnects = 0

    def disconnect(self):
        self.disconnects += 1


class StubSio:
    def __init__(self, *, connected=False, engine_state="connected", response=None):
        self.connected = connected
        self.eio = StubEio(engine_state)
        self.response = {"ok": True} if response is None else response
        self.calls = []
        self.shutdowns = 0

    def call(self, event, data, timeout=None):
        self.calls.append((event, data, timeout))
        return self.response

    def shutdown(self):
        self.shutdowns += 1


def make_realtime(sio):
    rt = Realtime.__new__(Realtime)
    rt._sio = sio
    rt._rooms = set()
    rt._handlers = {}
    rt._ready_hooks = []
    import threading

    rt._send_lock = threading.Lock()
    rt._last_send = 0.0
    rt._last_send_by_room = {}
    rt.ready = threading.Event()
    rt.send_gap = 0
    rt.token = "test-token"
    rt.token_provider = None
    rt.url = "https://ws.example"
    rt.connect_timeout = 5
    rt.frozen = False
    rt.log = lambda *args, **kwargs: None
    return rt


def test_call_allowed_while_namespace_connect_is_still_completing():
    sio = StubSio(connected=False, engine_state="connected")
    rt = make_realtime(sio)

    ack = rt._call("chat:room:messages-init", {"roomId": "r1"}, timeout=5)

    assert ack == {"ok": True}
    assert sio.calls[0][0] == "chat:room:messages-init"


def test_call_rejected_when_transport_is_down():
    rt = make_realtime(StubSio(connected=False, engine_state="disconnected"))
    with pytest.raises(TransportError):
        rt._call("send-message", {"roomId": "r1"}, timeout=1)


def test_subscribe_tracks_room_only_on_successful_ack():
    rt = make_realtime(StubSio(response={"ok": True}))
    assert rt.subscribe("r1") == {"ok": True}
    assert rt.rooms == {"r1"}

    rejected = make_realtime(StubSio(response={"ok": False}))
    rejected.subscribe("r2")
    assert rejected.rooms == set()


def test_dispatch_skips_internal_events_and_fans_out():
    rt = make_realtime(StubSio())
    seen = []
    rt.add_handler("new-message", lambda data: seen.append(data))
    rt.add_handler("*", lambda data: seen.append(("any", data)))

    rt._dispatch("connect")
    assert seen == []

    rt._dispatch("new-message", {"content": "hi"})
    assert seen == [{"content": "hi"}, ("any", {"content": "hi"})]


def test_missing_socketio_raises_install_hint(monkeypatch):
    monkeypatch.setitem(sys.modules, "socketio", None)
    with pytest.raises(RealtimeUnavailableError) as excinfo:
        Realtime("token")
    assert "pip install" in str(excinfo.value)


def test_close_calls_shutdown_and_disconnects_engine():
    sio = StubSio(connected=False, engine_state="connected")
    rt = make_realtime(sio)
    rt.close()

    assert sio.shutdowns == 1
    assert sio.eio.disconnects == 1


# -- token refresh, ready timeout, replies, throttling, freeze, voice -----


def test_auth_payload_uses_the_provider_on_every_reconnect():
    rt = make_realtime(StubSio())
    rt.token = "stale"
    rt.token_provider = lambda: "fresh"

    assert rt.auth_payload() == {"token": "Bearer fresh"}
    assert rt.token == "fresh"

    rt.token_provider = lambda: None
    assert rt.auth_payload() == {"token": "Bearer fresh"}


class ConnectStub(StubSio):
    def __init__(self):
        super().__init__()
        self.connect_calls = []

    def connect(self, url, **kwargs):
        self.connect_calls.append((url, kwargs))


def test_connect_passes_a_callable_auth_and_raises_when_ready_never_fires():
    sio = ConnectStub()
    rt = make_realtime(sio)
    rt.token = "tok"

    with pytest.raises(TransportError, match="timed out waiting for realtime ready"):
        rt.connect(timeout=0.01)

    url, kwargs = sio.connect_calls[0]
    assert url == "https://ws.example"
    assert callable(kwargs["auth"])
    assert kwargs["auth"]() == {"token": "Bearer tok"}
    assert kwargs["transports"] == ["websocket"]
    assert kwargs["wait_timeout"] == 0.01


def test_send_message_omits_reply_to_unless_given():
    sio = StubSio()
    rt = make_realtime(sio)

    rt.send_message("r1", "plain")
    rt.send_message("r2", "threaded", reply_to="m1")
    rt.send_message("r3", "object", reply_to={"messageId": "m2"})

    assert "replyTo" not in sio.calls[0][1]
    assert sio.calls[1][1]["replyTo"] == {"messageId": "m1"}
    assert sio.calls[2][1]["replyTo"] == {"messageId": "m2"}


def test_send_gap_is_tracked_per_room(monkeypatch):
    sio = StubSio()
    rt = make_realtime(sio)
    rt.send_gap = 100
    sleeps = []
    monkeypatch.setattr(
        "vasl.realtime.time.sleep", lambda seconds: sleeps.append(seconds)
    )

    rt.send_message("room-a", "one")
    rt.send_message("room-b", "two")  # a different room must not wait
    rt.send_message("room-a", "three")

    assert len(sleeps) == 1
    assert sleeps[0] > 90
    assert set(rt._last_send_by_room) == {"room-a", "room-b"}


def test_a_frozen_ack_is_detected_and_logged():
    sio = StubSio(response={"ok": False, "error": "حساب شما فریز شده است"})
    rt = make_realtime(sio)
    logs = []
    rt.log = logs.append

    rt.send_message("r1", "hi")

    assert rt.frozen is True
    assert any("frozen" in line for line in logs)


def test_a_regular_rejection_does_not_flag_the_account():
    sio = StubSio(response={"ok": False, "error": "slow down"})
    rt = make_realtime(sio)
    logs = []
    rt.log = logs.append

    rt.send_message("r1", "hi")

    assert rt.frozen is False
    assert any("rejected" in line for line in logs)


def test_voice_signalling_helpers_emit_the_documented_events():
    sio = StubSio()
    rt = make_realtime(sio)

    rt.vc_join("r1")
    rt.vc_leave("r1")
    rt.rtc_ice_candidate("r1", "7", {"candidate": "abc"})
    rt.rtc_answer("r1", "7", "v=0\r\nm=audio 9 RTP/AVP 0")

    assert sio.calls[0][0] == "vc:join"
    assert sio.calls[0][1] == {"roomId": "r1", "micMuted": False}
    assert sio.calls[1] == ("vc:leave", {"roomId": "r1"}, 4.0)
    assert sio.calls[2][0] == "rtc:ice-candidate"
    assert sio.calls[2][1] == {
        "to": "7",
        "roomId": "r1",
        "data": {"candidate": "abc"},
    }
    assert sio.calls[3][0] == "rtc:answer"
    assert sio.calls[3][1]["data"]["type"] == "answer"


def test_rtc_offer_injects_stereo_fmtp_by_default():
    sio = StubSio()
    rt = make_realtime(sio)
    sdp = "\r\n".join(
        [
            "v=0",
            "m=audio 9 UDP/TLS/RTP/SAVPF 111",
            "a=rtpmap:111 opus/48000/2",
        ]
    )

    rt.rtc_offer("r1", "7", sdp)

    payload = sio.calls[0][1]
    assert payload["data"]["type"] == "offer"
    assert "stereo=1" in payload["data"]["sdp"]
    assert "sprop-stereo=1" in payload["data"]["sdp"]

    rt.rtc_offer("r1", "7", sdp, stereo=False)
    assert sio.calls[1][1]["data"]["sdp"] == sdp


def test_ice_candidate_accepts_an_object_with_to_dict():
    class Candidate:
        def to_dict(self):
            return {"candidate": "c1"}

    sio = StubSio()
    rt = make_realtime(sio)
    rt.rtc_ice_candidate("r1", "7", Candidate())
    assert sio.calls[0][1]["data"] == {"candidate": "c1"}


# -- voice moderation ------------------------------------------------------


def test_voice_moderation_events_and_payloads():
    sio = StubSio()
    rt = make_realtime(sio)

    rt.vc_mod_mute("r1", 7)
    rt.vc_mod_kick("r1", "8")
    rt.vc_mod_media_off("r1", "9", "screen")
    rt.vc_mute_all("r1")
    rt.vc_unmute_all("r1")
    rt.vc_set_mute_newcomers("r1", on=True)

    assert sio.calls[0] == (
        "vc:mod-mute",
        {"roomId": "r1", "targetUserId": "7", "mute": True},
        8.0,
    )
    assert sio.calls[1] == (
        "vc:mod-kick",
        {"roomId": "r1", "targetUserId": "8"},
        8.0,
    )
    assert sio.calls[2] == (
        "vc:mod-media-off",
        {"roomId": "r1", "targetUserId": "9", "kind": "screen"},
        8.0,
    )
    assert sio.calls[3][0] == "vc:mute-all"
    assert sio.calls[3][1] == {"roomId": "r1"}
    assert sio.calls[4][0] == "vc:unmute-all"
    assert sio.calls[5] == (
        "vc:set-mute-newcomers",
        {"roomId": "r1", "on": True},
        8.0,
    )


def test_voice_mod_mute_can_lift_a_mute():
    sio = StubSio()
    rt = make_realtime(sio)
    rt.vc_mod_mute("r1", "7", mute=False)
    assert sio.calls[0][1]["mute"] is False


def test_voice_moderation_validates_ids_and_media_kind_locally():
    sio = StubSio()
    rt = make_realtime(sio)

    with pytest.raises(ValueError):
        rt.vc_mod_kick("", "7")
    with pytest.raises(ValueError):
        rt.vc_mod_kick("r1", "  ")
    with pytest.raises(ValueError):
        rt.vc_mod_media_off("r1", "7", "mic")
    assert sio.calls == []


def test_voice_media_policy_payload_and_validation():
    sio = StubSio()
    rt = make_realtime(sio)

    rt.vc_set_media_policy("r1", cam_policy="admins", scr_policy="همه")
    assert sio.calls[0] == (
        "vc:set-media-policy",
        {"roomId": "r1", "camPolicy": "admins", "scrPolicy": "everyone"},
        8.0,
    )

    rt.vc_set_media_policy("r1", cam_policy="everyone")
    assert "scrPolicy" not in sio.calls[1][1]

    with pytest.raises(ValueError):
        rt.vc_set_media_policy("r1")
    with pytest.raises(ValueError):
        rt.vc_set_media_policy("r1", cam_policy="members")
    assert len(sio.calls) == 2


# -- round 2: room validation and defaults --------------------------------


def test_mute_all_helpers_validate_the_room_locally():
    sio = StubSio()
    rt = make_realtime(sio)

    for call in (
        lambda: rt.vc_mute_all(""),
        lambda: rt.vc_unmute_all("  "),
        lambda: rt.vc_set_mute_newcomers(""),
        lambda: rt.vc_set_media_policy("", cam_policy="everyone"),
    ):
        with pytest.raises(ValueError):
            call()
    assert sio.calls == []


def test_mod_media_off_defaults_to_camera_and_accepts_aliases():
    sio = StubSio()
    rt = make_realtime(sio)

    rt.vc_mod_media_off("r1", "7")
    rt.vc_mod_media_off("r1", "8", "دوربین")
    assert sio.calls[0][1]["kind"] == "camera"
    assert sio.calls[1][1]["kind"] == "camera"
