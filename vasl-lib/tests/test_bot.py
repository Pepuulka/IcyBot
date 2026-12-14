import time

import pytest
from conftest import FakeClient, FakeRealtime

from vasl.bot import Message, VaslBot
from vasl.errors import AuthenticationError, TransportError


def make_bot(**kwargs):
    client = FakeClient()
    realtime = FakeRealtime(user_id="42")
    bot = VaslBot(
        client=client,
        realtime=realtime,
        rooms=kwargs.pop("rooms", ["r1"]),
        **kwargs,
    )
    return bot, client, realtime


def test_start_joins_and_subscribes_configured_rooms():
    bot, client, realtime = make_bot()
    bot.start(block=False)

    assert client.joined == ["r1"]
    assert realtime.subscribed == ["r1"]
    assert realtime.connected is True

    bot.stop()
    assert realtime.connected is False
    assert bot.realtime is None, "a stopped bot must not reuse a dead socket"


def test_command_routing_and_reply():
    bot, client, realtime = make_bot()
    seen = []

    @bot.command("echo")
    def echo(ctx):
        seen.append((ctx.command, ctx.args, ctx.text))
        ctx.reply("pong")

    bot.start(block=False)
    realtime.emit(
        "new-message",
        {
            "roomId": "r1",
            "userId": "7",
            "content": ".echo hello world",
            "messageType": "text",
        },
    )

    assert seen == [("echo", ["hello", "world"], "hello world")]
    assert realtime.sent == [{"room_id": "r1", "content": "pong"}]


def test_direct_command_registration_with_handler():
    bot, client, realtime = make_bot()
    calls = []
    bot.command("ping", lambda ctx: calls.append(ctx.command))
    bot.start(block=False)

    realtime.emit("new-message", {"roomId": "r1", "userId": "7", "content": ".ping"})
    assert calls == ["ping"]


def test_aliases_and_bare_decorator():
    bot, client, realtime = make_bot()
    calls = []

    @bot.command(aliases=("p",))
    def ping(ctx):
        calls.append(ctx.command)

    bot.start(block=False)
    realtime.emit("new-message", {"roomId": "r1", "userId": "7", "content": ".p"})
    assert calls == ["ping"]


def test_own_messages_are_ignored_unless_enabled():
    bot, client, realtime = make_bot()
    calls = []

    @bot.command("ping")
    def ping(ctx):
        calls.append(1)

    bot.start(block=False)
    realtime.emit("new-message", {"roomId": "r1", "userId": "42", "content": ".ping"})
    assert calls == []

    bot.self_commands = True
    realtime.emit("new-message", {"roomId": "r1", "userId": "42", "content": ".ping"})
    assert calls == [1]


def test_room_filter_blocks_other_rooms():
    bot, client, realtime = make_bot()
    calls = []

    @bot.command("ping")
    def ping(ctx):
        calls.append(1)

    bot.start(block=False)
    realtime.emit("new-message", {"roomId": "r2", "userId": "7", "content": ".ping"})
    assert calls == []


def test_cooldown_limits_repeated_calls():
    bot, client, realtime = make_bot()
    calls = []

    @bot.command("slow", cooldown=60)
    def slow(ctx):
        calls.append(1)

    bot.start(block=False)
    for _ in range(2):
        realtime.emit(
            "new-message", {"roomId": "r1", "userId": "7", "content": ".slow"}
        )
    assert calls == [1]


def test_unknown_command_and_non_text_are_ignored():
    bot, client, realtime = make_bot()
    hooked = []
    bot.on_message(lambda message: hooked.append(message.content))
    bot.start(block=False)

    realtime.emit("new-message", {"roomId": "r1", "userId": "7", "content": ".nope"})
    realtime.emit(
        "new-message",
        {"roomId": "r1", "userId": "7", "content": ".nope", "messageType": "sticker"},
    )
    # Both reach the on_message hook, but neither reaches a command.
    assert hooked == [".nope", ".nope"]


def test_handler_exception_is_isolated():
    bot, client, realtime = make_bot()
    calls = []

    @bot.command("boom")
    def boom(ctx):
        raise RuntimeError("nope")

    @bot.command("ok")
    def ok(ctx):
        calls.append(1)

    bot.start(block=False)
    realtime.emit("new-message", {"roomId": "r1", "userId": "7", "content": ".boom"})
    realtime.emit("new-message", {"roomId": "r1", "userId": "7", "content": ".ok"})
    assert calls == [1]


def test_subscription_retried_after_early_ready_failure():
    class FlakyRealtime(FakeRealtime):
        def __init__(self):
            super().__init__(user_id="42")
            self.fail_once = True

        def connect(self):
            self.connected = True
            # A real socket fires ready hooks while the namespace is still
            # completing, which is exactly when subscribe used to fail.
            for hook in self.ready_hooks:
                hook()
            return self

        def subscribe(self, room_id):
            if self.fail_once:
                self.fail_once = False
                raise RuntimeError("realtime socket is not connected")
            return super().subscribe(room_id)

    client = FakeClient()
    realtime = FlakyRealtime()
    bot = VaslBot(
        client=client, realtime=realtime, rooms=["r1"], logger=lambda *a, **k: None
    )
    bot.start(block=False)

    assert realtime.subscribed == ["r1"]


def test_message_normalisation():
    message = Message.from_socket(
        {
            "roomId": "r1",
            "sender": {"_id": "9", "displayName": "Ali"},
            "content": "hi",
            "messageType": "text",
            "_id": "m1",
        }
    )
    assert message.room_id == "r1"
    assert message.sender_id == "9"
    assert message.sender_name == "Ali"
    assert message.message_id == "m1"
    assert message.is_text


def test_password_login_when_token_is_missing():
    client = FakeClient(token=None)
    realtime = FakeRealtime()
    bot = VaslBot(
        display_name="user",
        password="pass",
        client=client,
        realtime=realtime,
        rooms=[],
    )
    bot.start(block=False)

    assert client.logged_in is True
    assert bot.client.token == "fresh-token"
    assert bot.user_id == "42"


# -- dispatch, auth resilience, room discovery and replies -----------------


def test_bare_command_decorator_returns_the_function():
    bot, client, realtime = make_bot()

    @bot.command
    def ping(ctx):
        return "pong"

    assert callable(ping)
    assert ping.__name__ == "ping"
    assert "ping" in bot.commands

    bot.start(block=False)
    realtime.emit("new-message", {"roomId": "r1", "userId": "7", "content": ".ping"})


def test_command_name_is_split_on_any_whitespace():
    bot, client, realtime = make_bot()
    seen = []

    @bot.command("echo")
    def echo(ctx):
        seen.append((ctx.command, ctx.args, ctx.text))

    bot.start(block=False)
    realtime.emit(
        "new-message",
        {"roomId": "r1", "userId": "7", "content": ".echo\nline1\nline2"},
    )

    assert seen == [("echo", ["line1", "line2"], "line1 line2")]


def test_persian_and_arabic_digits_are_normalised():
    bot, client, realtime = make_bot()
    seen = []

    @bot.command("پخش")
    def play(ctx):
        seen.append(ctx.args)

    bot.start(block=False)
    realtime.emit("new-message", {"roomId": "r1", "userId": "7", "content": ".پخش ۳"})
    realtime.emit("new-message", {"roomId": "r1", "userId": "7", "content": ".پخش ٢"})

    assert seen == [["3"], ["2"]]


def test_a_plain_401_falls_back_to_password_login():
    class ExpiringClient(FakeClient):
        def auth_session(self):
            self.auth_session_calls += 1
            raise AuthenticationError("401 unauthorized")

    client = ExpiringClient()
    realtime = FakeRealtime()
    bot = VaslBot(
        display_name="user",
        password="pass",
        client=client,
        realtime=realtime,
        rooms=[],
    )
    bot.start(block=False)

    assert client.logged_in is True
    assert bot.client.token == "fresh-token"


def test_transient_auth_probe_errors_are_retried_with_backoff():
    class FlakyClient(FakeClient):
        def __init__(self):
            super().__init__()
            self.failures = 2

        def auth_session(self):
            self.auth_session_calls += 1
            if self.failures:
                self.failures -= 1
                raise TransportError("network blip")
            return {"ok": True, "userId": "42"}

    client = FlakyClient()
    bot = VaslBot(client=client, realtime=FakeRealtime(), rooms=[])
    bot.auth_backoff = 0
    bot.start(block=False)

    assert client.auth_session_calls == 3
    assert client.logged_in is False


def test_exhausted_transient_auth_errors_abort_startup():
    class DownClient(FakeClient):
        def auth_session(self):
            self.auth_session_calls += 1
            raise TransportError("still down")

    client = DownClient()
    bot = VaslBot(client=client, realtime=FakeRealtime(), rooms=[])
    bot.auth_backoff = 0
    bot.auth_retries = 2

    with pytest.raises(TransportError):
        bot.start(block=False)

    assert client.auth_session_calls == 2


def test_rooms_auto_discovers_and_joins_every_room():
    class RoomsClient(FakeClient):
        def my_rooms(self, **params):
            return [
                # The session API addresses rooms by ``roomId``; the Mongo
                # ``_id`` must not win, and a room without roomId still works.
                {"_id": "mongo_a", "roomId": "room_a"},
                {"_id": "room_b"},
            ]

    realtime = FakeRealtime()
    bot = VaslBot(client=RoomsClient(), realtime=realtime, rooms="auto")
    bot.start(block=False)

    assert bot.rooms == ["room_a", "room_b"]
    assert bot.client.joined == ["room_a", "room_b"]
    assert realtime.subscribed == ["room_a", "room_b"]


def test_room_slug_is_resolved_before_joining():
    class SlugClient(FakeClient):
        def resolve_room(self, slug):
            return {"music-lovers": "room_m"}.get(slug)

    realtime = FakeRealtime()
    bot = VaslBot(client=SlugClient(), realtime=realtime, rooms=["music-lovers"])
    bot.start(block=False)

    assert bot.rooms == ["room_m"]
    assert realtime.subscribed == ["room_m"]


def test_reply_can_thread_and_auto_delete():
    class AckRealtime(FakeRealtime):
        def send_message(self, room_id, content, **kwargs):
            self.sent.append({"room_id": room_id, "content": content, **kwargs})
            return {"ok": True, "data": {"_id": "m9"}}

    client = FakeClient()
    realtime = AckRealtime(user_id="42")
    bot = VaslBot(client=client, realtime=realtime, rooms=["r1"])
    scheduled = []
    bot.schedule_delete = lambda message_id, ttl: scheduled.append((message_id, ttl))

    @bot.command("hi")
    def hi(ctx):
        ctx.reply("hello", mention_reply=True, ttl=30)

    bot.start(block=False)
    realtime.emit(
        "new-message",
        {"roomId": "r1", "userId": "7", "content": ".hi", "_id": "m1"},
    )

    assert realtime.sent[0]["reply_to"] == "m1"
    assert scheduled == [("m9", 30)]


def test_scheduled_delete_removes_the_message_in_the_background():
    deleted = []

    class DeletingClient(FakeClient):
        def delete_message(self, message_id):
            deleted.append(message_id)
            return {"ok": True}

    bot = VaslBot(client=DeletingClient(), realtime=FakeRealtime(), rooms=[])
    timer = bot.schedule_delete("m1", 0.01)

    assert timer is not None
    timer.join(2)
    assert deleted == ["m1"]
    assert bot.schedule_delete(None, 5) is None
    assert bot.schedule_delete("m2", 0) is None


def test_reply_omits_reply_to_unless_asked():
    bot, client, realtime = make_bot()

    @bot.command("plain")
    def plain(ctx):
        ctx.reply("no thread")

    bot.start(block=False)
    realtime.emit(
        "new-message",
        {"roomId": "r1", "userId": "7", "content": ".plain", "_id": "m1"},
    )

    assert "reply_to" not in realtime.sent[0]


def test_extended_message_fields_are_extracted():
    message = Message.from_socket(
        {
            "roomId": "r1",
            "userId": "7",
            "content": "",
            "messageType": "vasl",
            "replyTo": {"messageId": "m0", "content": "old"},
            "vaslShare": {"fileId": "f1", "filename": "a.mp3"},
            "file": {"filename": "/uploads/a.mp3"},
        }
    )

    assert message.reply_to == {"messageId": "m0", "content": "old"}
    assert message.vasl_id == "f1"
    assert message.vasl_share["filename"] == "a.mp3"
    assert message.file["filename"] == "/uploads/a.mp3"

    legacy = Message.from_socket({"roomId": "r1", "vaslId": "v1"})
    assert legacy.vasl_id == "v1"

    string_share = Message.from_socket({"roomId": "r1", "vaslShare": "v2"})
    assert string_share.vasl_id == "v2"
    assert string_share.vasl_share is None

    string_reply = Message.from_socket({"roomId": "r1", "replyTo": "m5"})
    assert string_reply.reply_to == {"messageId": "m5"}


def test_cooldown_table_is_pruned_instead_of_growing_forever():
    bot, client, realtime = make_bot()
    calls = []

    @bot.command("slow", cooldown=60)
    def slow(ctx):
        calls.append(1)

    bot.start(block=False)
    # Expired entries carry a real timestamp; the monotonic clock has an
    # arbitrary origin, so "old" has to be relative to now, not 0.0.
    stale = time.monotonic() - 3600.0
    bot._cooldowns = {(f"user{i}", "slow"): stale for i in range(1100)}
    realtime.emit("new-message", {"roomId": "r1", "userId": "7", "content": ".slow"})

    assert calls == [1]
    assert len(bot._cooldowns) < 1100
    assert set(bot._cooldowns) == {("7", "slow")}


def test_start_passes_the_timeout_to_a_connect_that_accepts_it():
    seen = {}

    class TimeoutRealtime(FakeRealtime):
        def connect(self, *, timeout=None):
            seen["timeout"] = timeout
            return super().connect()

    bot = VaslBot(client=FakeClient(), realtime=TimeoutRealtime(), rooms=[])
    bot.start(block=False, timeout=12.5)

    assert seen["timeout"] == 12.5


# -- admin/moderation commands -------------------------------------------


class RoleClient(FakeClient):
    """FakeClient that also answers room-role lookups."""

    def __init__(self, roles=None, *, fail=False):
        super().__init__()
        self.roles = roles or {}
        self.fail = fail
        self.role_calls = []
        self.moderation_calls = []

    def room_role(self, room_id, user_id=None, *, query=None):
        self.role_calls.append((room_id, user_id))
        self.role_queries = getattr(self, "role_queries", [])
        self.role_queries.append(query)
        if self.fail:
            raise TransportError("role lookup down")
        if user_id is not None:
            specific = self.roles.get((room_id, str(user_id)))
            if specific is not None:
                return specific
        return self.roles.get(room_id)

    def kick_user(self, room_id, user_id):
        self.moderation_calls.append(("kick", room_id, user_id))
        return {"ok": True}

    def ban_user(self, room_id, user_id, reason=""):
        self.moderation_calls.append(("ban", room_id, user_id, reason))
        return {"ok": True}

    def mute_user(self, room_id, user_id, duration=None):
        self.moderation_calls.append(("mute", room_id, user_id, duration))
        return {"ok": True}

    def promote_admin(self, room_id, user_id, permissions=None):
        self.moderation_calls.append(("promote", room_id, user_id, permissions))
        return {"ok": True}


def role_bot(roles, **kwargs):
    client = RoleClient(roles, fail=kwargs.pop("fail", False))
    realtime = FakeRealtime(user_id="42")
    bot = VaslBot(client=client, realtime=realtime, rooms=["r1"], **kwargs)
    return bot, client, realtime


def test_admin_only_command_runs_only_for_owner_and_admin():
    bot, client, realtime = role_bot({"r1": "member"}, role_cache_ttl=0)
    calls = []

    @bot.command("kick", admin_only=True)
    def kick(ctx):
        calls.append(1)

    assert bot.commands["kick"].admin_only is True
    bot.start(block=False)
    realtime.emit("new-message", {"roomId": "r1", "userId": "7", "content": ".kick"})
    assert calls == []

    client.roles["r1"] = "admin"
    realtime.emit("new-message", {"roomId": "r1", "userId": "7", "content": ".kick"})
    client.roles["r1"] = "owner"
    realtime.emit("new-message", {"roomId": "r1", "userId": "7", "content": ".kick"})
    assert calls == [1, 1]


def test_owner_only_command_refuses_an_admin():
    bot, client, realtime = role_bot({"r1": "admin"}, role_cache_ttl=0)
    calls = []

    @bot.command("transfer", owner_only=True)
    def transfer(ctx):
        calls.append(1)

    bot.start(block=False)
    realtime.emit(
        "new-message", {"roomId": "r1", "userId": "7", "content": ".transfer"}
    )
    assert calls == []

    client.roles["r1"] = "owner"
    realtime.emit(
        "new-message", {"roomId": "r1", "userId": "7", "content": ".transfer"}
    )
    assert calls == [1]


def test_denied_admin_command_can_answer_with_a_short_message():
    bot, client, realtime = role_bot({"r1": "member"})
    calls = []

    @bot.command("ban", admin_only=True, deny_message="اجازه نداری")
    def ban(ctx):
        calls.append(1)

    bot.start(block=False)
    realtime.emit("new-message", {"roomId": "r1", "userId": "7", "content": ".ban"})

    assert calls == []
    assert realtime.sent[-1]["content"] == "اجازه نداری"
    assert realtime.sent[-1]["room_id"] == "r1"


def test_role_lookup_is_cached_between_messages():
    bot, client, realtime = role_bot({"r1": "admin"})
    calls = []

    @bot.command("kick", admin_only=True)
    def kick(ctx):
        calls.append(1)

    bot.start(block=False)
    for _ in range(3):
        realtime.emit(
            "new-message", {"roomId": "r1", "userId": "7", "content": ".kick"}
        )

    assert calls == [1, 1, 1]
    assert len(client.role_calls) == 1


def test_failed_role_lookup_denies_privileged_commands_but_not_normal_ones():
    bot, client, realtime = role_bot({}, fail=True)
    privileged, normal = [], []

    @bot.command("ban", admin_only=True)
    def ban(ctx):
        privileged.append(1)

    @bot.command("ping")
    def ping(ctx):
        normal.append(1)

    bot.start(block=False)
    realtime.emit("new-message", {"roomId": "r1", "userId": "7", "content": ".ban"})
    realtime.emit("new-message", {"roomId": "r1", "userId": "7", "content": ".ping"})

    assert privileged == []
    assert normal == [1]


def test_context_moderation_sugar_delegates_with_the_room():
    bot, client, realtime = role_bot({"r1": "admin"})
    seen = []

    @bot.command("ban")
    def ban(ctx):
        ctx.ban(" 7 ", reason="spam")
        ctx.kick("8")
        ctx.mute("9", duration="10m")
        ctx.promote("10", {"pinMessages": True})
        seen.append(ctx.is_admin)

    bot.start(block=False)
    realtime.emit("new-message", {"roomId": "r1", "userId": "7", "content": ".ban"})

    assert seen == [True]
    assert client.moderation_calls == [
        ("ban", "r1", " 7 ", "spam"),
        ("kick", "r1", "8"),
        ("mute", "r1", "9", "10m"),
        ("promote", "r1", "10", {"pinMessages": True}),
    ]


def test_context_require_admin_raises_for_a_member():
    from vasl.bot import Context
    from vasl.errors import PermissionDeniedError

    bot, client, realtime = role_bot({"r1": "member"})
    ctx = Context(
        bot=bot,
        message=Message(room_id="r1", sender_id="7"),
        command="x",
        args=[],
    )

    assert ctx.role == "member"
    assert ctx.is_admin is False
    with pytest.raises(PermissionDeniedError):
        ctx.require_admin()


def test_context_moderation_outside_a_room_raises():
    from vasl.bot import Context

    bot, client, realtime = role_bot({})
    ctx = Context(bot=bot, message=Message(room_id=""), command="x", args=[])

    with pytest.raises(ValueError):
        ctx.ban("7")


def test_admin_only_command_is_refused_without_a_role_lookup_support():
    client = FakeClient()  # no room_role method at all
    realtime = FakeRealtime()
    bot = VaslBot(client=client, realtime=realtime, rooms=["r1"])
    calls = []

    @bot.command("kick", admin_only=True)
    def kick(ctx):
        calls.append(1)

    bot.start(block=False)
    realtime.emit("new-message", {"roomId": "r1", "userId": "7", "content": ".kick"})
    assert calls == []


# -- role checks in round 2: the sender, not the bot ---------------------


def test_admin_only_checks_the_sender_not_the_bot():
    bot, client, realtime = role_bot(
        {
            "r1": "member",  # the bot itself has no privilege
            ("r1", "7"): "admin",
            ("r1", "8"): "member",
        }
    )
    calls = []

    @bot.command("kick", admin_only=True)
    def kick(ctx):
        calls.append(ctx.sender_id)

    bot.start(block=False)
    realtime.emit("new-message", {"roomId": "r1", "userId": "8", "content": ".kick"})
    assert calls == [], "a member must not inherit the bot's own role"

    realtime.emit("new-message", {"roomId": "r1", "userId": "7", "content": ".kick"})
    assert calls == ["7"]


def test_a_bot_admin_does_not_make_members_admins():
    bot, client, realtime = role_bot({"r1": "admin", ("r1", "7"): "member"})
    calls = []

    @bot.command("ban", admin_only=True)
    def ban(ctx):
        calls.append(1)

    bot.start(block=False)
    realtime.emit("new-message", {"roomId": "r1", "userId": "7", "content": ".ban"})
    assert calls == []


def test_context_role_is_the_sender_and_the_bot_role_stays_separate():
    bot, client, realtime = role_bot({"r1": "member", ("r1", "7"): "owner"})
    seen = []

    @bot.command("who")
    def who(ctx):
        seen.append((ctx.role, ctx.is_admin, bot.room_role("r1")))

    bot.start(block=False)
    realtime.emit("new-message", {"roomId": "r1", "userId": "7", "content": ".who"})

    assert seen == [("owner", True, "member")]
    assert ("r1", "7") in client.role_calls
    assert ("r1", "42") in client.role_calls


def test_role_cache_is_per_member_not_per_room():
    bot, client, realtime = role_bot(
        {"r1": "member", ("r1", "7"): "admin", ("r1", "8"): "member"}
    )
    calls = []

    @bot.command("kick", admin_only=True)
    def kick(ctx):
        calls.append(ctx.sender_id)

    bot.start(block=False)
    realtime.emit("new-message", {"roomId": "r1", "userId": "7", "content": ".kick"})
    realtime.emit("new-message", {"roomId": "r1", "userId": "8", "content": ".kick"})
    realtime.emit("new-message", {"roomId": "r1", "userId": "7", "content": ".kick"})

    assert calls == ["7", "7"]
    assert len(client.role_calls) == 2


def test_role_cache_keys_rooms_apart():
    bot, client, realtime = role_bot({"r1": "admin", "r2": "member"})
    bot.user_id = "42"

    assert bot.room_role("r1") == "admin"
    assert bot.room_role("r2") == "member"
    assert bot.room_role("r1") == "admin"
    assert client.role_calls == [("r1", "42"), ("r2", "42")]


def test_room_role_returns_none_without_any_identity():
    bot, client, realtime = role_bot({"r1": "admin"})
    bot.user_id = None

    assert bot.room_role("r1") is None
    assert client.role_calls == []


# -- round 3: cache hygiene and gating order ------------------------------


def test_role_cache_is_bounded_for_many_members():
    import time as clock

    bot, client, realtime = role_bot({"r1": "admin"})
    now = clock.monotonic()
    with bot._role_lock:
        bot._roles = {
            (f"room_{index}", f"u{index}"): ("member", now) for index in range(300)
        }

    assert bot.room_role("r1", "7") == "admin"
    assert len(bot._roles) == 256
    assert ("r1", "7") in bot._roles


def test_stop_clears_cached_roles():
    bot, client, realtime = role_bot({"r1": "admin"})
    bot.start(block=False)
    assert bot.room_role("r1", "7") == "admin"
    assert len(client.role_calls) == 1

    bot.stop()
    assert bot._roles == {}
    assert bot.room_role("r1", "7") == "admin"
    assert len(client.role_calls) == 2


def test_room_role_refresh_bypasses_the_cache():
    bot, client, realtime = role_bot({"r1": "member"})
    assert bot.room_role("r1", "7") == "member"

    client.roles[("r1", "7")] = "admin"
    assert bot.room_role("r1", "7") == "member"
    assert bot.room_role("r1", "7", refresh=True) == "admin"
    assert len(client.role_calls) == 2


def test_zero_role_ttl_disables_caching():
    bot, client, realtime = role_bot({"r1": "admin"}, role_cache_ttl=0)
    for _ in range(3):
        assert bot.room_role("r1", "7") == "admin"
    assert len(client.role_calls) == 3
    assert bot._roles == {}


def test_denied_attempt_does_not_consume_the_cooldown():
    bot, client, realtime = role_bot({"r1": "member"}, role_cache_ttl=0)
    calls = []

    @bot.command("kick", admin_only=True, cooldown=60)
    def kick(ctx):
        calls.append(1)

    bot.start(block=False)
    realtime.emit("new-message", {"roomId": "r1", "userId": "7", "content": ".kick"})
    assert calls == []

    client.roles[("r1", "7")] = "admin"
    realtime.emit("new-message", {"roomId": "r1", "userId": "7", "content": ".kick"})
    assert calls == [1]


def test_unguarded_commands_never_look_up_a_role():
    bot, client, realtime = role_bot({"r1": "admin"})
    calls = []

    @bot.command("ping")
    def ping(ctx):
        calls.append(1)

    bot.start(block=False)
    realtime.emit("new-message", {"roomId": "r1", "userId": "7", "content": ".ping"})
    assert calls == [1]
    assert client.role_calls == []


def test_context_role_without_a_sender_is_none():
    from vasl.bot import Context

    bot, client, realtime = role_bot({"r1": "admin"})
    ctx = Context(bot=bot, message=Message(room_id="r1"), command="x", args=[])

    assert ctx.role is None
    assert ctx.is_admin is False
    assert client.role_calls == []


def test_role_lookup_passes_the_sender_name_for_paged_member_search():
    bot, client, realtime = role_bot({"r1": "member", ("r1", "7"): "admin"})
    calls = []

    @bot.command("kick", admin_only=True)
    def kick(ctx):
        calls.append(1)

    bot.start(block=False)
    realtime.emit(
        "new-message",
        {
            "roomId": "r1",
            "sender": {"userId": "7", "displayName": "Ali"},
            "content": ".kick",
        },
    )

    assert calls == [1]
    assert client.role_queries == ["Ali"]
