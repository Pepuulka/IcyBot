"""Owner/admin moderation: bans, restrictions, admins, pins and audit."""

from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional

from ..moderation import (
    MUTED_ALL,
    duration_seconds,
    normalize_permissions,
    normalize_restrictions,
)
from ..signing import quote_segment
from ..utils import clean_params, data_of, extract_items


class RoomAdminMixin:
    def kick_user(self, room_id: str, user_id: str) -> Any:
        """Remove a member from the room. The key here is ``targetUserId``."""

        return self.transport.post(
            self._room_path(room_id, "/kick"),
            json_body={"targetUserId": self._require_ref(user_id, "user_id")},
        )

    def ban_user(self, room_id: str, user_id: str, reason: str = "") -> Any:
        """Ban a member (they cannot rejoin until unbanned)."""

        return self.transport.post(
            self._room_path(room_id, "/ban"),
            json_body={
                "userId": self._require_ref(user_id, "user_id"),
                "reason": str(reason or ""),
            },
        )

    def unban_user(self, room_id: str, user_id: str) -> Any:
        return self.transport.delete(self._user_path(room_id, user_id, "/ban"))

    def banned_users(self, room_id: str) -> List[Any]:
        payload = self.transport.get(self._room_path(room_id, "/banned"))
        return extract_items(payload, "banned", "users")

    def restrict_user(
        self,
        room_id: str,
        user_id: str,
        restrictions: Any,
        duration: Any = None,
    ) -> Any:
        """Restrict specific content types, optionally for ``duration``.

        ``restrictions`` accepts the shapes :func:`vasl.moderation.
        normalize_restrictions` understands (dict, list, ``"text, images"``
        or ``True`` for a full mute). ``duration`` is omitted when permanent:
        the server distinguishes "missing" from an explicit zero.
        """

        body: Dict[str, Any] = {
            "restrictions": normalize_restrictions(restrictions),
        }
        seconds = duration_seconds(duration)
        if seconds is not None:
            body["durationSec"] = seconds
        return self.transport.post(
            self._user_path(room_id, user_id, "/restrict"), json_body=body
        )

    def unrestrict_user(self, room_id: str, user_id: str) -> Any:
        """Remove every restriction from a member (also lifts a mute)."""

        return self.transport.delete(self._user_path(room_id, user_id, "/restrict"))

    def restricted_users(self, room_id: str) -> List[Any]:
        payload = self.transport.get(self._room_path(room_id, "/restricted"))
        return extract_items(payload, "restricted", "users")

    def mute_user(self, room_id: str, user_id: str, duration: Any = None) -> Any:
        """Full mute (``mutedAll``) — the app's own mute button."""

        return self.restrict_user(
            room_id, user_id, {MUTED_ALL: True}, duration=duration
        )

    def unmute_user(self, room_id: str, user_id: str) -> Any:
        """Lift a mute. Removes any other restriction on the member too."""

        return self.unrestrict_user(room_id, user_id)

    def promote_admin(
        self,
        room_id: str,
        user_id: str,
        permissions: Any = None,
    ) -> Any:
        """Grant admin. ``permissions=None`` keeps the server's default set."""

        body: Dict[str, Any] = {
            "userId": self._require_ref(user_id, "user_id"),
        }
        validated = normalize_permissions(permissions)
        if validated is not None:
            body["permissions"] = validated
        return self.transport.post(self._room_path(room_id, "/admin"), json_body=body)

    def demote_admin(self, room_id: str, user_id: str) -> Any:
        return self.transport.delete(self._user_path(room_id, user_id, "/admin"))

    def update_admin_permissions(
        self, room_id: str, user_id: str, permissions: Any
    ) -> Any:
        validated = normalize_permissions(permissions)
        if validated is None:
            raise ValueError(
                "permissions is required; pass a dict ({} removes every extra "
                "permission)"
            )
        return self.transport.patch(
            self._user_path(room_id, user_id, "/admin"),
            json_body={"permissions": validated},
        )

    def set_member_title(
        self,
        room_id: str,
        user_id: str,
        title: str,
        color: Optional[str] = None,
    ) -> Any:
        """Set (or clear, with ``""``) the colored title shown next to a name."""

        body: Dict[str, Any] = {"title": str(title or "").strip()}
        if color is not None:
            body["titleColor"] = str(color)
        return self.transport.patch(
            self._user_path(room_id, user_id, "/members") + "/title",
            json_body=body,
        )

    def transfer_owner(self, room_id: str, user_id: str, password: str) -> Any:
        """Hand the room to another member; the server re-checks the password."""

        secret = str(password or "")
        if not secret:
            raise ValueError("transfer_owner needs the account password")
        return self.transport.post(
            self._room_path(room_id, "/transfer-owner"),
            json_body={
                "userId": self._require_ref(user_id, "user_id"),
                "password": secret,
            },
        )

    def update_room_settings(
        self, room_id: str, settings: Optional[Mapping[str, Any]] = None, **fields: Any
    ) -> Any:
        """``PATCH /chat/rooms/:id/settings`` with any moderation switches.

        Known switches include ``readOnly`` (admins-only posting, the shape a
        channel uses) and ``defaultRestrictions`` (constraints new members
        inherit). Other server switches pass through untouched.
        """

        body: Dict[str, Any] = {}
        if settings is not None:
            if not isinstance(settings, Mapping):
                raise ValueError("settings must be a mapping")
            body.update(settings)
        body.update(fields)
        if not body:
            raise ValueError("no settings to update")
        if "readOnly" in body:
            body["readOnly"] = bool(body["readOnly"])
        if "defaultRestrictions" in body:
            body["defaultRestrictions"] = normalize_restrictions(
                body["defaultRestrictions"]
            )
        return self.transport.patch(
            self._room_path(room_id, "/settings"), json_body=body
        )

    def set_room_read_only(self, room_id: str, enabled: bool = True) -> Any:
        """Only admins may post (what a broadcast channel looks like)."""

        return self.update_room_settings(room_id, readOnly=bool(enabled))

    def set_default_restrictions(self, room_id: str, restrictions: Any) -> Any:
        return self.update_room_settings(
            room_id, defaultRestrictions=normalize_restrictions(restrictions)
        )

    def pin_message(self, room_id: str, message_id: str) -> Any:
        return self.transport.post(
            self._room_path(room_id, "/pin"),
            json_body={"messageId": self._require_ref(message_id, "message_id")},
        )

    def unpin_message(self, room_id: str, message_id: Optional[str] = None) -> Any:
        """Unpin one message, or the current one when no id is given."""

        params = (
            {"messageId": self._require_ref(message_id, "message_id")}
            if message_id is not None
            else None
        )
        return self.transport.delete(self._room_path(room_id, "/pin"), params=params)

    def unpin_all_messages(self, room_id: str) -> Any:
        return self.transport.delete(self._room_path(room_id, "/pins"))

    def pinned_messages(self, room_id: str) -> List[Any]:
        """Pinned messages, read from the room record (``/info``).

        There is no ``GET /pins`` (it answers 404); the room payload carries
        ``pinnedMessages`` and the legacy single ``pinnedMessage``.
        """

        room = self.room(room_id)
        if not isinstance(room, dict):
            return []
        pins = room.get("pinnedMessages")
        if isinstance(pins, list):
            return pins
        single = room.get("pinnedMessage")
        if isinstance(single, dict):
            return [single]
        return []

    def room_actions(
        self,
        room_id: str,
        *,
        types: Any = None,
        actor: Optional[str] = None,
        cursor: Optional[str] = None,
    ) -> Any:
        """Moderation audit feed (``GET …/actions``, ``v=2``)."""

        if isinstance(types, str):
            types = [types]
        kinds = [str(item).strip() for item in (types or []) if str(item).strip()]
        payload = self.transport.get(
            self._room_path(room_id, "/actions"),
            params=clean_params(
                {
                    "v": 2,
                    "types": ",".join(kinds) or None,
                    "actor": actor,
                    "cursor": cursor,
                }
            ),
        )
        return data_of(payload)

    def room_action_message(
        self, room_id: str, action_id: str, message_id: Optional[str] = None
    ) -> Any:
        action = quote_segment(self._require_ref(action_id, "action_id"))
        payload = self.transport.get(
            self._room_path(room_id, f"/actions/{action}/message"),
            params=clean_params({"messageId": message_id}),
        )
        return data_of(payload)

    def purge_member_messages(
        self, room_id: str, user_id: str, *, ban: bool = False, reason: str = ""
    ) -> Any:
        """Delete every message a member sent; optionally ban in the same call."""

        params: Dict[str, Any] = {"ban": 1 if ban else 0}
        if reason:
            params["reason"] = str(reason)
        return self.transport.delete(
            self._room_path(
                room_id,
                f"/messages/from/{quote_segment(self._require_ref(user_id, 'user_id'))}",
            ),
            params=params,
        )

    def batch_delete_messages(self, room_id: str, message_ids: Any) -> Any:
        """Delete many messages in one request (the id list travels in the body)."""

        if isinstance(message_ids, str):
            message_ids = [message_ids]
        ids = [str(item).strip() for item in (message_ids or []) if str(item).strip()]
        ids = list(dict.fromkeys(ids))
        if not ids:
            raise ValueError("message_ids cannot be empty")
        return self.transport.request_json(
            "DELETE",
            self._room_path(room_id, "/messages/batch"),
            json_body={"messageIds": ids},
        )

    def clear_room_messages(self, room_id: str) -> Any:
        """Delete the room's whole message history (owner only, server-checked)."""

        return self.transport.delete(self._room_path(room_id, "/messages"))
