"""Socket.IO (engine.io v4) realtime client.

Vasl's chat runs over a socket.io connection authenticated with the session
JWT::

    io("https://ws.vasl.social", {
        transports: ["websocket"],
        auth: { token: "Bearer <jwt>" },
    })

Flow after connect:

1. ``emit("join-chat", {"userId": <my id>})``
2. ``emit("chat:room:messages-init", {"roomId": ...})`` — registers this
   connection for the room and returns recent messages in its ACK. Room
   subscriptions live on the connection, so they must be repeated after every
   reconnect (this class does that automatically).
3. ``emit("send-message", {"roomId", "messageType": "text", "content"})``

Incoming events of interest: ``new-message``, ``typing``, ``vc:*`` (voice) and
``rtc:*`` (WebRTC signalling). Voice itself (Opus/RTP) is out of scope.

Requires the optional dependency::

    pip install "vasl-sdk[realtime]"
"""

from __future__ import annotations

import threading
import time
from typing import Any, Callable, Dict, List, Optional, Set

from .config import REALTIME_URL, USER_AGENT
from .errors import RealtimeUnavailableError, TransportError
from .moderation import normalize_media_kind, normalize_media_policy
from .utils import inject_stereo_fmtp, jwt_claims

__all__ = ["Realtime"]

Handler = Callable[..., Any]
_INTERNAL_EVENTS = {"connect", "disconnect", "connect_error", "__disconnect"}


class Realtime:
    """Thin wrapper around ``socketio.Client`` with Vasl's chat semantics."""

    def __init__(
        self,
        token: Optional[str] = None,
        *,
        token_provider: Optional[Callable[[], Optional[str]]] = None,
        url: str = REALTIME_URL,
        connect_timeout: float = 20.0,
        send_gap: float = 1.5,
        logger: Optional[Callable[..., Any]] = None,
    ) -> None:
        try:
            import socketio  # type: ignore
        except ImportError as exc:  # pragma: no cover - depends on extras
            raise RealtimeUnavailableError(
                'realtime support needs python-socketio: pip install "vasl-sdk[realtime]"'
            ) from exc

        if not token and token_provider is None:
            raise ValueError("Realtime needs a session token")

        self.token = token or ""
        # Called before every (re)connect handshake, so a token refreshed by a
        # re-login is picked up by the next reconnection attempt instead of
        # replaying a dead one forever.
        self.token_provider = token_provider
        self.url = (url or REALTIME_URL).rstrip("/")
        self.send_gap = max(0.0, float(send_gap))
        self.connect_timeout = connect_timeout
        self.log = logger or (lambda *args, **kwargs: None)
        # Set when an ACK says the account is frozen/banned; callers can stop
        # burning quota instead of retrying into a wall.
        self.frozen = False

        self._sio = socketio.Client(
            reconnection=True,
            reconnection_delay=1,
            reconnection_delay_max=15,
            logger=False,
            engineio_logger=False,
        )
        self._handlers: Dict[str, List[Handler]] = {}
        self._ready_hooks: List[Handler] = []
        self._rooms: Set[str] = set()
        self._send_lock = threading.Lock()
        self._last_send = 0.0
        self._last_send_by_room: Dict[str, float] = {}
        self.ready = threading.Event()

        self._sio.on("connect", self._handle_connect)
        self._sio.on("disconnect", self._handle_disconnect)
        self._sio.on("connect_error", self._handle_connect_error)
        self._sio.on("*", self._dispatch)

    # -- identity ----------------------------------------------------------

    def _current_token(self) -> str:
        """Fresh token from the provider (when available), else the stored one."""

        if self.token_provider is not None:
            try:
                fresh = self.token_provider()
            except Exception as exc:  # pragma: no cover - user callback
                self.log(f"[realtime] token provider failed: {exc}")
                fresh = None
            if fresh:
                self.token = str(fresh)
        return self.token or ""

    def auth_payload(self) -> Dict[str, str]:
        """The socket.io ``auth`` dict, evaluated again on every reconnect."""

        token = self._current_token()
        return {"token": f"Bearer {token}"} if token else {}

    @property
    def user_id(self) -> Optional[str]:
        claims = jwt_claims(self._current_token())
        value = claims.get("id") or claims.get("userId") or claims.get("sub")
        return str(value) if value is not None else None

    @property
    def sid(self) -> Optional[str]:
        return getattr(self._sio, "sid", None)

    @property
    def connected(self) -> bool:
        return bool(getattr(self._sio, "connected", False))

    @property
    def rooms(self) -> Set[str]:
        return set(self._rooms)

    # -- handlers ----------------------------------------------------------

    def on(self, event: str) -> Callable[[Handler], Handler]:
        """Decorator: ``@rt.on("new-message")``."""

        def register(fn: Handler) -> Handler:
            self.add_handler(event, fn)
            return fn

        return register

    def add_handler(self, event: str, fn: Handler) -> None:
        self._handlers.setdefault(event, []).append(fn)

    def on_ready(self) -> Callable[[Handler], Handler]:
        """Decorator: run once after every (re)connect and room replay."""

        def register(fn: Handler) -> Handler:
            self._ready_hooks.append(fn)
            return fn

        return register

    def _dispatch(self, event: str, *args: Any) -> None:
        if event in _INTERNAL_EVENTS:
            return
        data: Any
        if len(args) == 0:
            data = None
        elif len(args) == 1:
            data = args[0]
        else:
            data = list(args)
        for handler in list(self._handlers.get(event, ())) + list(
            self._handlers.get("*", ())
        ):
            try:
                handler(data)
            except Exception as exc:  # pragma: no cover - user handler errors
                self.log(f"[realtime] handler for {event!r} failed: {exc}")

    # -- connection --------------------------------------------------------

    def connect(
        self, *, wait: bool = True, timeout: Optional[float] = None
    ) -> "Realtime":
        limit = timeout if timeout is not None else self.connect_timeout
        try:
            self._sio.connect(
                self.url,
                # A callable: python-socketio evaluates it on every namespace
                # (re)connect, so the newest token is always presented.
                auth=self.auth_payload,
                headers={"User-Agent": USER_AGENT},
                transports=["websocket"],
                wait_timeout=limit,
            )
        except Exception as exc:
            raise TransportError(
                f"realtime connect failed: {type(exc).__name__}: {exc}"
            ) from exc
        if wait and not self.wait_ready(limit):
            raise TransportError("timed out waiting for realtime ready")
        return self

    def wait_ready(self, timeout: Optional[float] = None) -> bool:
        return self.ready.wait(timeout if timeout is not None else self.connect_timeout)

    def _handle_connect(self) -> None:
        self.log(f"[realtime] connected ({self.sid})")
        try:
            payload = {"userId": self.user_id} if self.user_id else {}
            self._sio.emit("join-chat", payload)
        except Exception as exc:  # pragma: no cover - defensive
            self.log(f"[realtime] join-chat failed: {exc}")
        self._replay_rooms()
        self.ready.set()
        for hook in list(self._ready_hooks):
            try:
                hook()
            except Exception as exc:  # pragma: no cover
                self.log(f"[realtime] ready hook failed: {exc}")

    def _handle_disconnect(self, *args: Any) -> None:
        self.ready.clear()
        reason = args[0] if args else ""
        self.log(f"[realtime] disconnected: {reason}")

    def _handle_connect_error(self, data: Any = None) -> None:
        self.ready.clear()
        self.log(f"[realtime] connect_error: {data}")

    def _replay_rooms(self) -> None:
        for room_id in list(self._rooms):
            try:
                ack = self._call(
                    "chat:room:messages-init", {"roomId": room_id}, timeout=8
                )
            except Exception as exc:  # pragma: no cover - reconnect path
                self.log(f"[realtime] resubscribe {room_id} failed: {exc}")
                continue
            if isinstance(ack, dict) and ack.get("ok") is False:
                self.log(f"[realtime] resubscribe {room_id} rejected: {ack}")

    # -- chat --------------------------------------------------------------

    def subscribe(self, room_id: str, *, timeout: float = 8.0) -> Any:
        """Register this connection for a room's ``new-message`` events."""

        ack = self._call(
            "chat:room:messages-init", {"roomId": room_id}, timeout=timeout
        )
        if isinstance(ack, dict) and ack.get("ok") is not False:
            self._rooms.add(room_id)
        return ack

    def send_message(
        self,
        room_id: str,
        content: str,
        *,
        message_type: str = "text",
        timeout: float = 8.0,
        extra: Optional[Dict[str, Any]] = None,
        reply_to: Optional[Any] = None,
    ) -> Any:
        """Send one chat message and return the server ACK.

        ``reply_to`` accepts a message id or a ``{"messageId": ...}`` dict and
        is omitted entirely when ``None`` — the server stores a
        ``replyTo: null`` that later makes message edits fail with a 500.

        Sends are serialised with ``send_gap`` seconds between them *per room*:
        the server freezes accounts that burst, and a slow room must not delay
        a command answered in another room.
        """

        payload: Dict[str, Any] = {
            "roomId": room_id,
            "messageType": message_type,
            "content": content,
        }
        if reply_to is not None:
            if isinstance(reply_to, str):
                payload["replyTo"] = {"messageId": reply_to}
            else:
                payload["replyTo"] = dict(reply_to)
        if extra:
            payload.update(extra)
        with self._send_lock:
            last = self._last_send_by_room.get(room_id)
            # Only a room we already sent to can make us wait; the monotonic
            # clock starts at boot, so 0.0 is not a safe "never sent" marker.
            wait = 0.0 if last is None else last + self.send_gap - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            try:
                ack = self._call("send-message", payload, timeout=timeout)
            finally:
                now = time.monotonic()
                self._last_send = now
                self._last_send_by_room[room_id] = now
        self._note_ack(ack)
        return ack

    def _note_ack(self, ack: Any) -> None:
        """Log a rejected send and flag a frozen/banned account."""

        if not isinstance(ack, dict):
            return
        if ack.get("ok") is not False and not ack.get("error"):
            return
        detail = " ".join(
            str(ack.get(key) or "") for key in ("error", "message", "reason")
        ).strip()
        lowered = detail.lower()
        frozen = "فریز" in detail or any(
            word in lowered for word in ("frozen", "banned", "ban")
        )
        if frozen:
            self.frozen = True
            self.log(f"[realtime] account looks frozen/banned: {detail[:200]}")
        else:
            self.log(f"[realtime] send rejected: {detail[:200] or ack!r}")

    def typing(self, room_id: str, *, timeout: float = 4.0) -> Any:
        return self._call("typing", {"roomId": room_id}, timeout=timeout)

    # -- voice signalling --------------------------------------------------

    def vc_join(
        self,
        room_id: str,
        *,
        mic_muted: bool = False,
        timeout: float = 8.0,
    ) -> Any:
        """``vc:join`` — ACK carries ``self`` and ``existingParticipants``."""

        return self._call(
            "vc:join",
            {"roomId": room_id, "micMuted": bool(mic_muted)},
            timeout=timeout,
        )

    def vc_leave(self, room_id: str, *, timeout: float = 4.0) -> Any:
        return self._call("vc:leave", {"roomId": room_id}, timeout=timeout)

    def rtc_offer(
        self,
        room_id: str,
        to: Any,
        sdp: str,
        *,
        stereo: bool = True,
        timeout: float = 8.0,
    ) -> Any:
        """Send an SDP offer; Opus fmtp is stereo-patched by default."""

        body = inject_stereo_fmtp(sdp) if stereo else sdp
        return self._call(
            "rtc:offer",
            {"to": str(to), "roomId": room_id, "data": {"type": "offer", "sdp": body}},
            timeout=timeout,
        )

    def rtc_answer(
        self,
        room_id: str,
        to: Any,
        sdp: str,
        *,
        stereo: bool = True,
        timeout: float = 8.0,
    ) -> Any:
        body = inject_stereo_fmtp(sdp) if stereo else sdp
        return self._call(
            "rtc:answer",
            {
                "to": str(to),
                "roomId": room_id,
                "data": {"type": "answer", "sdp": body},
            },
            timeout=timeout,
        )

    def rtc_ice_candidate(
        self,
        room_id: str,
        to: Any,
        candidate: Any,
        *,
        timeout: float = 8.0,
    ) -> Any:
        """Send one ICE candidate (dict or any object with ``to_dict``)."""

        to_dict = getattr(candidate, "to_dict", None)
        data = to_dict() if callable(to_dict) else candidate
        return self._call(
            "rtc:ice-candidate",
            {"to": str(to), "roomId": room_id, "data": data},
            timeout=timeout,
        )

    # -- voice moderation --------------------------------------------------
    #
    # These are the moderator ACKs the in-app voice panel emits. The server
    # decides whether this account may moderate (owner/admin of the room); a
    # refusal comes back as ``{"ok": False, "reason": ...}``.

    @staticmethod
    def _room_target(room_id: Any) -> str:
        room = str(room_id or "").strip()
        if not room:
            raise ValueError("room_id cannot be empty")
        return room

    @classmethod
    def _moderation_target(cls, room_id: Any, user_id: Any) -> Any:
        room = cls._room_target(room_id)
        user = str(user_id or "").strip()
        if not user:
            raise ValueError("user_id cannot be empty")
        return room, user

    def vc_mod_mute(
        self,
        room_id: str,
        user_id: str,
        mute: bool = True,
        *,
        timeout: float = 8.0,
    ) -> Any:
        """Server-mute a voice participant (``vc:mod-mute``)."""

        room, target = self._moderation_target(room_id, user_id)
        return self._call(
            "vc:mod-mute",
            {"roomId": room, "targetUserId": target, "mute": bool(mute)},
            timeout=timeout,
        )

    def vc_mod_kick(self, room_id: str, user_id: str, *, timeout: float = 8.0) -> Any:
        """Remove a participant from the voice channel (they stay in chat)."""

        room, target = self._moderation_target(room_id, user_id)
        return self._call(
            "vc:mod-kick",
            {"roomId": room, "targetUserId": target},
            timeout=timeout,
        )

    def vc_mod_media_off(
        self,
        room_id: str,
        user_id: str,
        kind: str = "camera",
        *,
        timeout: float = 8.0,
    ) -> Any:
        """Force a participant's camera or screen share off (``camera``/``screen``)."""

        room, target = self._moderation_target(room_id, user_id)
        return self._call(
            "vc:mod-media-off",
            {
                "roomId": room,
                "targetUserId": target,
                "kind": normalize_media_kind(kind),
            },
            timeout=timeout,
        )

    def vc_mute_all(self, room_id: str, *, timeout: float = 8.0) -> Any:
        return self._call(
            "vc:mute-all", {"roomId": self._room_target(room_id)}, timeout=timeout
        )

    def vc_unmute_all(self, room_id: str, *, timeout: float = 8.0) -> Any:
        return self._call(
            "vc:unmute-all", {"roomId": self._room_target(room_id)}, timeout=timeout
        )

    def vc_set_mute_newcomers(
        self, room_id: str, on: bool = True, *, timeout: float = 8.0
    ) -> Any:
        """Join with the mic muted for everyone who enters later."""

        return self._call(
            "vc:set-mute-newcomers",
            {"roomId": self._room_target(room_id), "on": bool(on)},
            timeout=timeout,
        )

    def vc_set_media_policy(
        self,
        room_id: str,
        *,
        cam_policy: Optional[str] = None,
        scr_policy: Optional[str] = None,
        timeout: float = 8.0,
    ) -> Any:
        """Who may turn on camera/screen share: ``"everyone"`` or ``"admins"``."""

        camera = normalize_media_policy(cam_policy)
        screen = normalize_media_policy(scr_policy)
        if camera is None and screen is None:
            raise ValueError("pass cam_policy and/or scr_policy")
        payload: Dict[str, Any] = {"roomId": self._room_target(room_id)}
        if camera is not None:
            payload["camPolicy"] = camera
        if screen is not None:
            payload["scrPolicy"] = screen
        return self._call("vc:set-media-policy", payload, timeout=timeout)

    def _call(self, event: str, data: Any, *, timeout: float) -> Any:
        # During the namespace ``connect`` event ``sio.connected`` can still be
        # false even though the engine.io transport is fully connected, which
        # is exactly when join/room subscription calls must go out.
        engine_state = getattr(getattr(self._sio, "eio", None), "state", None)
        if not self.connected and engine_state != "connected":
            raise TransportError("realtime socket is not connected")
        try:
            return self._sio.call(event, data, timeout=timeout)
        except Exception as exc:
            raise TransportError(
                f"{event} failed: {type(exc).__name__}: {exc}"
            ) from exc

    # -- lifecycle ---------------------------------------------------------

    def run_forever(self) -> None:
        """Block until :meth:`close` (or Ctrl+C) is called."""

        if not self.connected:
            raise TransportError("realtime socket is not connected")
        self._sio.wait()

    def close(self) -> None:
        """Disconnect and stop any pending reconnection attempts.

        ``Client.disconnect()`` does nothing when the initial namespace
        connect failed, which would leave python-socketio's reconnection loop
        running; ``shutdown()`` aborts it.
        """

        self.ready.clear()
        shutdown = getattr(self._sio, "shutdown", None)
        if callable(shutdown):
            try:
                shutdown()
            except Exception:  # pragma: no cover - defensive
                pass
        engine = getattr(self._sio, "eio", None)
        if engine is not None and getattr(engine, "state", None) == "connected":
            try:
                engine.disconnect()
            except Exception:  # pragma: no cover - defensive
                pass

    def __enter__(self) -> "Realtime":
        return self.connect()

    def __exit__(self, *exc: Any) -> None:
        self.close()
