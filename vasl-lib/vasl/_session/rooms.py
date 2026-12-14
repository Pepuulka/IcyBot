"""Room membership, media, read state and role lookup."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from ..moderation import is_admin_role, role_of
from ..signing import quote_segment
from ..utils import clean_params, data_of, extract_items
from .common import _put_upload


class RoomsMixin:
    def public_rooms(self, **params: Any) -> List[Any]:
        payload = self.transport.get("/chat/rooms/public", params=clean_params(params))
        return extract_items(payload, "rooms")

    def my_rooms(self, **params: Any) -> List[Any]:
        payload = self.transport.get("/chat/rooms", params=clean_params(params))
        return extract_items(payload, "rooms")

    def join_room(self, room_id: str) -> Any:
        """Membership is required before a socket can receive room messages."""

        return self.transport.post(
            f"/chat/rooms/{quote_segment(room_id)}/join", json_body={}
        )

    def room_messages(self, room_id: str, **params: Any) -> List[Any]:
        payload = self.transport.get(
            f"/chat/rooms/{quote_segment(room_id)}/messages-init",
            params=clean_params(params),
        )
        return extract_items(payload, "messages")

    def resolve_room(self, slug_or_id: str) -> Optional[str]:
        """Resolve a room slug (``music-lovers``) to its ``room_...`` id.

        Ids that already start with ``room_`` are returned untouched, so this
        is safe to call for any room reference a user or config supplies.
        """

        value = str(slug_or_id or "").strip()
        if not value:
            return None
        if value.startswith("room_"):
            return value
        payload = self.transport.get(f"/chat/rooms/resolve/{quote_segment(value)}")
        for container in (payload, data_of(payload)):
            if not isinstance(container, dict):
                continue
            room_id = container.get("roomId")
            if room_id:
                return str(room_id)
            room = container.get("room")
            if isinstance(room, dict):
                room_id = room.get("_id") or room.get("id")
                if room_id:
                    return str(room_id)
        return None

    def room_preview(self, slug_or_id: str) -> Any:
        """Public preview of a room before joining (``GET …/preview``)."""

        return data_of(
            self.transport.get(f"/chat/rooms/preview/{quote_segment(slug_or_id)}")
        )

    def create_room(self, name: str, **fields: Any) -> Any:
        """``POST /chat/rooms`` — create a group or channel."""

        body = {"name": name}
        body.update(fields)
        return data_of(self.transport.post("/chat/rooms", json_body=body))

    def leave_room(
        self,
        room_id: str,
        *,
        dry_run: bool = False,
        successor_id: Optional[str] = None,
    ) -> Any:
        """Leave a room; the owner must name a successor."""

        body = {"successorId": str(successor_id)} if successor_id else {}
        return self.transport.request_json(
            "POST",
            self._room_path(room_id, "/leave"),
            params={"dryRun": 1} if dry_run else None,
            json_body=body,
        )

    def delete_room(self, room_id: str) -> Any:
        return self.transport.delete(self._room_path(room_id))

    def room_media(self, room_id: str, **params: Any) -> List[Any]:
        """Shared media gallery of a room (``GET …/media``)."""

        payload = self.transport.get(
            self._room_path(room_id, "/media"), params=clean_params(params)
        )
        return extract_items(payload, "media", "files")

    def room_photos(self, room_id: str, **params: Any) -> List[Any]:
        payload = self.transport.get(
            self._room_path(room_id, "/photos"), params=clean_params(params)
        )
        return extract_items(payload, "photos")

    def delete_room_photo(self, room_id: str, photo_id: str) -> Any:
        return self.transport.delete(
            self._room_path(room_id, f"/photos/{quote_segment(photo_id)}")
        )

    def set_main_room_photo(self, room_id: str, photo_id: str) -> Any:
        return self.transport.post(
            self._room_path(room_id, f"/photos/{quote_segment(photo_id)}/main")
        )

    def upload_room_avatar(
        self,
        room_id: str,
        payload: Any,
        *,
        filename: Optional[str] = None,
        mime_type: Optional[str] = None,
    ) -> Any:
        """``PUT …/avatar`` — multipart field ``avatar`` (separate from chat)."""

        return _put_upload(
            self.transport,
            self._room_path(room_id, "/avatar"),
            "avatar",
            payload,
            filename=filename,
            mime_type=mime_type,
        )

    def upload_room_banner(
        self,
        room_id: str,
        payload: Any,
        *,
        filename: Optional[str] = None,
        mime_type: Optional[str] = None,
    ) -> Any:
        """``PUT …/banner`` — multipart field ``banner``."""

        return _put_upload(
            self.transport,
            self._room_path(room_id, "/banner"),
            "banner",
            payload,
            filename=filename,
            mime_type=mime_type,
        )

    def remove_room_avatar(self, room_id: str) -> Any:
        return self.transport.delete(self._room_path(room_id, "/avatar"))

    def remove_room_banner(self, room_id: str) -> Any:
        return self.transport.delete(self._room_path(room_id, "/banner"))

    def set_room_hidden_from(
        self,
        room_id: str,
        user_id: str,
        mode: str,
        *,
        from_: Optional[str] = None,
        to: Optional[str] = None,
    ) -> Any:
        """Hide messages from a member (``PUT …/hidden-from/:user``).

        ``mode`` is ``none``, ``all`` or ``range``. A range carries ISO
        ``from_``/``to`` bounds; ``to=None`` means through the present.
        """

        body: Dict[str, Any] = {"mode": mode}
        if mode == "range":
            body["from"] = from_
            body["to"] = to
        return data_of(
            self.transport.request_json(
                "PUT",
                self._user_path(room_id, user_id, "/hidden-from"),
                json_body=body,
            )
        )

    def room_summary(self, room_id: str, **params: Any) -> Any:
        return data_of(
            self.transport.get(
                self._room_path(room_id, "/summary"), params=clean_params(params)
            )
        )

    def room_unread(self, room_id: str) -> Any:
        return data_of(self.transport.get(self._room_path(room_id, "/unread")))

    def mark_room_read(self, room_id: str) -> Any:
        return self.transport.post(
            self._room_path(room_id, "/update-last-read"), json_body={}
        )

    def mark_all_seen(self, room_id: str) -> Any:
        return self.transport.post(
            self._room_path(room_id, "/mark-all-seen"), json_body={}
        )

    def active_members(self, room_id: str, **params: Any) -> Any:
        return data_of(
            self.transport.get(
                self._room_path(room_id, "/active-members"),
                params=clean_params(params),
            )
        )

    def set_room_music(self, room_id: str, file_id: str) -> Any:
        """Set the room's background track (``PUT …/music``)."""

        return self.transport.request_json(
            "PUT",
            self._room_path(room_id, "/music"),
            json_body={"fileId": str(file_id)},
        )

    def remove_room_music(self, room_id: str) -> Any:
        return self.transport.delete(self._room_path(room_id, "/music"))

    def room(
        self,
        room_id: str,
        *,
        members_page: Optional[int] = None,
        members_limit: Optional[int] = None,
    ) -> Any:
        """``GET /chat/rooms/:id/info`` — public room record.

        The URL is the room's ``roomId`` (``room_...``), not the Mongo ``_id``
        that also appears in :meth:`my_rooms`; the ``_id`` form answers 404.
        ``/info`` does not include the caller's role: use :meth:`room_state`
        (``/init``) or :meth:`room_role` for that. The member page is omitted
        unless the caller asks for one.
        """

        payload = self.transport.get(
            self._room_path(room_id, "/info"),
            params=clean_params(
                {"membersPage": members_page, "membersLimit": members_limit}
            ),
        )
        data = data_of(payload)
        if isinstance(data, dict) and isinstance(data.get("room"), dict):
            return data["room"]
        return data

    def room_init(self, room_id: str, *, members_limit: int = 10) -> Any:
        """``GET /chat/rooms/:id/init`` — room, VC state, ``myRole`` and more."""

        payload = data_of(
            self.transport.get(
                self._room_path(room_id, "/init"),
                params={"membersLimit": max(1, int(members_limit))},
            )
        )
        return payload or {}

    def room_state(self, room_id: str, *, members_limit: int = 10) -> Any:
        """The room record from ``/init`` (caller's ``myRole``/``myPermissions``)."""

        payload = self.room_init(room_id, members_limit=members_limit)
        if isinstance(payload, dict) and isinstance(payload.get("room"), dict):
            return payload["room"]
        return payload

    def room_type(self, room_id: str) -> Optional[str]:
        """``"group"``, ``"channel"`` … (``None`` when the API omits it)."""

        room = self.room(room_id)
        if not isinstance(room, dict):
            return None
        value = room.get("roomType") or room.get("type")
        return str(value).strip().lower() if value else None

    def is_channel(self, room_id: str) -> bool:
        return self.room_type(room_id) == "channel"

    @staticmethod
    def _member_matches(member: Any, target: str) -> bool:
        if not isinstance(member, dict):
            return False
        nested = member.get("user") if isinstance(member.get("user"), dict) else {}
        member_id = (
            member.get("userId")
            or member.get("_id")
            or member.get("id")
            or nested.get("userId")
            or nested.get("_id")
            or nested.get("id")
        )
        return member_id is not None and str(member_id) == target

    def room_role(
        self,
        room_id: str,
        user_id: Optional[str] = None,
        *,
        query: Optional[str] = None,
    ) -> Optional[str]:
        """Lower-cased role (``owner``/``admin``/``member``) or ``None``.

        Defaults to the logged-in account. The caller's own role comes from
        ``/init`` (``/info`` has no ``myRole``); another member's role comes
        from the member search. ``query`` (a display name) is a fallback for
        rooms with more members than one search page: the search endpoint
        filters by name, so a member outside the first page can still be
        found. Role lookups fail closed: ``None`` means "unknown".
        """

        target = (
            str(user_id).strip()
            if user_id is not None
            else (str(self.user_id) if self.user_id else "")
        )
        if not target:
            return None

        members: List[Any] = []
        if self.user_id and target == str(self.user_id):
            state = self.room_state(room_id, members_limit=1)
            if isinstance(state, dict):
                role = role_of(state)
                if role:
                    return role
                if isinstance(state.get("members"), list):
                    members = state["members"]

        if not members:
            members = self.search_room_members(room_id, "")
        for member in members:
            if self._member_matches(member, target):
                return role_of(member)

        wanted = str(query or "").strip()
        if wanted:
            for member in self.search_room_members(room_id, wanted):
                if self._member_matches(member, target):
                    return role_of(member)
        return None

    def is_room_admin(self, room_id: str, user_id: Optional[str] = None) -> bool:
        return is_admin_role(self.room_role(room_id, user_id))

    def search_room_members(
        self, room_id: str, query: str = "", **params: Any
    ) -> List[Any]:
        """``GET /chat/rooms/:id/members/search`` (empty query lists members)."""

        query_params: Dict[str, Any] = {"q": str(query or "")}
        query_params.update(params)
        payload = self.transport.get(
            self._room_path(room_id, "/members/search"),
            params=clean_params(query_params),
        )
        return extract_items(payload, "members", "users")
