"""A small bot framework on top of the session client and realtime socket.

Example::

    from vasl import VaslBot

    bot = VaslBot(display_name="my_bot", password="...")

    @bot.command("ping", description="health check")
    def ping(ctx):
        ctx.reply("pong 🏓")

    @bot.command("echo")
    def echo(ctx):
        ctx.reply(" ".join(ctx.args))

    bot.run()

What the framework handles for you: re-login when a stored token is rejected at
startup, room membership before subscribing, re-subscribing after every
reconnect, ignoring its own messages, per-room send throttling, command
cooldowns and exception isolation for handlers.
"""

from __future__ import annotations

import inspect
import threading
import time
import traceback
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence

from .config import REALTIME_URL
from .errors import (
    AuthenticationError,
    PermissionDeniedError,
    ServerError,
    TransportError,
)
from .moderation import is_admin_role, is_owner_role
from .realtime import Realtime
from .session import SessionClient
from .utils import data_of, normalize_digits

__all__ = ["VaslBot", "Message", "Context", "Command"]

Handler = Callable[["Context"], Any]
Logger = Callable[..., Any]


@dataclass
class Message:
    """Normalised chat message from the ``new-message`` socket event."""

    raw: Dict[str, Any] = field(default_factory=dict)
    room_id: str = ""
    sender_id: str = ""
    content: str = ""
    message_type: str = "text"
    message_id: Optional[str] = None
    created_at: Optional[str] = None
    sender_name: Optional[str] = None
    # A reply carries the whole referenced message; song shares arrive either
    # as ``vaslId`` (legacy) or as a ``vaslShare`` record with the file inside.
    reply_to: Optional[Dict[str, Any]] = None
    vasl_id: Optional[str] = None
    vasl_share: Optional[Dict[str, Any]] = None
    file: Optional[Dict[str, Any]] = None

    @classmethod
    def from_socket(cls, payload: Any) -> "Message":
        if not isinstance(payload, dict):
            return cls(raw={})
        sender = (
            payload.get("sender") if isinstance(payload.get("sender"), dict) else {}
        )
        sender_id = (
            payload.get("userId")
            or payload.get("senderId")
            or sender.get("userId")
            or sender.get("_id")
            or sender.get("id")
            or ""
        )

        reply = payload.get("replyTo") or payload.get("reply_to")
        if isinstance(reply, str):
            reply_to: Optional[Dict[str, Any]] = {"messageId": reply}
        elif isinstance(reply, dict):
            reply_to = dict(reply)
        else:
            reply_to = None

        share = payload.get("vaslShare")
        if share is None:
            share = payload.get("vasl_share")
        vasl_id = payload.get("vaslId") or payload.get("vasl_id")
        vasl_share: Optional[Dict[str, Any]] = None
        if isinstance(share, str):
            vasl_id = vasl_id or share
        elif isinstance(share, dict):
            vasl_share = share
            vasl_id = vasl_id or (
                share.get("fileId")
                or share.get("_id")
                or share.get("id")
                or share.get("filename")
            )

        file = payload.get("file")
        return cls(
            raw=payload,
            room_id=str(payload.get("roomId") or payload.get("room") or ""),
            sender_id=str(sender_id),
            content=str(payload.get("content") or ""),
            message_type=str(payload.get("messageType") or "text"),
            message_id=str(payload.get("_id") or payload.get("id") or "") or None,
            created_at=payload.get("createdAt"),
            sender_name=sender.get("displayName") or payload.get("displayName"),
            reply_to=reply_to,
            vasl_id=str(vasl_id) if vasl_id else None,
            vasl_share=vasl_share,
            file=file if isinstance(file, dict) else None,
        )

    @property
    def is_text(self) -> bool:
        return self.message_type in ("", "text", "vasl")


@dataclass
class Command:
    name: str
    handler: Handler
    aliases: Sequence[str] = ()
    cooldown: Optional[float] = None
    description: str = ""
    #: Only room owners/admins may run this command. The role is looked up
    #: once per ``role_cache_ttl`` seconds and the check fails closed.
    admin_only: bool = False
    #: Only the room owner may run this command (admins are refused).
    owner_only: bool = False
    #: Optional short answer posted when the caller lacks the role. Silent
    #: when ``None`` (the usual choice for moderation commands).
    deny_message: Optional[str] = None

    def __post_init__(self) -> None:
        self.aliases = tuple(alias.lower() for alias in self.aliases)
        if self.owner_only:
            self.admin_only = True


@dataclass
class Context:
    """Everything a command handler needs."""

    bot: "VaslBot"
    message: Message
    command: str
    args: List[str]

    @property
    def room_id(self) -> str:
        return self.message.room_id

    @property
    def sender_id(self) -> str:
        return self.message.sender_id

    @property
    def text(self) -> str:
        return " ".join(self.args)

    @property
    def client(self) -> SessionClient:
        return self.bot.client

    @property
    def role(self) -> Optional[str]:
        """The *sender's* room role (cached; ``None`` if unknown)."""

        return self.bot.room_role(
            self.room_id, self.sender_id, name=self.message.sender_name
        )

    @property
    def is_admin(self) -> bool:
        return is_admin_role(self.role)

    def require_admin(self) -> str:
        """Return the role, or raise :class:`PermissionDeniedError`.

        Useful inside a handler whose command is *not* registered with
        ``admin_only`` but performs a privileged action only sometimes.
        """

        role = self.role
        if not is_admin_role(role):
            raise PermissionDeniedError(
                f"room {self.room_id!r} requires an admin "
                f"(current role: {role or 'unknown'})"
            )
        return role or "admin"

    # -- moderation sugar --------------------------------------------------

    def _moderate(self, method: str, *args: Any, **kwargs: Any) -> Any:
        if not self.room_id:
            raise ValueError("moderation needs a command that came from a room")
        action = getattr(self.client, method, None)
        if not callable(action):
            raise NotImplementedError(f"this client does not support {method}()")
        return action(self.room_id, *args, **kwargs)

    def kick(self, user_id: str) -> Any:
        return self._moderate("kick_user", user_id)

    def ban(self, user_id: str, reason: str = "") -> Any:
        return self._moderate("ban_user", user_id, reason)

    def unban(self, user_id: str) -> Any:
        return self._moderate("unban_user", user_id)

    def mute(self, user_id: str, duration: Any = None) -> Any:
        return self._moderate("mute_user", user_id, duration)

    def unmute(self, user_id: str) -> Any:
        return self._moderate("unmute_user", user_id)

    def restrict(self, user_id: str, restrictions: Any, duration: Any = None) -> Any:
        return self._moderate("restrict_user", user_id, restrictions, duration)

    def unrestrict(self, user_id: str) -> Any:
        return self._moderate("unrestrict_user", user_id)

    def promote(self, user_id: str, permissions: Any = None) -> Any:
        return self._moderate("promote_admin", user_id, permissions)

    def demote(self, user_id: str) -> Any:
        return self._moderate("demote_admin", user_id)

    def pin(self, message_id: str) -> Any:
        return self._moderate("pin_message", message_id)

    def unpin(self, message_id: Optional[str] = None) -> Any:
        return self._moderate("unpin_message", message_id)

    def reply(
        self,
        text: str,
        *,
        mention_reply: bool = False,
        ttl: Optional[float] = None,
        **kwargs: Any,
    ) -> Any:
        """Send ``text`` to the room the command came from.

        ``mention_reply`` threads the answer under the command message;
        ``ttl`` schedules the sent message for deletion after that many
        seconds (transient notices must not stay in the room forever).
        """

        if mention_reply and self.message.message_id:
            kwargs.setdefault("reply_to", self.message.message_id)
        ack = self.bot.send(self.room_id, text, **kwargs)
        if ttl is not None and ttl > 0:
            message_id = self.bot.message_id_from_ack(ack)
            if message_id:
                self.bot.schedule_delete(message_id, ttl)
        return ack


class VaslBot:
    """Command-driven chat bot for one Vasl account."""

    def __init__(
        self,
        token: Optional[str] = None,
        *,
        display_name: Optional[str] = None,
        password: Optional[str] = None,
        prefix: str = ".",
        rooms: Optional[Iterable[str]] = None,
        self_commands: bool = False,
        cooldown: float = 0.0,
        send_gap: float = 1.5,
        client: Optional[SessionClient] = None,
        realtime: Any = None,
        socket_url: str = REALTIME_URL,
        logger: Optional[Logger] = None,
        captcha_workers: int = 1,
        role_cache_ttl: float = 60.0,
    ) -> None:
        if not prefix:
            raise ValueError("prefix cannot be empty")
        self.prefix = prefix
        # ``rooms="auto"`` is a mode, not a room id: discover the account's
        # rooms at startup instead of iterating the letters of the string.
        rooms_auto = isinstance(rooms, str) and rooms.strip().lower() == "auto"
        self.auto_rooms = rooms_auto
        if rooms_auto:
            self.rooms = []
        elif isinstance(rooms, str):
            self.rooms = [rooms.strip()] if rooms.strip() else []
        else:
            self.rooms = [str(r) for r in (rooms or []) if str(r).strip()]
        self.self_commands = self_commands
        self.default_cooldown = max(0.0, float(cooldown))
        self.send_gap = send_gap
        self.socket_url = socket_url
        self.log: Logger = logger or (lambda *args, **kwargs: None)
        self.captcha_workers = captcha_workers

        self.display_name = display_name
        self.password = password
        self.client = client or SessionClient(
            token=token, captcha_workers=captcha_workers
        )
        self.realtime = realtime
        self.user_id: Optional[str] = self.client.user_id
        self._ready = False
        self._running = False

        self._commands: Dict[str, Command] = {}
        self._aliases: Dict[str, str] = {}
        self._message_hooks: List[Callable[[Message], Any]] = []
        self._event_handlers: Dict[str, List[Callable[..., Any]]] = {}
        self._cooldowns: Dict[tuple, float] = {}
        self._cooldown_lock = threading.Lock()
        self._timers: List[threading.Timer] = []
        # Room role lookups cost one HTTP request; caching them keeps an
        # admin-only command from hitting the API on every message. Only
        # successful lookups are cached, so a transient failure is retried.
        self.role_cache_ttl = max(0.0, float(role_cache_ttl))
        self._roles: Dict[str, tuple] = {}
        self._role_lock = threading.Lock()
        # Auth probing retries transient failures before giving up on startup.
        self.auth_retries = 3
        self.auth_backoff = 0.5

    # -- registration ------------------------------------------------------

    @property
    def commands(self) -> Dict[str, Command]:
        """Registered commands by name (for help output and introspection)."""

        return dict(self._commands)

    def add_command(
        self,
        name: str,
        handler: Handler,
        *,
        aliases: Iterable[str] = (),
        cooldown: Optional[float] = None,
        description: str = "",
        admin_only: bool = False,
        owner_only: bool = False,
        deny_message: Optional[str] = None,
    ) -> Command:
        command = Command(
            name=normalize_digits(name).lower(),
            handler=handler,
            aliases=tuple(normalize_digits(alias) for alias in aliases),
            cooldown=cooldown,
            description=description,
            admin_only=admin_only,
            owner_only=owner_only,
            deny_message=deny_message,
        )
        self._commands[command.name] = command
        for alias in command.aliases:
            self._aliases[alias] = command.name
        return command

    def command(
        self,
        name: Optional[Any] = None,
        handler: Optional[Handler] = None,
        *,
        aliases: Iterable[str] = (),
        cooldown: Optional[float] = None,
        description: str = "",
        admin_only: bool = False,
        owner_only: bool = False,
        deny_message: Optional[str] = None,
    ) -> Any:
        """Register a command handler, as a decorator or directly.

        All of these are valid::

            @bot.command
            def ping(ctx): ...

            @bot.command("play", aliases=("p",), cooldown=3)
            def play(ctx): ...

            bot.command("ping", lambda ctx: ctx.reply("pong"))
        """

        if callable(name):
            # ``@bot.command`` without parentheses must return the function,
            # not the Command wrapper, or the decorated name stops being
            # callable.
            callback = name
            self.add_command(callback.__name__, callback)
            return callback

        if handler is not None:
            self.add_command(
                name or handler.__name__,
                handler,
                aliases=aliases,
                cooldown=cooldown,
                description=description,
                admin_only=admin_only,
                owner_only=owner_only,
                deny_message=deny_message,
            )
            return handler

        def decorator(callback: Handler) -> Handler:
            self.add_command(
                name or callback.__name__,
                callback,
                aliases=aliases,
                cooldown=cooldown,
                description=description,
                admin_only=admin_only,
                owner_only=owner_only,
                deny_message=deny_message,
            )
            return callback

        return decorator

    def on_message(self, handler: Optional[Callable[[Message], Any]] = None) -> Any:
        """Decorator for a callback on every accepted message."""

        if handler is None:
            return lambda fn: self.on_message(fn)
        self._message_hooks.append(handler)
        return handler

    def event(self, name: str, handler: Optional[Callable[..., Any]] = None) -> Any:
        """Subscribe to a raw socket event (``typing``, ``vc:kicked``, ...)."""

        def register(fn: Callable[..., Any]) -> Callable[..., Any]:
            self._event_handlers.setdefault(name, []).append(fn)
            return fn

        if handler is None:
            return register
        return register(handler)

    # -- lifecycle ---------------------------------------------------------

    def _probe_auth_session(self) -> Any:
        """``auth_session`` with backoff on transient failures.

        A rejected token raises :class:`AuthenticationError` immediately (the
        caller falls back to a password login). Timeouts and 5xx are retried,
        because a flaky network is not evidence that the token died.
        """

        attempts = max(1, int(self.auth_retries))
        last: Optional[BaseException] = None
        for attempt in range(attempts):
            try:
                return self.client.auth_session()
            except AuthenticationError:
                raise
            except (TransportError, ServerError) as exc:
                last = exc
                if attempt + 1 >= attempts:
                    break
                delay = max(0.0, float(self.auth_backoff)) * (2**attempt)
                if delay:
                    time.sleep(delay)
                self.log(
                    f"[auth] session probe failed ({type(exc).__name__}) "
                    f"— retry {attempt + 2}/{attempts}"
                )
        assert last is not None
        raise last

    def _ensure_auth(self) -> None:
        if self.client.token:
            try:
                info = data_of(self._probe_auth_session())
                payload = info if isinstance(info, dict) else {}
                self.user_id = (
                    self.client.user_id
                    or payload.get("userId")
                    or (payload.get("user") or {}).get("userId")
                )
                self.log(f"[auth] token ok (user_id={self.user_id})")
                return
            except AuthenticationError:
                # Covers SessionExpiredError and a plain 401 alike: both mean
                # "this token is dead", so fall through to password login.
                self.log("[auth] session token rejected — trying password login")

        if not (self.display_name and self.password):
            raise AuthenticationError(
                "no usable credentials: pass token=, or display_name= and password="
            )
        payload = self.client.login(
            self.display_name,
            self.password,
            workers=self.captcha_workers,
        )
        data = data_of(payload)
        if isinstance(data, dict):
            user = data.get("user") if isinstance(data.get("user"), dict) else {}
            self.user_id = (
                self.client.user_id
                or data.get("userId")
                or user.get("userId")
                or user.get("id")
            )
        self.log(f"[auth] logged in as {self.display_name} (user_id={self.user_id})")

    def _build_realtime(self) -> Any:
        return Realtime(
            self.client.token or "",
            # A re-login replaces ``client.token``; the provider makes the
            # next reconnect present the fresh JWT automatically.
            token_provider=lambda: self.client.token or "",
            url=self.socket_url,
            send_gap=self.send_gap,
            logger=self.log,
        )

    def _resolve_room_id(self, value: str) -> str:
        text = str(value or "").strip()
        if not text or text.startswith("room_"):
            return text
        resolve = getattr(self.client, "resolve_room", None)
        if not callable(resolve):
            return text
        try:
            resolved = resolve(text)
        except Exception as exc:
            self.log(f"[room] resolve {text} failed: {exc}")
            return text
        if resolved:
            return str(resolved)
        self.log(f"[room] resolve {text} returned nothing")
        return text

    def _resolve_rooms(self) -> None:
        """Expand ``rooms="auto"`` and turn room slugs into ids."""

        resolved: List[str] = []
        if self.auto_rooms:
            fetch = getattr(self.client, "my_rooms", None)
            if callable(fetch):
                try:
                    for room in list(fetch() or []):
                        if isinstance(room, dict):
                            # The session API addresses rooms by ``roomId``
                            # (``room_...``); the Mongo ``_id`` answers 404.
                            # Keep ``_id`` only as a last-resort fallback.
                            room_id = (
                                room.get("roomId") or room.get("id") or room.get("_id")
                            )
                        else:
                            room_id = room
                        if room_id:
                            resolved.append(str(room_id))
                except Exception as exc:
                    self.log(f"[room] rooms='auto' discovery failed: {exc}")
            if not resolved:
                self.log("[room] rooms='auto' found nothing — listening to all rooms")
        for room_id in self.rooms:
            resolved.append(self._resolve_room_id(room_id))
        # Stable de-duplication: a room must be joined once, not per spelling.
        self.rooms = list(dict.fromkeys(item for item in resolved if item))

    # -- roles and moderation ----------------------------------------------

    def room_role(
        self,
        room_id: str,
        user_id: Optional[str] = None,
        *,
        name: Optional[str] = None,
        refresh: bool = False,
    ) -> Optional[str]:
        """Role of ``user_id`` (default: the bot) in a room, cached per member.

        The cache key is ``(room, user)``: caching by room alone would let one
        member's role answer the permission check for everybody else.
        A failed lookup returns ``None`` instead of raising; ``admin_only``
        commands treat that as "deny" (fail closed).
        """

        fetch = getattr(self.client, "room_role", None)
        if not callable(fetch):
            return None
        room = str(room_id or "").strip()
        target = (
            str(user_id).strip()
            if user_id is not None
            else (str(self.user_id) if self.user_id else "")
        )
        if not room or not target:
            return None

        key = (room, target)
        ttl = self.role_cache_ttl
        now = time.monotonic()
        if ttl > 0 and not refresh:
            with self._role_lock:
                cached = self._roles.get(key)
            if cached is not None:
                role, seen = cached
                if now - seen < ttl:
                    return role
        try:
            # ``name`` lets the member search find a sender outside the first
            # page in a large room. Older/duck-typed clients that only accept
            # (room, user) still work.
            try:
                role = fetch(room, target, query=name)
            except TypeError:
                role = fetch(room, target)
        except Exception as exc:
            self.log(f"[mod] role lookup for {target} in {room} failed: {exc}")
            return None
        value = str(role).strip().lower() if role else None
        if value and ttl > 0:
            with self._role_lock:
                if len(self._roles) >= 256 and key not in self._roles:
                    cutoff = now - ttl
                    fresh = {
                        entry_key: entry
                        for entry_key, entry in self._roles.items()
                        if entry[1] >= cutoff
                    }
                    if len(fresh) >= 256:
                        # A long-lived bot in many rooms keeps every entry
                        # fresh, so the TTL cutoff alone never shrinks the
                        # table. Keep room for the entry being added now:
                        # equal timestamps (coarse platform clocks) must not
                        # evict the role that was just fetched.
                        fresh = dict(
                            sorted(
                                fresh.items(),
                                key=lambda item: item[1][1],
                                reverse=True,
                            )[:255]
                        )
                    self._roles = fresh
                self._roles[key] = (value, now)
        return value

    def is_admin(self, room_id: str, user_id: Optional[str] = None) -> bool:
        """Whether ``user_id`` (default: the bot) may moderate ``room_id``."""

        return is_admin_role(self.room_role(room_id, user_id))

    def is_owner(self, room_id: str, user_id: Optional[str] = None) -> bool:
        return is_owner_role(self.room_role(room_id, user_id))

    def start(self, *, block: bool = True, timeout: float = 20.0) -> "VaslBot":
        """Authenticate, join configured rooms and start handling events."""

        if self._running:
            return self
        self._ensure_auth()
        if not self.client.token:
            raise AuthenticationError("authentication produced no token")

        if self.realtime is None:
            self.realtime = self._build_realtime()

        self._resolve_rooms()
        self.realtime.on("new-message")(self._handle_socket_message)
        for event, handlers in self._event_handlers.items():
            for handler in handlers:
                self.realtime.on(event)(handler)
        on_ready = getattr(self.realtime, "on_ready", None)
        if callable(on_ready):
            on_ready()(self._handle_ready)

        for room_id in self.rooms:
            self._ensure_membership(room_id)

        connect = self.realtime.connect
        try:
            parameters = inspect.signature(connect).parameters
        except (TypeError, ValueError):  # pragma: no cover - exotic callables
            parameters = {}
        accepts_timeout = "timeout" in parameters or any(
            parameter.kind is inspect.Parameter.VAR_KEYWORD
            for parameter in parameters.values()
        )
        if accepts_timeout:
            connect(timeout=timeout)
        else:
            connect()
        self._running = True
        self._handle_ready()

        if block:
            self.realtime.run_forever()
        return self

    def run(self) -> "VaslBot":
        """Alias for ``start(block=True)``."""

        return self.start(block=True)

    def stop(self) -> None:
        if self.realtime is not None:
            close = getattr(self.realtime, "close", None)
            if callable(close):
                close()
        # socket.io shutdown is terminal: start() always builds a fresh
        # connection, so a later restart cannot reuse a dead client.
        self.realtime = None
        self._running = False
        self._ready = False
        # A restart may be a different account or a room whose admins
        # changed; a stale role must not survive the boundary.
        with self._role_lock:
            self._roles.clear()

    def __enter__(self) -> "VaslBot":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.stop()

    # -- runtime -----------------------------------------------------------

    def _ensure_membership(self, room_id: str) -> None:
        try:
            self.client.join_room(room_id)
        except Exception as exc:
            self.log(f"[room] join {room_id} failed (already a member?): {exc}")

    def _subscribe_rooms(self) -> None:
        """Subscribe to configured rooms, retrying any that are still missing.

        Runs from the socket's ready hook (which can fire while the namespace
        is still completing) and again after ``connect()`` returns, so a
        subscription attempted too early is not lost forever.
        """

        if self.realtime is None:
            return
        subscribed = set(getattr(self.realtime, "rooms", set()) or set())
        for room_id in self.rooms:
            if room_id in subscribed:
                continue
            try:
                self.realtime.subscribe(room_id)
            except Exception as exc:
                self.log(f"[room] subscribe {room_id} failed: {exc}")

    def _handle_ready(self) -> None:
        self._subscribe_rooms()
        if self._ready:
            return
        self._ready = True
        self.log(
            "[bot] ready"
            + (f" — rooms: {', '.join(self.rooms)}" if self.rooms else " — all rooms")
        )

    def send(self, room_id: str, text: str, **kwargs: Any) -> Any:
        """Send a message to a room through the realtime socket."""

        if self.realtime is None:
            raise RuntimeError("bot is not connected")
        if len(text) > 4000:
            raise ValueError("message is longer than 4000 characters")
        ack = self.realtime.send_message(room_id, text, **kwargs)
        if isinstance(ack, dict) and ack.get("ok") is False:
            self.log(f"[chat] send rejected: {ack}")
        return ack

    def _handle_socket_message(self, payload: Any) -> None:
        message = Message.from_socket(payload)
        if not message.room_id:
            return
        if self.rooms and message.room_id not in self.rooms:
            return
        if (
            self.user_id
            and message.sender_id == str(self.user_id)
            and not self.self_commands
        ):
            return

        for hook in list(self._message_hooks):
            try:
                hook(message)
            except Exception:
                self.log("[bot] on_message handler failed:\n" + traceback.format_exc())

        self._dispatch_command(message)

    def _dispatch_command(self, message: Message) -> None:
        if not message.is_text:
            return
        text = message.content.strip()
        if not text.startswith(self.prefix):
            return
        # Persian/Arabic digits are normalised, and the name is split on any
        # whitespace so a command followed by a newline still dispatches.
        body = normalize_digits(text[len(self.prefix) :].strip())
        if not body:
            return
        parts = body.split(None, 1)
        name = parts[0].lower()
        rest = parts[1] if len(parts) > 1 else ""
        command = self._commands.get(name)
        if command is None:
            alias = self._aliases.get(name)
            if alias:
                command = self._commands.get(alias)
        if command is None:
            return

        # Permission gate: fail closed when the role cannot be established.
        # Checked before the cooldown so a stranger spamming an admin command
        # does not fill the cooldown table.
        if command.admin_only or command.owner_only:
            # The caller's role, never the bot's: a bot that happens to be an
            # admin must not turn every member into one.
            role = self.room_role(
                message.room_id, message.sender_id, name=message.sender_name
            )
            allowed = is_owner_role(role) if command.owner_only else is_admin_role(role)
            if not allowed:
                self.log(
                    f"[mod] denied {command.name!r} to {message.sender_id} "
                    f"in {message.room_id} (role={role!r})"
                )
                if command.deny_message:
                    try:
                        self.send(message.room_id, command.deny_message)
                    except Exception as exc:  # pragma: no cover - socket path
                        self.log(f"[mod] deny reply failed: {exc}")
                return

        cooldown = (
            self.default_cooldown if command.cooldown is None else command.cooldown
        )
        if cooldown > 0:
            key = (message.sender_id, command.name)
            now = time.monotonic()
            with self._cooldown_lock:
                # A missing key must never look like an expired entry: the
                # clock counts from an arbitrary origin (boot time), so a 0.0
                # default would swallow the first call on a fresh machine.
                seen = self._cooldowns.get(key)
                if seen is not None and now - seen < cooldown:
                    return
                self._cooldowns[key] = now
                # Long-lived bots see unbounded (sender, command) keys; prune
                # expired entries instead of growing the dict forever.
                if len(self._cooldowns) > 1024:
                    cutoff = now - max(300.0, float(cooldown))
                    self._cooldowns = {
                        entry: seen
                        for entry, seen in self._cooldowns.items()
                        if seen >= cutoff
                    }

        args = rest.split() if rest else []
        ctx = Context(bot=self, message=message, command=command.name, args=args)
        try:
            command.handler(ctx)
        except Exception:
            self.log(
                f"[bot] command {command.name!r} failed:\n" + traceback.format_exc()
            )

    # -- transient messages ------------------------------------------------

    @staticmethod
    def message_id_from_ack(ack: Any) -> Optional[str]:
        """Pull the created message id out of a socket ACK."""

        if not isinstance(ack, dict):
            return None
        for container in (ack.get("data"), ack.get("message"), ack):
            if isinstance(container, dict):
                for key in ("_id", "id", "messageId"):
                    value = container.get(key)
                    if value:
                        return str(value)
        return None

    def schedule_delete(self, message_id: str, ttl: float) -> Optional[threading.Timer]:
        """Delete a message after ``ttl`` seconds (daemon timer, never blocks)."""

        try:
            delay = float(ttl)
        except (TypeError, ValueError):
            return None
        if not message_id or delay <= 0:
            return None
        timer = threading.Timer(delay, self._delete_message, args=(str(message_id),))
        timer.daemon = True
        self._timers = [entry for entry in self._timers if entry.is_alive()]
        self._timers.append(timer)
        timer.start()
        return timer

    def _delete_message(self, message_id: str) -> None:
        delete = getattr(self.client, "delete_message", None)
        if not callable(delete):
            return
        try:
            delete(message_id)
        except Exception as exc:  # pragma: no cover - best-effort cleanup
            self.log(f"[chat] delete {message_id} failed: {exc}")

    def __repr__(self) -> str:  # pragma: no cover - cosmetic
        return (
            f"VaslBot(user_id={self.user_id!r}, prefix={self.prefix!r}, "
            f"commands={sorted(self._commands)})"
        )
