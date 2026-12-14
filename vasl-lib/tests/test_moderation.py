import base64
import json

import pytest
from conftest import FakeResponse, FakeSession

from vasl.moderation import (
    ALL_RESTRICTIONS,
    MUTED_ALL,
    duration_seconds,
    is_admin_role,
    is_owner_role,
    normalize_media_kind,
    normalize_media_policy,
    normalize_permissions,
    normalize_restrictions,
    role_of,
)
from vasl.session import SessionClient


def jwt(user_id="u1"):
    payload = (
        base64.urlsafe_b64encode(json.dumps({"id": user_id}).encode())
        .decode()
        .rstrip("=")
    )
    return f"head.{payload}.sig"


def make_client(*payloads, token=None):
    token = token if token is not None else jwt()
    session = FakeSession([FakeResponse(200, payload) for payload in payloads])
    return SessionClient(token, session=session), session


def body_of(call):
    return json.loads(call["data"])


# -- vocabulary ------------------------------------------------------------


def test_normalize_restrictions_accepts_dicts_lists_strings_and_bool():
    assert normalize_restrictions(None) == {}
    assert normalize_restrictions(False) == {}
    assert normalize_restrictions(True) == {MUTED_ALL: True}
    assert normalize_restrictions(["text", "photos"]) == {
        "sendText": True,
        "sendImage": True,
    }
    assert normalize_restrictions("sendText, sendFile") == {
        "sendText": True,
        "sendFile": True,
    }
    assert normalize_restrictions({"sendVideo": True, "sendGif": False}) == {
        "sendVideo": True
    }
    assert normalize_restrictions(["voice", "وصل", "استیکر", "فایل"]) == {
        "sendAudio": True,
        "sendVasl": True,
        "sendSticker": True,
        "sendFile": True,
    }


def test_normalize_restrictions_drops_false_and_rejects_typos():
    assert normalize_restrictions({"sendText": 0, "sendImage": 1}) == {
        "sendImage": True
    }
    with pytest.raises(ValueError) as excinfo:
        normalize_restrictions("sendTxt")
    assert "unknown restriction" in str(excinfo.value)
    assert "sendText" in str(excinfo.value)


def test_normalize_restrictions_can_forward_a_new_server_key():
    assert normalize_restrictions({"sendPoll": True}, strict=False) == {
        "sendPoll": True
    }


def test_duration_seconds_parses_compound_and_persian_units():
    assert duration_seconds(None) is None
    assert duration_seconds(90) == 90
    assert duration_seconds("90") == 90
    assert duration_seconds("90s") == 90
    assert duration_seconds("10m") == 600
    assert duration_seconds("1h30m") == 5400
    assert duration_seconds("2d") == 172800
    assert duration_seconds("1w") == 604800
    assert duration_seconds("۱ ساعت و ۳۰ دقیقه") == 5400
    assert duration_seconds("۲ روز") == 172800
    assert duration_seconds(1.5) == 1


def test_duration_seconds_accepts_permanent_spellings():
    for value in (None, 0, "", "0", "permanent", "forever", "دائمی"):
        assert duration_seconds(value) is None


def test_duration_seconds_rejects_negative_unknown_and_garbage():
    for value in (-5, "-5m", "10y", "soon", True):
        with pytest.raises(ValueError):
            duration_seconds(value)


def test_media_policy_and_kind_aliases():
    assert normalize_media_policy("everyone") == "everyone"
    assert normalize_media_policy("ADMIN") == "admins"
    assert normalize_media_policy("همه") == "everyone"
    assert normalize_media_policy(None) is None
    with pytest.raises(ValueError):
        normalize_media_policy("members")

    assert normalize_media_kind() == "camera"
    assert normalize_media_kind("cam") == "camera"
    assert normalize_media_kind("screen-share") == "screen"
    assert normalize_media_kind("اشتراک") == "screen"
    with pytest.raises(ValueError):
        normalize_media_kind("microphone")


def test_role_helpers_and_payload_shapes():
    assert role_of({"myRole": "Owner"}) == "owner"
    assert role_of({"data": {"roomRole": "admin"}}) == "admin"
    assert role_of({"member": {"role": "member"}}) == "member"
    assert role_of({"nothing": 1}) is None
    assert role_of("nope") is None

    assert is_admin_role("owner") is True
    assert is_admin_role("ADMIN") is True
    assert is_admin_role("member") is False
    assert is_owner_role("owner") is True
    assert is_owner_role("admin") is False


def test_permissions_must_be_a_mapping():
    assert normalize_permissions(None) is None
    assert normalize_permissions({"pin": 1, "ban": 0}) == {
        "pin": True,
        "ban": False,
    }
    with pytest.raises(ValueError):
        normalize_permissions(True)


def test_all_restrictions_include_every_content_type():
    assert MUTED_ALL in ALL_RESTRICTIONS
    assert "sendSticker" in ALL_RESTRICTIONS


# -- moderation endpoints --------------------------------------------------


def test_kick_user_uses_target_user_id():
    client, session = make_client({"ok": True})
    client.kick_user("room_1", "u/9")

    call = session.last_call
    assert call["method"] == "POST"
    assert call["url"].endswith("/chat/rooms/room_1/kick")
    assert body_of(call) == {"targetUserId": "u/9"}


def test_ban_and_unban_send_the_documented_shapes():
    client, session = make_client({"ok": True}, {"ok": True})
    client.ban_user("room_1", "u1", "spam")
    client.unban_user("room_1", "u 2")

    ban = session.calls[0]
    assert ban["method"] == "POST"
    assert ban["url"].endswith("/chat/rooms/room_1/ban")
    assert body_of(ban) == {"userId": "u1", "reason": "spam"}

    unban = session.calls[1]
    assert unban["method"] == "DELETE"
    assert unban["url"].endswith("/chat/rooms/room_1/ban/u%202")


def test_banned_and_restricted_lists_unwrap():
    client, _ = make_client(
        {"data": {"banned": [{"userId": "u1"}]}},
        {"data": {"restricted": [{"userId": "u2"}]}},
    )
    assert client.banned_users("room_1") == [{"userId": "u1"}]
    assert client.restricted_users("room_1") == [{"userId": "u2"}]


def test_restrict_sends_a_normalized_dict_and_omits_permanent_duration():
    client, session = make_client({"ok": True})
    client.restrict_user("room_1", "u1", ["text", "photos"])

    call = session.last_call
    assert call["url"].endswith("/chat/rooms/room_1/restrict/u1")
    assert body_of(call) == {"restrictions": {"sendText": True, "sendImage": True}}


def test_restrict_includes_duration_seconds():
    client, session = make_client({"ok": True})
    client.restrict_user("room_1", "u1", "text", duration="15m")

    assert body_of(session.last_call) == {
        "restrictions": {"sendText": True},
        "durationSec": 900,
    }


def test_restrict_rejects_an_unknown_restriction_before_any_request():
    client, session = make_client()
    with pytest.raises(ValueError):
        client.restrict_user("room_1", "u1", "sendTxt")
    assert session.calls == []


def test_mute_uses_muted_all_and_unmute_removes_restrictions():
    client, session = make_client({"ok": True}, {"ok": True})
    client.mute_user("room_1", "u1", duration="1h")
    client.unmute_user("room_1", "u1")

    mute = session.calls[0]
    assert mute["url"].endswith("/restrict/u1")
    assert body_of(mute) == {
        "restrictions": {MUTED_ALL: True},
        "durationSec": 3600,
    }

    unmute = session.calls[1]
    assert unmute["method"] == "DELETE"
    assert unmute["url"].endswith("/restrict/u1")


def test_promote_admin_omits_permissions_when_none_and_sends_a_dict():
    client, session = make_client({"ok": True}, {"ok": True})
    client.promote_admin("room_1", "u1")
    client.promote_admin("room_1", "u2", {"pinMessages": True})

    assert body_of(session.calls[0]) == {"userId": "u1"}
    assert body_of(session.calls[1]) == {
        "userId": "u2",
        "permissions": {"pinMessages": True},
    }
    assert session.calls[1]["url"].endswith("/chat/rooms/room_1/admin")


def test_demote_and_update_admin_permissions():
    client, session = make_client({"ok": True}, {"ok": True})
    client.demote_admin("room_1", "u1")
    client.update_admin_permissions("room_1", "u2", {"banUsers": False})

    assert session.calls[0]["method"] == "DELETE"
    assert session.calls[0]["url"].endswith("/admin/u1")
    assert session.calls[1]["method"] == "PATCH"
    assert body_of(session.calls[1]) == {"permissions": {"banUsers": False}}

    with pytest.raises(ValueError):
        client.update_admin_permissions("room_1", "u2", None)


def test_set_member_title_omits_color_and_encodes_ids():
    client, session = make_client({"ok": True})
    client.set_member_title("room_1", "u 1", "  DJ  ")

    call = session.last_call
    assert call["method"] == "PATCH"
    assert call["url"].endswith("/chat/rooms/room_1/members/u%201/title")
    assert body_of(call) == {"title": "DJ"}


def test_set_member_title_sends_the_color_when_given():
    client, session = make_client({"ok": True})
    client.set_member_title("room_1", "u1", "DJ", "#ff0000")
    assert body_of(session.last_call)["titleColor"] == "#ff0000"


def test_transfer_owner_requires_password_locally():
    client, session = make_client({"ok": True})
    with pytest.raises(ValueError):
        client.transfer_owner("room_1", "u1", "")
    assert session.calls == []

    client.transfer_owner("room_1", "u1", "secret")
    assert body_of(session.last_call) == {"userId": "u1", "password": "secret"}


def test_room_settings_read_only_and_default_restrictions():
    client, session = make_client({"ok": True}, {"ok": True})
    client.set_room_read_only("room_1", True)
    client.set_default_restrictions("room_1", ["text"])

    read_only = body_of(session.calls[0])
    assert read_only == {"readOnly": True}
    assert body_of(session.calls[1]) == {"defaultRestrictions": {"sendText": True}}
    assert session.calls[0]["method"] == "PATCH"
    assert session.calls[0]["url"].endswith("/chat/rooms/room_1/settings")


def test_update_room_settings_merges_and_rejects_empty():
    client, session = make_client({"ok": True})
    client.update_room_settings("room_1", {"readOnly": 1}, slowModeSec=30)
    assert body_of(session.last_call) == {"readOnly": True, "slowModeSec": 30}

    with pytest.raises(ValueError):
        client.update_room_settings("room_1")
    with pytest.raises(ValueError):
        client.update_room_settings("room_1", settings=[])


def test_pin_unpin_and_pins():
    client, session = make_client(
        {"ok": True},
        {"ok": True},
        {"ok": True},
        {"room": {"pinnedMessages": [{"_id": "m1"}]}},
    )
    client.pin_message("room_1", "m1")
    client.unpin_message("room_1", "m1")
    client.unpin_message("room_1")
    pins = client.pinned_messages("room_1")

    assert body_of(session.calls[0]) == {"messageId": "m1"}
    assert session.calls[1]["url"].endswith("/pin?messageId=m1")
    assert session.calls[2]["url"].endswith("/pin")
    assert "messageId" not in session.calls[2]["url"]
    assert pins == [{"_id": "m1"}]
    assert session.calls[3]["url"].endswith("/chat/rooms/room_1/info")

    client2, session2 = make_client({"ok": True})
    client2.unpin_all_messages("room_1")
    assert session2.calls[0]["url"].endswith("/pins")


def test_purge_member_messages_sends_ban_flag_and_reason():
    client, session = make_client({"ok": True}, {"ok": True})
    client.purge_member_messages("room_1", "u 1", ban=True, reason="spam")
    client.purge_member_messages("room_1", "u2")

    assert session.calls[0]["method"] == "DELETE"
    purge_url = session.calls[0]["url"]
    assert "/chat/rooms/room_1/messages/from/u%201?" in purge_url
    assert "ban=1" in purge_url
    assert "reason=spam" in session.calls[0]["url"]
    assert "ban=0" in session.calls[1]["url"]
    assert "reason=" not in session.calls[1]["url"]


def test_batch_delete_sends_json_body_on_delete_and_dedupes():
    client, session = make_client({"ok": True})
    client.batch_delete_messages("room_1", ["m1", " m2 ", "m1"])

    call = session.last_call
    assert call["method"] == "DELETE"
    assert call["url"].endswith("/chat/rooms/room_1/messages/batch")
    assert body_of(call) == {"messageIds": ["m1", "m2"]}

    with pytest.raises(ValueError):
        client.batch_delete_messages("room_1", [])


def test_clear_room_messages():
    client, session = make_client({"ok": True})
    client.clear_room_messages("room_1")
    assert session.last_call["method"] == "DELETE"
    assert session.last_call["url"].endswith("/chat/rooms/room_1/messages")


def test_search_room_members_keeps_an_empty_query():
    client, session = make_client({"data": {"members": [{"userId": "u1"}]}})
    members = client.search_room_members("room_1")

    assert members == [{"userId": "u1"}]
    assert "q=" in session.last_call["url"]
    assert session.last_call["url"].endswith("/members/search?q=")


def test_room_actions_params():
    client, session = make_client({"data": {"actions": []}})
    client.room_actions("room_1", types=["ban", "kick"], actor="u1", cursor="c1")

    url = session.last_call["url"]
    assert "/chat/rooms/room_1/actions?" in url
    assert "v=2" in url
    assert "types=ban%2Ckick" in url
    assert "actor=u1" in url
    assert "cursor=c1" in url


def test_room_action_message():
    client, session = make_client({"data": {"content": "x"}})
    assert client.room_action_message("room_1", "a1", "m1") == {"content": "x"}
    assert session.last_call["url"].endswith("/actions/a1/message?messageId=m1")


def test_moderation_rejects_empty_ids_without_network():
    client, session = make_client()
    for call in (
        lambda: client.kick_user("", "u1"),
        lambda: client.ban_user("room_1", " "),
        lambda: client.pin_message("room_1", ""),
        lambda: client.clear_room_messages(""),
    ):
        with pytest.raises(ValueError):
            call()
    assert session.calls == []


def test_room_and_room_type_channel():
    client, session = make_client(
        {"room": {"roomId": "room_1", "roomType": "channel"}},
        {"room": {"roomId": "room_1", "roomType": "channel"}},
        {"room": {"roomId": "room_2", "roomType": "group"}},
    )
    assert client.room("room_1")["roomType"] == "channel"
    assert client.is_channel("room_1") is True
    assert client.room_type("room_2") == "group"
    assert session.calls[0]["url"].endswith("/chat/rooms/room_1/info")


def test_room_role_reads_my_role_from_init():
    client, session = make_client(
        {"room": {"roomId": "room_1", "myRole": "Owner"}},
        {"room": {"roomId": "room_1", "myRole": "Owner"}},
    )
    assert client.room_role("room_1") == "owner"
    assert client.is_room_admin("room_1") is True
    assert len(session.calls) == 2
    assert session.calls[0]["url"].endswith("/chat/rooms/room_1/init?membersLimit=1")


def test_room_role_reads_another_member_from_search():
    client, session = make_client({"members": [{"userId": "u2", "role": "admin"}]})
    assert client.room_role("room_1", "u2") == "admin"
    assert session.calls[0]["url"].endswith("/members/search?q=")


def test_room_role_returns_none_when_the_member_is_missing():
    client, _ = make_client(
        {"members": [{"userId": "u2", "role": "member"}]},
        {"members": [{"userId": "u2", "role": "member"}]},
    )
    assert client.room_role("room_1", "u3") is None
    assert client.is_room_admin("room_1", "u3") is False


def test_room_role_without_any_identity_makes_no_request(monkeypatch):
    monkeypatch.delenv("VASL_TOKEN", raising=False)
    session = FakeSession([])
    bare = SessionClient(session=session)
    assert bare.room_role("room_1") is None
    assert session.calls == []


# -- round 2: input shapes and local validation ---------------------------


def test_duration_seconds_accepts_spaced_and_decimal_units():
    assert duration_seconds("1.5 h") == 5400
    assert duration_seconds("10 minutes") == 600
    assert duration_seconds("۱٫۵ ساعت") == 5400


def test_normalize_restrictions_accepts_sets_and_generators():
    assert normalize_restrictions({"text", "gif"}) == {
        "sendText": True,
        "sendGif": True,
    }
    assert normalize_restrictions(iter(["sticker"])) == {"sendSticker": True}


def test_restrict_accepts_a_comma_string_and_float_duration():
    client, session = make_client({"ok": True})
    client.restrict_user("room_1", "u1", "text, video", duration=1.5)
    assert body_of(session.last_call) == {
        "restrictions": {"sendText": True, "sendVideo": True},
        "durationSec": 1,
    }


def test_restrict_treats_zero_duration_as_permanent():
    client, session = make_client({"ok": True})
    client.restrict_user("room_1", "u1", "text", duration=0)
    assert "durationSec" not in body_of(session.last_call)


def test_ban_reason_defaults_to_empty_and_promote_rejects_bad_permissions():
    client, session = make_client({"ok": True})
    client.ban_user("room_1", "u1")
    assert body_of(session.last_call) == {"userId": "u1", "reason": ""}

    with pytest.raises(ValueError):
        client.promote_admin("room_1", "u1", ["pin"])
    assert len(session.calls) == 1


def test_room_actions_accepts_one_type_as_a_string():
    client, session = make_client({"data": {"actions": []}})
    client.room_actions("room_1", types="ban")
    assert "types=ban" in session.last_call["url"]


def test_batch_delete_accepts_ints_and_dedupes():
    client, session = make_client({"ok": True})
    client.batch_delete_messages("room_1", ["1", 2, " 2 "])
    assert body_of(session.last_call) == {"messageIds": ["1", "2"]}


def test_unpin_without_id_sends_no_query():
    client, session = make_client({"ok": True})
    client.unpin_message("room_1")
    assert "?" not in session.last_call["url"]


def test_room_role_matches_a_nested_member_user_id():
    client, session = make_client(
        {"members": [{"user": {"_id": "u9"}, "role": "ADMIN"}]}
    )
    assert client.room_role("room_1", "u9") == "admin"
    assert session.calls[0]["url"].endswith("/members/search?q=")


def test_room_type_returns_none_when_missing():
    client, _ = make_client({"room": {"roomId": "room_1"}})
    assert client.room_type("room_1") is None


def test_set_room_read_only_false_sends_false():
    client, session = make_client({"ok": True})
    client.set_room_read_only("room_1", False)
    assert body_of(session.last_call) == {"readOnly": False}


def test_set_default_restrictions_none_clears_them():
    client, session = make_client({"ok": True})
    client.set_default_restrictions("room_1", None)
    assert body_of(session.last_call) == {"defaultRestrictions": {}}


# -- round 3: precision, immutability and encoding -------------------------


def test_duration_accepts_a_bare_decimal_string():
    assert duration_seconds("1.5") == 1
    assert duration_seconds("۲٫۵") == 2
    assert duration_seconds("2.9") == 2


def test_normalizers_do_not_mutate_their_inputs():
    mapping = {"sendText": True, "sendImage": False}
    assert normalize_restrictions(mapping) == {"sendText": True}
    assert mapping == {"sendText": True, "sendImage": False}

    items = ["text", "gif"]
    normalize_restrictions(items)
    assert items == ["text", "gif"]

    given = {"readOnly": 1}
    client, _ = make_client({"ok": True})
    client.update_room_settings("room_1", given)
    assert given == {"readOnly": 1}


def test_room_actions_omits_empty_types():
    client, session = make_client({"data": {"actions": []}})
    client.room_actions("room_1")
    url = session.last_call["url"]
    assert "types=" not in url
    assert "v=2" in url


def test_purge_reason_is_url_encoded():
    client, session = make_client({"ok": True})
    client.purge_member_messages("room_1", "u1", ban=False, reason="a b&c")
    url = session.last_call["url"]
    assert "reason=a" in url
    assert "&c" not in url
    assert "%26c" in url


def test_room_role_member_without_a_role_returns_none():
    client, _ = make_client({"members": [{"userId": "u9"}]})
    assert client.room_role("room_1", "u9") is None


def test_update_admin_permissions_accepts_an_empty_dict():
    client, session = make_client({"ok": True})
    client.update_admin_permissions("room_1", "u1", {})
    assert body_of(session.last_call) == {"permissions": {}}


def test_duration_rejects_non_finite_numbers():
    for value in (float("inf"), float("-inf"), float("nan")):
        with pytest.raises(ValueError):
            duration_seconds(value)


# -- live-validated shapes: /info, /init and paged member search ----------


def test_room_state_unwraps_init_and_room_init_keeps_the_envelope():
    client, session = make_client(
        {"room": {"roomId": "room_1", "myRole": "admin"}, "vc": {"active": 1}},
        {"room": {"roomId": "room_1", "myRole": "admin"}},
    )

    state = client.room_init("room_1", members_limit=5)
    assert state["vc"] == {"active": 1}
    assert client.room_state("room_1")["myRole"] == "admin"
    assert session.calls[0]["url"].endswith("/init?membersLimit=5")
    assert session.calls[1]["url"].endswith("/init?membersLimit=10")


def test_room_role_self_falls_back_to_the_init_member_page():
    client, session = make_client(
        {"room": {"members": [{"userId": "u1", "role": "admin"}]}}
    )
    assert client.room_role("room_1") == "admin"
    assert session.calls[0]["url"].endswith("/init?membersLimit=1")


def test_room_role_query_fallback_finds_a_member_beyond_the_first_page():
    client, session = make_client(
        {"members": [{"userId": "u2", "role": "member"}]},
        {"members": [{"userId": "u9", "role": "owner"}]},
    )

    assert client.room_role("room_1", "u9", query="Ali") == "owner"
    assert len(session.calls) == 2
    assert session.calls[0]["url"].endswith("/members/search?q=")
    assert session.calls[1]["url"].endswith("/members/search?q=Ali")


def test_room_role_query_fallback_skips_the_second_search_when_already_found():
    client, session = make_client({"members": [{"userId": "u9", "role": "admin"}]})
    assert client.room_role("room_1", "u9", query="Ali") == "admin"
    assert len(session.calls) == 1


def test_pinned_messages_reads_the_legacy_single_pin_and_empty_state():
    client, _ = make_client(
        {"room": {"pinnedMessage": {"_id": "m1"}}},
        {"room": {}},
    )
    assert client.pinned_messages("room_1") == [{"_id": "m1"}]
    assert client.pinned_messages("room_1") == []
