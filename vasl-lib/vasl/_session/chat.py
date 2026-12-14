"""Messages, reactions, polls, games and scheduled messages."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Optional
from uuid import uuid4

from ..signing import quote_segment
from ..uploads import read_source
from ..utils import clean_params, data_of
from .common import _form_fields, _ids, _read_blob


class ChatMixin:
    def send_message(
        self,
        room_id: str,
        content: str = "",
        *,
        client_message_id: Optional[str] = None,
        **fields: Any,
    ) -> Any:
        """Send a chat message (``POST /chat/messages``).

        The app sends ``{content, roomId}`` plus optional ``replyTo``,
        ``tempId``, ``poll`` or ``location``-style fields, so ``fields``
        reaches the body unchanged. A ``clientMessageId`` is always present:
        the explicit value, a field supplied by the caller, or a fresh UUID.
        """

        body: Dict[str, Any] = {"content": content, "roomId": str(room_id)}
        body.update(fields)
        body["clientMessageId"] = (
            client_message_id or body.get("clientMessageId") or str(uuid4())
        )
        return data_of(self.transport.post("/chat/messages", json_body=body))

    def _send_multipart(
        self,
        path: str,
        payload: Any,
        *,
        filename: Optional[str],
        mime_type: Optional[str],
        fields: Dict[str, Any],
    ) -> Any:
        """POST one file plus its form fields; shared by the chat media routes."""

        data, name, detected = read_source(payload, filename)
        response = self.transport.request(
            "POST",
            path,
            data=_form_fields(fields),
            files={"file": (name, data, mime_type or detected)},
            timeout=120,
        )
        return data_of(response.json())

    def send_file(
        self,
        payload: Any,
        *,
        room_id: str,
        filename: Optional[str] = None,
        mime_type: Optional[str] = None,
        description: str = "",
        reply_to: Optional[Any] = None,
        width: Optional[int] = None,
        height: Optional[int] = None,
        spoiler: bool = False,
        silent: bool = False,
    ) -> Any:
        """Send an attachment (``POST /chat/send-file``, multipart).

        The file travels in the ``file`` field; width/height, spoiler and
        silent are optional. ``reply_to`` is JSON-encoded like the app's
        ``replyTo`` form field. Room avatars stay outside this helper.
        """

        body: Dict[str, Any] = {
            "roomId": str(room_id),
            "description": description,
            "replyTo": reply_to,
            "width": width,
            "height": height,
            "spoiler": spoiler,
            "silent": silent,
        }
        return self._send_multipart(
            "/chat/send-file",
            payload,
            filename=filename,
            mime_type=mime_type,
            fields=body,
        )

    def send_voice(
        self,
        payload: Any,
        *,
        room_id: str,
        filename: Optional[str] = None,
        mime_type: Optional[str] = None,
        description: str = "Voice message",
        duration: Optional[int] = None,
        reply_to: Optional[Any] = None,
        client_message_id: Optional[str] = None,
    ) -> Any:
        """Send a voice message (``POST /chat/send-voice``, multipart)."""

        # Only unnamed bytes need an invented name; a path keeps its extension.
        if filename is None and isinstance(payload, (bytes, bytearray)):
            filename = "voice-message.webm"
        # .webm is ambiguous (video by default), but this route is audio-only.
        if mime_type is None and str(filename or payload).lower().endswith(".webm"):
            mime_type = "audio/webm"
        body: Dict[str, Any] = {
            "roomId": str(room_id),
            "description": description,
            "duration": duration,
            "replyTo": reply_to,
            "clientMessageId": client_message_id or str(uuid4()),
        }
        return self._send_multipart(
            "/chat/send-voice",
            payload,
            filename=filename,
            mime_type=mime_type,
            fields=body,
        )

    def send_video_note(
        self,
        payload: Any,
        *,
        room_id: str,
        filename: Optional[str] = None,
        mime_type: Optional[str] = None,
        duration: Optional[int] = None,
        reply_to: Optional[Any] = None,
        client_message_id: Optional[str] = None,
    ) -> Any:
        """Send a round video note (``POST /chat/send-video-note``)."""

        if filename is None and isinstance(payload, (bytes, bytearray)):
            filename = "video-note.webm"
            mime_type = mime_type or "video/webm"
        body: Dict[str, Any] = {
            "roomId": str(room_id),
            "duration": duration,
            "replyTo": reply_to,
            "clientMessageId": client_message_id or str(uuid4()),
        }
        return self._send_multipart(
            "/chat/send-video-note",
            payload,
            filename=filename,
            mime_type=mime_type,
            fields=body,
        )

    def send_sticker(
        self, client_message_id: Optional[str] = None, **fields: Any
    ) -> Any:
        """Send a sticker (``POST /chat/send-sticker``).

        The app forwards the sticker payload and adds a ``clientMessageId``,
        preferring the caller's explicit value or the payload's
        ``clientMessageId``/``tempId`` before generating a UUID.
        """

        body: Dict[str, Any] = dict(fields)
        body["clientMessageId"] = str(
            client_message_id
            or body.get("clientMessageId")
            or body.get("tempId")
            or uuid4()
        )
        return data_of(self.transport.post("/chat/send-sticker", json_body=body))

    def edit_message(self, message_id: str, new_text: str) -> Any:
        """Edit a message body (same ``PUT /chat/messages`` the web app uses)."""

        return self.transport.request_json(
            "PUT",
            "/chat/messages",
            json_body={"messageId": str(message_id), "newText": str(new_text)},
        )

    def delete_message(self, message_id: str) -> Any:
        """Delete one chat message (bot cleanup, TTL notices)."""

        return self.transport.delete(f"/chat/messages/{quote_segment(message_id)}")

    def delete_message_for_me(self, message_ids: Any) -> Any:
        """Hide messages from this account only (they stay for everyone else)."""

        return self.transport.post(
            "/chat/messages/delete-for-me", json_body={"messageIds": _ids(message_ids)}
        )

    def forward_messages(
        self, message_ids: Any, target_room_id: str, **extra: Any
    ) -> Any:
        body = {"messageIds": _ids(message_ids), "targetRoomId": str(target_room_id)}
        body.update(extra)
        return self.transport.post("/chat/messages/forward", json_body=body)

    def react(self, message_id: str, emoji: str) -> Any:
        return self.transport.post(
            f"/chat/messages/{quote_segment(message_id)}/reactions",
            json_body={"emoji": str(emoji)},
        )

    def unreact(self, message_id: str) -> Any:
        """Remove your reaction with an **empty** body.

        The web client's ``removeReaction`` sends ``DELETE …/reactions`` with
        no payload at all, so no emoji is selected here: this clears your
        reaction on the message rather than one specific emoji.
        """

        return self.transport.delete(
            f"/chat/messages/{quote_segment(message_id)}/reactions"
        )

    def reactions(
        self,
        message_id: str,
        *,
        emoji: Optional[str] = None,
        cursor: Optional[str] = None,
        limit: int = 50,
    ) -> Any:
        """Reactors of a message (``GET …/reactions``, the app's defaults)."""

        return data_of(
            self.transport.get(
                f"/chat/messages/{quote_segment(message_id)}/reactions",
                params=clean_params({"emoji": emoji, "cursor": cursor, "limit": limit}),
            )
        )

    def seen_by(self, message_id: str, cursor: Optional[str] = None) -> Any:
        return data_of(
            self.transport.get(
                f"/chat/seen-by/{quote_segment(message_id)}",
                params=clean_params({"cursor": cursor}),
            )
        )

    def presign_chat_media(
        self,
        filename: str,
        mime_type: str,
        file_size: int,
        *,
        as_file: bool = False,
    ) -> Any:
        """Presign a chat attachment (``POST /chat/media/presign``)."""

        body: Dict[str, Any] = {
            "filename": filename,
            "mimeType": mime_type,
            "fileSize": int(file_size),
        }
        if as_file:
            body["asFile"] = True
        return data_of(self.transport.post("/chat/media/presign", json_body=body))

    def discover_rooms(self, query: Optional[str] = None) -> Any:
        """Search public rooms/channels (``GET /chat/discover``)."""

        return data_of(
            self.transport.get("/chat/discover", params=clean_params({"q": query}))
        )

    def recommended_rooms(self) -> Any:
        return data_of(self.transport.get("/chat/recommendations"))

    def global_top(self) -> Any:
        return data_of(self.transport.get("/chat/global-top"))

    def chat_profile(self) -> Any:
        """The chat-side profile (``GET /chat/profile``)."""

        return data_of(self.transport.get("/chat/profile"))

    def check_chat_display_name(self, name: str) -> Any:
        """Availability check for the chat display name."""

        return data_of(
            self.transport.get(f"/chat/profile/check-name/{quote_segment(name)}")
        )

    def common_rooms(
        self, user_id: str, cursor: Optional[str] = None, limit: int = 30
    ) -> Any:
        """Rooms shared with another account (``GET /chat/common-rooms/:id``)."""

        return data_of(
            self.transport.get(
                f"/chat/common-rooms/{quote_segment(user_id)}",
                params=clean_params({"limit": limit, "cursor": cursor}),
            )
        )

    def private_chat_summary(self, user_id: str) -> Any:
        """Shared media/links summary for the DM with ``user_id``."""

        return data_of(
            self.transport.get(
                f"/chat/private-with/{quote_segment(user_id)}/shared-summary"
            )
        )

    def search_chat_users(self, query: str) -> Any:
        """Account search used by the chat share/mention pickers."""

        return data_of(
            self.transport.get("/chat/users/search", params={"q": str(query)})
        )

    def chat_image_copy(self, url: str) -> bytes:
        """Download a chat attachment image (``file["url"]``) as raw bytes."""

        response = self.transport.request(
            "GET", "/chat/image-copy", params={"u": str(url)}, stream=True
        )
        return _read_blob(response)

    def notification_settings(self) -> Any:
        return data_of(self.transport.get("/chat/notifications/settings"))

    def general_online_users(self) -> Any:
        return data_of(self.transport.get("/chat/online-general-users"))

    def mark_messages_seen(self, message_ids: Any, room_id: str) -> Any:
        return data_of(
            self.transport.post(
                "/chat/messages/mark-seen",
                json_body={"messageIds": _ids(message_ids), "roomId": str(room_id)},
            )
        )

    def newer_messages(self, room_id: str, after_id: str, limit: int = 30) -> Any:
        """Messages after a known id (``GET …/newer``)."""

        return data_of(
            self.transport.get(
                f"/chat/messages/{quote_segment(room_id)}/newer",
                params={"afterId": str(after_id), "limit": limit},
            )
        )

    def messages_around(self, message_id: str, around_id: str, limit: int = 25) -> Any:
        """A window of messages around another message."""

        return data_of(
            self.transport.get(
                f"/chat/messages/{quote_segment(message_id)}/around/"
                f"{quote_segment(around_id)}",
                params={"limit": limit},
            )
        )

    def search_room_messages(
        self,
        room_id: str,
        query: str,
        *,
        sender: Optional[str] = None,
        mentions_me: bool = False,
        before: Optional[str] = None,
        since: Optional[str] = None,
        until: Optional[str] = None,
        resume: Optional[str] = None,
    ) -> Any:
        """Search inside one room with the app's filter names.

        ``sender`` is sent as ``from`` and ``mentions_me`` as
        ``mentions=me``, matching the web client's mapping.
        """

        return data_of(
            self.transport.get(
                f"/chat/messages/{quote_segment(room_id)}/search",
                params=clean_params(
                    {
                        "q": query,
                        "from": sender,
                        "mentions": "me" if mentions_me else None,
                        "before": before,
                        "since": since,
                        "until": until,
                        "resume": resume,
                    }
                ),
            )
        )

    def message_date_anchor(self, room_id: str, at: Any) -> Any:
        """Jump target for a date; ``at`` is an ISO string or datetime."""

        when = at.isoformat() if hasattr(at, "isoformat") else str(at)
        return data_of(
            self.transport.get(
                f"/chat/messages/{quote_segment(room_id)}/date-anchor",
                params={"at": when},
            )
        )

    def open_private_chat(self, user_id: str) -> Any:
        """Get or create the one-to-one room with ``user_id``."""

        return data_of(
            self.transport.post(
                "/chat/private-chat", json_body={"targetUserId": str(user_id)}
            )
        )

    def saved_messages_room(self) -> Any:
        """Get or create the personal saved-messages room (no body)."""

        return data_of(self.transport.post("/chat/saved-messages-room"))

    def set_chat_display_name(self, name: str) -> Any:
        """Set the display name shown in chat (a chat-specific route)."""

        return data_of(
            self.transport.post(
                "/chat/profile/display-name", json_body={"displayName": name}
            )
        )

    def delete_private_chat(self, room_id: str, delete_for_both: bool = False) -> Any:
        return self.transport.delete(
            f"/chat/private/{quote_segment(room_id)}",
            params={"deleteForBoth": bool(delete_for_both)},
        )

    def remove_attachment(self, message_id: str, url: str) -> Any:
        """Remove one album item from a message (``{url}``)."""

        return data_of(
            self.transport.post(
                f"/chat/messages/{quote_segment(message_id)}/attachments/remove",
                json_body={"url": url},
            )
        )

    def presign_chat_thumbnail(
        self, filename: str, mime_type: str, file_size: int
    ) -> Any:
        """Presign a chat media thumbnail (``filename/mimeType/fileSize``)."""

        return data_of(
            self.transport.post(
                "/chat/media/presign-thumbnail",
                json_body={
                    "filename": filename,
                    "mimeType": mime_type,
                    "fileSize": int(file_size),
                },
            )
        )

    def room_mentions(
        self, room_id: str, after: Optional[str] = None, limit: int = 100
    ) -> Any:
        return data_of(
            self.transport.get(
                f"/chat/rooms/{quote_segment(room_id)}/mentions",
                params=clean_params({"after": after, "limit": limit}),
            )
        )

    def check_mentions(self, room_id: str, message_ids: Any) -> Any:
        return data_of(
            self.transport.post(
                f"/chat/rooms/{quote_segment(room_id)}/mentions/check",
                json_body={"messageIds": _ids(message_ids)},
            )
        )

    def room_hidden_from(self, room_id: str) -> Any:
        return data_of(
            self.transport.get(f"/chat/rooms/{quote_segment(room_id)}/hidden-from")
        )

    def check_room_custom_id(self, room_id: str, value: str) -> Any:
        return data_of(
            self.transport.get(
                f"/chat/rooms/{quote_segment(room_id)}/custom-id-available",
                params={"value": value},
            )
        )

    def unread_rooms(self) -> Any:
        return data_of(self.transport.get("/chat/rooms/unread-only"))

    def rooms_with_unread(
        self,
        since: Optional[str] = None,
        full: bool = False,
        limit: Optional[int] = None,
        before: Optional[str] = None,
    ) -> Any:
        return data_of(
            self.transport.get(
                "/chat/rooms/with-unread",
                params=clean_params(
                    {
                        "since": since,
                        "full": "1" if full else None,
                        "limit": limit,
                        "before": before,
                    }
                ),
            )
        )

    def mark_rooms_read(
        self,
        room_ids: Any,
        scope: Optional[str] = None,
        folder_id: Optional[str] = None,
    ) -> Any:
        return data_of(
            self.transport.post(
                "/chat/rooms/mark-read",
                json_body=clean_params(
                    {
                        "roomIds": _ids(room_ids),
                        "scope": scope,
                        "folderId": folder_id,
                    }
                ),
            )
        )

    def create_room_check(self, **params: Any) -> Any:
        """Check a room name/id before creating it."""

        return data_of(
            self.transport.get("/chat/rooms/create-check", params=clean_params(params))
        )

    # -- stickers ----------------------------------------------------------

    def stickers(self, page: int = 1, limit: int = 20) -> Any:
        return data_of(
            self.transport.get("/chat/stickers", params={"page": page, "limit": limit})
        )

    def frequent_stickers(self) -> Any:
        return data_of(self.transport.get("/chat/stickers/frequent"))

    def popular_stickers(self, page: int = 1, limit: int = 20) -> Any:
        return data_of(
            self.transport.get(
                "/chat/stickers/popular", params={"page": page, "limit": limit}
            )
        )

    def search_stickers(self, query: str, page: int = 1, limit: int = 20) -> Any:
        return data_of(
            self.transport.get(
                "/chat/stickers/search",
                params={"q": query, "page": page, "limit": limit},
            )
        )

    def use_sticker(self, **fields: Any) -> Any:
        """Record a sticker use; ``fields`` is the app's payload unchanged."""

        return data_of(self.transport.post("/chat/stickers/use", json_body=fields))

    def save_sticker_url(self, url: str) -> Any:
        """Save a sticker from a URL (``{url}``)."""

        return data_of(
            self.transport.post("/chat/stickers/save-url", json_body={"url": url})
        )

    def save_gif(self, gif_id: str) -> Any:
        return data_of(
            self.transport.post("/chat/gifs/saved", json_body={"gifId": str(gif_id)})
        )

    def unsave_gif(self, gif_id: str) -> Any:
        return self.transport.delete(f"/chat/gifs/saved/{quote_segment(gif_id)}")

    def upload_gif(
        self,
        payload: Any,
        *,
        filename: Optional[str] = None,
        mime_type: Optional[str] = None,
    ) -> Any:
        """Upload a GIF (``POST /chat/gifs/upload``, multipart field ``file``)."""

        data, name, detected = read_source(payload, filename)
        response = self.transport.request(
            "POST",
            "/chat/gifs/upload",
            files={"file": (name, data, mime_type or detected)},
            timeout=120,
        )
        return data_of(response.json())

    def send_gif(
        self,
        room_id: str,
        gif_id: str,
        *,
        reply_to: Optional[Any] = None,
        temp_id: Optional[str] = None,
        caption: Optional[str] = None,
        client_message_id: Optional[str] = None,
    ) -> Any:
        """Send a GIF with the app's optional reply/caption fields."""

        body: Dict[str, Any] = {
            "roomId": str(room_id),
            "gifId": str(gif_id),
            "clientMessageId": str(client_message_id or temp_id or uuid4()),
        }
        if reply_to:
            body["replyTo"] = reply_to
        if temp_id:
            body["tempId"] = str(temp_id)
        if caption:
            body["caption"] = caption
        return data_of(self.transport.post("/chat/gifs/send", json_body=body))

    def report_gif(self, gif_id: str, reason: str, note: Optional[str] = None) -> Any:
        return data_of(
            self.transport.post(
                "/chat/gifs/report",
                json_body=clean_params(
                    {"gifId": str(gif_id), "reason": reason, "note": note}
                ),
            )
        )

    # -- gifs --------------------------------------------------------------

    def gif_status(self) -> Any:
        return data_of(self.transport.get("/chat/gifs/status"))

    def trending_gifs(self, pos: Optional[str] = None, limit: int = 24) -> Any:
        return data_of(
            self.transport.get(
                "/chat/gifs/trending",
                params=clean_params({"limit": limit, "pos": pos}),
            )
        )

    def search_gifs(
        self, query: str, pos: Optional[str] = None, limit: int = 24
    ) -> Any:
        return data_of(
            self.transport.get(
                "/chat/gifs/search",
                params=clean_params({"q": query, "limit": limit, "pos": pos}),
            )
        )

    def saved_gifs(self, offset: int = 0, limit: int = 100) -> Any:
        return data_of(
            self.transport.get(
                "/chat/gifs/saved",
                params=clean_params({"limit": limit, "offset": offset or None}),
            )
        )

    def vote_poll(self, message_id: str, options: Any) -> Any:
        """Vote on a poll message; ``options`` is the selected option value
        (or a list of values), sent in the app's ``{"options": [...]}`` body."""

        if isinstance(options, (str, int)):
            options = [options]
        return self.transport.post(
            f"/chat/polls/{quote_segment(message_id)}/vote",
            json_body={"options": list(options)},
        )

    def retract_poll_vote(self, message_id: str) -> Any:
        return self.transport.delete(f"/chat/polls/{quote_segment(message_id)}/vote")

    def close_poll(self, message_id: str) -> Any:
        return self.transport.post(f"/chat/polls/{quote_segment(message_id)}/close")

    def poll_states(self, message_ids: Any) -> Any:
        """Current tally for several poll messages in one request."""

        return data_of(
            self.transport.post(
                "/chat/polls/state", json_body={"messageIds": _ids(message_ids)}
            )
        )

    def poll_voters(
        self,
        message_id: str,
        option: Optional[str] = None,
        cursor: Optional[str] = None,
    ) -> Any:
        """Voters for a poll option.

        Anonymous polls answer ``403 POLL_ANONYMOUS`` (the default when a
        poll is created without ``anonymous: false``), so only non-anonymous
        polls expose their voters.
        """

        return data_of(
            self.transport.get(
                f"/chat/polls/{quote_segment(message_id)}/voters",
                params=clean_params({"option": option, "cursor": cursor}),
            )
        )

    # -- games (chess, xo, rps, connect4, memory) --------------------------

    def invite_game(self, room_id: str, game_type: str = "chess") -> Any:
        """Send a game invitation card into a room."""

        return data_of(
            self.transport.post(
                "/chat/games/invite",
                json_body={"roomId": str(room_id), "gameType": str(game_type)},
            )
        )

    def accept_game(self, message_id: str) -> Any:
        return data_of(
            self.transport.post(
                f"/chat/games/{quote_segment(message_id)}/accept", json_body={}
            )
        )

    def decline_game(self, message_id: str) -> Any:
        """Decline an invite as the invited opponent (empty object body).

        The challenger cannot decline: the API answers ``403`` asking them to
        delete the invite message instead (see :meth:`delete_message`).
        """

        return data_of(
            self.transport.post(
                f"/chat/games/{quote_segment(message_id)}/decline",
                json_body={},
            )
        )

    def game_move(self, message_id: str, move: Any) -> Any:
        """Play a move; ``move`` is the game-specific object the app sends.

        Shapes the app sends: xo ``{"cell": n}``, connect4 ``{"col": n}``,
        memory ``{"flip": n}`` (all zero-based), rps ``{"choice": id}`` and
        chess ``{"from": …, "to": …}`` with an optional ``promotion``. The
        REST call posts ``{"move": …}`` only (the message id is in the path);
        the socket payload carries ``messageId`` separately.
        """

        return data_of(
            self.transport.post(
                f"/chat/games/{quote_segment(message_id)}/move",
                json_body={"move": move},
            )
        )

    def resign_game(self, message_id: str) -> Any:
        """Resign a game; the REST fallback posts an empty object."""

        return data_of(
            self.transport.post(
                f"/chat/games/{quote_segment(message_id)}/resign",
                json_body={},
            )
        )

    def game(self, message_id: str) -> Any:
        """Current board/state for a game message."""

        return data_of(self.transport.get(f"/chat/games/{quote_segment(message_id)}"))

    # -- scheduled messages and posts --------------------------------------

    def schedule_message(
        self,
        room_id: str,
        *,
        send_at: Any,
        content: str = "",
        client_id: Optional[str] = None,
        reply_to: Optional[Any] = None,
        attachments: Optional[Any] = None,
        location: Optional[Any] = None,
        **extra: Any,
    ) -> Any:
        """Schedule a chat message (``POST /chat/scheduled``).

        The app sends ``{roomId, sendAt, clientId, content}`` plus optional
        ``replyTo``, ``attachments`` and ``location``. ``send_at`` is an ISO
        timestamp or a timezone-aware ``datetime`` (the app sends UTC);
        ``client_id`` defaults to a fresh UUID so a retried schedule is not
        created twice. ``extra`` accepts only fields newer than this SDK;
        passing a reserved key (``roomId``, ``sendAt``, …) raises ``TypeError``
        instead of silently overwriting the explicit arguments.
        """

        reserved = {
            "roomId",
            "sendAt",
            "clientId",
            "content",
            "replyTo",
            "attachments",
            "location",
        }
        clashing = reserved.intersection(extra)
        if clashing:
            names = ", ".join(sorted(clashing))
            raise TypeError(f"reserved schedule field(s) passed via extra: {names}")

        when = send_at.isoformat() if isinstance(send_at, datetime) else str(send_at)
        body: Dict[str, Any] = {
            "roomId": str(room_id),
            "sendAt": when,
            "clientId": client_id or str(uuid4()),
            "content": content,
        }
        if reply_to is not None:
            body["replyTo"] = reply_to
        if attachments is not None:
            body["attachments"] = list(attachments)
        if location is not None:
            body["location"] = location
        body.update(extra)
        return data_of(self.transport.post("/chat/scheduled", json_body=body))

    def scheduled_counts(self) -> Any:
        return data_of(self.transport.get("/chat/scheduled/counts"))

    def scheduled_in_room(self, room_id: str) -> Any:
        return data_of(
            self.transport.get(f"/chat/scheduled/room/{quote_segment(room_id)}")
        )

    def update_scheduled(self, scheduled_id: str, **fields: Any) -> Any:
        return data_of(
            self.transport.request_json(
                "PATCH",
                f"/chat/scheduled/{quote_segment(scheduled_id)}",
                json_body=fields,
            )
        )

    def send_scheduled_now(self, scheduled_id: str) -> Any:
        """Publish a scheduled message immediately (no request body)."""

        return self.transport.post(
            f"/chat/scheduled/{quote_segment(scheduled_id)}/send-now"
        )

    def delete_scheduled(self, scheduled_id: str) -> Any:
        return self.transport.delete(f"/chat/scheduled/{quote_segment(scheduled_id)}")

    def scheduled_files(self, **params: Any) -> Any:
        return data_of(
            self.transport.get("/files/scheduled", params=clean_params(params))
        )

    def update_scheduled_file(self, file_id: str, **fields: Any) -> Any:
        return data_of(
            self.transport.request_json(
                "PATCH", f"/files/scheduled/{quote_segment(file_id)}", json_body=fields
            )
        )

    def publish_scheduled_file(self, file_id: str) -> Any:
        return self.transport.post(
            f"/files/scheduled/{quote_segment(file_id)}/publish-now"
        )

    def delete_scheduled_file(self, file_id: str) -> Any:
        return self.transport.delete(f"/files/scheduled/{quote_segment(file_id)}")
