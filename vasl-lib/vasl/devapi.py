"""Official developer API client (``/api/v1``, API keys ``vsk_...``).

This is the stable, vendor-documented surface: create a key in the app
(Settings → Account → Developer) or at https://vasl.social/developers.

The published base URL is ``https://vasl.club/api/v1``. As of 2026-11-26 that
host serves an expired TLS certificate, so :data:`vasl.config.DEV_API_BASE`
keeps the working ``api2.vasl.social/api/v1`` host; point ``base_url=`` (or
``VASL_DEV_BASE``) at the documented host once it is reachable.

Two authentication modes exist and they are not interchangeable:

* **Bearer** — level 1 keys. The whole key travels in ``Authorization``.
* **Signed** — level 2+. Only the key id travels (``X-Vasl-Key``) and every
  request carries an HMAC-SHA256 signature. Pass ``signed=True``.

Session JWTs from the web app are *not* accepted here (and API keys are not
accepted on the session API); the two realms are separated server-side.

Rate limits by level: 60/min (L1), 300/min (L2), 1200/min (L3), 6000/min (L4).
"""

from __future__ import annotations

import os
from typing import Any, Dict, Iterable, Iterator, List, Optional

from .config import DEV_API_BASE
from .errors import AuthenticationError
from .http import BearerAuth, SignedAuth, Transport
from .models import UploadResult
from .signing import quote_segment
from .uploads import upload_file
from .utils import clean_params, extract_items

__all__ = [
    "DevClient",
    "UploadResult",
    "SearchResource",
    "VaslsResource",
    "MusicResource",
    "UsersResource",
    "ChatResource",
    "UploadsResource",
    "NotificationsResource",
]


class _Resource:
    def __init__(self, client: "DevClient") -> None:
        self._client = client


class SearchResource(_Resource):
    """``/search/*`` — every search needs at least one *anchor* filter.

    Accepted anchors: ``q`` (free text, 3+ chars, up to 6 terms), ``artist``,
    ``album``, ``genre``, ``tags``, ``uploader``, ``uploaded_after``,
    ``uploaded_before``. Without one you get ``400`` listing the options.

    ``/search/tracks`` filters: ``year_from``/``year_to``, ``duration_min``/
    ``duration_max``, ``bitrate_min``, ``has_lyrics``, ``language``,
    ``min_plays``/``min_likes``/``min_upvotes``, ``sort`` (``relevance``,
    ``newest``, ``oldest``, ``plays``, ``likes``), ``fields``, ``limit``,
    ``page``/``cursor``. ``/search/vasls`` adds ``media`` (image, video, audio,
    text, poll), ``has_poll``, ``is_revasl``, ``min_views``, ``min_upvotes``.

    ``next_cursor`` is only returned for ``sort="newest"``.
    """

    def _search(self, kind: str, **params: Any) -> List[Any]:
        payload = self._client._get(f"/search/{kind}", params=clean_params(params))
        return extract_items(payload, kind)

    def tracks(self, **params: Any) -> List[Any]:
        """``GET /search/tracks`` (scope ``search.read``)."""

        return self._search("tracks", **params)

    def vasls(self, **params: Any) -> List[Any]:
        """``GET /search/vasls`` (scope ``search.read``)."""

        return self._search("vasls", **params)

    def users(self, **params: Any) -> List[Any]:
        """``GET /search/users`` (scope ``search.read``)."""

        return self._search("users", **params)

    def rooms(self, **params: Any) -> List[Any]:
        """``GET /search/rooms`` (scope ``search.read``)."""

        return self._search("rooms", **params)

    def playlists(self, **params: Any) -> List[Any]:
        """``GET /search/playlists`` (scope ``search.read``)."""

        return self._search("playlists", **params)

    def export(self, **params: Any) -> Any:
        """``GET /search/export`` (special ``search.export`` grant)."""

        return self._client._get("/search/export", params=clean_params(params))


class VaslsResource(_Resource):
    """``/vasls`` — posts ("vasls"), votes, comments, re-vasls and the feed."""

    def list(self, **params: Any) -> List[Any]:
        """``GET /vasls`` (scope ``vasls.read``)."""

        return extract_items(
            self._client._get("/vasls", params=clean_params(params)), "vasls"
        )

    def get(self, vasl_id: str) -> Any:
        """``GET /vasls/:id`` (scope ``vasls.read``)."""

        return self._client._get(f"/vasls/{quote_segment(vasl_id)}")

    def like(self, vasl_id: str) -> Any:
        """Toggle a like (``POST``, scope ``vasls.write``)."""

        return self._client._post(f"/vasls/{quote_segment(vasl_id)}/like", json_body={})

    def unlike(self, vasl_id: str) -> Any:
        """Cancel a like (idempotent ``DELETE``)."""

        return self._client._delete(f"/vasls/{quote_segment(vasl_id)}/like")

    def upvote(self, vasl_id: str) -> Any:
        return self._client._post(
            f"/vasls/{quote_segment(vasl_id)}/upvote", json_body={}
        )

    def downvote(self, vasl_id: str) -> Any:
        return self._client._post(
            f"/vasls/{quote_segment(vasl_id)}/downvote", json_body={}
        )

    def comments(self, vasl_id: str, **params: Any) -> List[Any]:
        """``GET /vasls/:id/comments`` (scope ``vasls.read``)."""

        payload = self._client._get(
            f"/vasls/{quote_segment(vasl_id)}/comments",
            params=clean_params(params),
        )
        return extract_items(payload, "comments")

    def comment(self, vasl_id: str, text: str, **extra: Any) -> Any:
        """``POST /vasls/:id/comments`` with ``{"content": text}``."""

        body = {"content": text}
        body.update(extra)
        return self._client._post(
            f"/vasls/{quote_segment(vasl_id)}/comments", json_body=body
        )

    def revasls(self, vasl_id: str, **params: Any) -> List[Any]:
        payload = self._client._get(
            f"/vasls/{quote_segment(vasl_id)}/revasls",
            params=clean_params(params),
        )
        return extract_items(payload, "vasls")

    def feed(self, **params: Any) -> List[Any]:
        """``GET /feed`` (scope ``feed.read``)."""

        return extract_items(
            self._client._get("/feed", params=clean_params(params)), "vasls"
        )


class MusicResource(_Resource):
    """``/music`` — catalogue, lyrics, likes, play events and playlists."""

    def track(self, track_id: str) -> Any:
        return self._client._get(f"/music/tracks/{quote_segment(track_id)}")

    def lyrics(self, track_id: str) -> Any:
        return self._client._get(f"/music/tracks/{quote_segment(track_id)}/lyrics")

    def similar(self, track_id: str, **params: Any) -> List[Any]:
        payload = self._client._get(
            f"/music/tracks/{quote_segment(track_id)}/similar",
            params=clean_params(params),
        )
        return extract_items(payload, "tracks")

    def lyrics_bulk(self, track_ids: Iterable[str]) -> Any:
        """``GET /music/lyrics/bulk`` (special ``music.lyrics_bulk`` grant)."""

        return self._client._get(
            "/music/lyrics/bulk", params={"ids": ",".join(map(str, track_ids))}
        )

    def artist(self, name: str) -> Any:
        return self._client._get(f"/music/artists/{quote_segment(name)}")

    def album(self, name: str) -> Any:
        return self._client._get(f"/music/albums/{quote_segment(name)}")

    def genres(self) -> List[Any]:
        return extract_items(self._client._get("/music/genres"), "genres")

    def liked(self, **params: Any) -> List[Any]:
        return extract_items(
            self._client._get("/music/liked", params=clean_params(params)), "tracks"
        )

    def like(self, track_id: str) -> Any:
        return self._client._post(
            f"/music/liked/{quote_segment(track_id)}", json_body={}
        )

    def unlike(self, track_id: str) -> Any:
        return self._client._delete(f"/music/liked/{quote_segment(track_id)}")

    def play_event(self, track_id: str, **payload: Any) -> Any:
        body = {"trackId": track_id}
        body.update(payload)
        return self._client._post("/music/play-events", json_body=body)

    # -- playlists ---------------------------------------------------------

    def playlists(self, **params: Any) -> List[Any]:
        return extract_items(
            self._client._get("/music/playlists", params=clean_params(params)),
            "playlists",
        )

    def playlist(self, playlist_id: str) -> Any:
        return self._client._get(f"/music/playlists/{quote_segment(playlist_id)}")

    def create_playlist(self, name: str, **extra: Any) -> Any:
        body = {"name": name}
        body.update(extra)
        return self._client._post("/music/playlists", json_body=body)

    def update_playlist(self, playlist_id: str, **fields: Any) -> Any:
        return self._client._patch(
            f"/music/playlists/{quote_segment(playlist_id)}", json_body=fields
        )

    def delete_playlist(self, playlist_id: str) -> Any:
        return self._client._delete(f"/music/playlists/{quote_segment(playlist_id)}")

    def playlist_tracks(self, playlist_id: str) -> List[Any]:
        return extract_items(
            self._client._get(f"/music/playlists/{quote_segment(playlist_id)}/tracks"),
            "tracks",
        )

    def add_track(self, playlist_id: str, track_id: str, **extra: Any) -> Any:
        body = {"trackId": track_id}
        body.update(extra)
        return self._client._post(
            f"/music/playlists/{quote_segment(playlist_id)}/tracks", json_body=body
        )

    def remove_track(self, playlist_id: str, track_id: str) -> Any:
        return self._client._delete(
            f"/music/playlists/{quote_segment(playlist_id)}/tracks/"
            f"{quote_segment(track_id)}"
        )


class UsersResource(_Resource):
    """``/users`` — own profile, public profiles, vpoints and follow graph."""

    def me(self) -> Any:
        return self._client._get("/users/me")

    def update_me(self, **fields: Any) -> Any:
        """``PATCH /users/me`` — only ``bio`` and ``telegram`` are writable."""

        return self._client._patch("/users/me", json_body=fields)

    def vpoints(self) -> Any:
        return self._client._get("/users/me/vpoints")

    def blocked(self) -> List[Any]:
        return extract_items(self._client._get("/users/me/blocked"), "users")

    def get(self, identifier: str) -> Any:
        """Look a user up by id or display name."""

        return self._client._get(f"/users/{quote_segment(identifier)}")

    def vasls(self, user_id: str, **params: Any) -> List[Any]:
        return extract_items(
            self._client._get(
                f"/users/{quote_segment(user_id)}/vasls",
                params=clean_params(params),
            ),
            "vasls",
        )

    def vaslers(self, user_id: str, **params: Any) -> List[Any]:
        return extract_items(
            self._client._get(
                f"/users/{quote_segment(user_id)}/vaslers",
                params=clean_params(params),
            ),
            "users",
        )

    def vasling(self, user_id: str, **params: Any) -> List[Any]:
        return extract_items(
            self._client._get(
                f"/users/{quote_segment(user_id)}/vasling",
                params=clean_params(params),
            ),
            "users",
        )

    def vasler(self, user_id: str) -> Any:
        """Follow a user (``social.write``)."""

        return self._client._post(
            f"/users/{quote_segment(user_id)}/vasler", json_body={}
        )

    def unvasler(self, user_id: str) -> Any:
        """Unfollow a user (``social.write``)."""

        return self._client._delete(f"/users/{quote_segment(user_id)}/vasler")


class ChatResource(_Resource):
    """``/chat`` — rooms and bot messages (``chat.bot`` scope required to send)."""

    def rooms(self, public: bool = False, **params: Any) -> List[Any]:
        path = "/chat/rooms/public" if public else "/chat/rooms"
        return extract_items(
            self._client._get(path, params=clean_params(params)), "rooms"
        )

    def room(self, room_id: str) -> Any:
        return self._client._get(f"/chat/rooms/{quote_segment(room_id)}")

    def members(self, room_id: str, **params: Any) -> List[Any]:
        return extract_items(
            self._client._get(
                f"/chat/rooms/{quote_segment(room_id)}/members",
                params=clean_params(params),
            ),
            "members",
        )

    def messages(self, room_id: str, **params: Any) -> List[Any]:
        return extract_items(
            self._client._get(
                f"/chat/rooms/{quote_segment(room_id)}/messages",
                params=clean_params(params),
            ),
            "messages",
        )

    def send(self, room_id: str, content: str, **extra: Any) -> Any:
        """``POST /chat/rooms/:id/messages`` — REST bot message (no realtime ACK)."""

        body = {"content": content}
        body.update(extra)
        return self._client._post(
            f"/chat/rooms/{quote_segment(room_id)}/messages", json_body=body
        )


class UploadsResource(_Resource):
    """``/uploads`` — presigned uploads bounded by level quota.

    Quota is spent at presign, not finalize: taking a URL and abandoning the
    upload still costs the daily allowance.
    """

    def quota(self) -> Any:
        return self._client._get("/uploads/quota")

    def presign(self, filename: str, mime_type: str, file_size: int) -> Any:
        """Reserve quota and get an upload URL (documented snake_case body)."""

        return self._client._post(
            "/uploads/presign",
            json_body={
                "filename": filename,
                "mime_type": mime_type,
                "file_size": int(file_size),
            },
        )

    def finalize(self, key: str, **fields: Any) -> Any:
        """Turn a stored object into a file record (``storage_key`` body)."""

        body: Dict[str, Any] = {"storage_key": key}
        body.update(fields)
        return self._client._post("/uploads/finalize", json_body=body)

    def batch(self, files: Iterable[Dict[str, Any]], **extra: Any) -> Any:
        """``POST /uploads/batch`` — up to 50 entries in one call.

        Requires the ``upload.batch`` grant. Each entry carries its own
        outcome inside ``results``; the call itself still answers ``200``
        when one file fails, so inspect the results rather than the status.
        Each entry is a presign-shaped dict (``filename``, ``mime_type``,
        ``file_size``).
        """

        body: Dict[str, Any] = {"files": list(files)}
        body.update(extra)
        return self._client._post("/uploads/batch", json_body=body)

    def upload(
        self,
        path_or_bytes: Any,
        *,
        filename: Optional[str] = None,
        mime_type: Optional[str] = None,
        name: Optional[str] = None,
        tags: Optional[Iterable[str]] = None,
        **finalize_fields: Any,
    ) -> UploadResult:
        """Full cycle: presign → PUT to storage → finalize.

        Uses the documented ``snake_case`` contract (``mime_type``,
        ``file_size``, ``storage_key``) and falls back to the legacy camelCase
        body if the deployment rejects it. ``name``/``tags`` (plus any extra
        keyword) are sent to finalize to turn the object into a real vasl.
        """

        metadata: Dict[str, Any] = dict(finalize_fields)
        if name is not None:
            metadata["name"] = name
        if tags is not None:
            metadata["tags"] = list(tags)
        return upload_file(
            self._client.transport,
            path_or_bytes,
            presign_path="/uploads/presign",
            finalize_path="/uploads/finalize",
            filename=filename,
            mime_type=mime_type,
            snake_case=True,
            metadata=metadata,
        )


class NotificationsResource(_Resource):
    """``/notifications`` — read and mark seen."""

    def list(self, **params: Any) -> List[Any]:
        return extract_items(
            self._client._get("/notifications", params=clean_params(params)),
            "notifications",
        )

    def unseen_count(self) -> Any:
        return self._client._get("/notifications/unseen-count")

    def mark_seen(self, ids: Optional[Iterable[str]] = None) -> Any:
        body: Dict[str, Any] = {"ids": list(ids)} if ids is not None else {}
        return self._client._post("/notifications/mark-seen", json_body=body)


class DevClient:
    """Client for the official developer API.

    >>> from vasl import DevClient
    >>> api = DevClient("vsk_live_xxx_secret")      # level 1 (bearer)
    >>> api.me()["level"]
    >>> api.search.tracks(artist="Shajarian", limit=5)

    >>> api = DevClient("vsk_live_xxx_secret", signed=True)  # level 2+
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        *,
        signed: bool = False,
        base_url: str = DEV_API_BASE,
        timeout: float = 20.0,
        retries: int = 2,
        session: Any = None,
        user_agent: Optional[str] = None,
        transport: Optional[Transport] = None,
    ) -> None:
        self.api_key = (api_key or os.environ.get("VASL_API_KEY") or "").strip() or None
        self.signed = bool(signed)
        if transport is None:
            auth: Any = None
            if self.api_key:
                auth = (
                    SignedAuth(self.api_key)
                    if self.signed
                    else BearerAuth(self.api_key)
                )
            kwargs: Dict[str, Any] = dict(
                auth=auth,
                timeout=timeout,
                retries=retries,
                session=session,
                require_auth=self._require_key,
            )
            if user_agent:
                kwargs["user_agent"] = user_agent
            transport = Transport(base_url, **kwargs)
        self.transport = transport

        self.search = SearchResource(self)
        self.vasls = VaslsResource(self)
        self.music = MusicResource(self)
        self.users = UsersResource(self)
        self.chat = ChatResource(self)
        self.uploads = UploadsResource(self)
        self.notifications = NotificationsResource(self)

    # -- plumbing ----------------------------------------------------------

    def _require_key(self) -> None:
        if not self.api_key:
            raise AuthenticationError(
                "no API key: pass api_key=, set VASL_API_KEY, or create one at "
                "https://vasl.social/developers"
            )

    def _get(self, path: str, **kwargs: Any) -> Any:
        return self.transport.request_json("GET", path, **kwargs)

    def _post(self, path: str, **kwargs: Any) -> Any:
        return self.transport.request_json("POST", path, **kwargs)

    def _patch(self, path: str, **kwargs: Any) -> Any:
        return self.transport.request_json("PATCH", path, **kwargs)

    def _delete(self, path: str, **kwargs: Any) -> Any:
        return self.transport.request_json("DELETE", path, **kwargs)

    def paginate(
        self,
        path: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        items_key: Optional[str] = None,
        limit: int = 50,
        max_pages: int = 100,
        cursor: str = "offset",
    ) -> Iterator[Any]:
        """Iterate a list endpoint page by page.

        Uses ``offset`` + ``limit`` by default because the API documents
        ``offset_too_deep`` (deep paging needs a cursor grant). Stop early by
        breaking out of the generator.
        """

        offset = 0
        effective_limit: Optional[int] = None
        for _ in range(max(1, max_pages)):
            query = dict(params or {})
            query.setdefault("limit", limit)
            query[cursor] = offset
            payload = self._get(path, params=query)
            items = extract_items(payload, *([items_key] if items_key else []))
            if not items:
                return
            for item in items:
                yield item
            if effective_limit is None:
                # The server may cap a page below the requested ``limit``; the
                # page we actually got defines the steady-state page size.
                effective_limit = max(1, min(max(1, int(limit)), len(items)))
            if len(items) < effective_limit:
                return
            offset += len(items)

    # -- meta --------------------------------------------------------------

    def me(self) -> Any:
        """``GET /v1/me`` — level, scopes, grants and remaining quota."""

        return self._get("/me")

    def limits(self) -> Any:
        """``GET /v1/meta/limits``."""

        return self._get("/meta/limits")

    def health(self) -> Any:
        """``GET /v1/meta/health``."""

        return self._get("/meta/health")

    def close(self) -> None:
        self.transport.close()

    def __enter__(self) -> "DevClient":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def __repr__(self) -> str:  # pragma: no cover - cosmetic
        key = self.api_key or ""
        if key:
            from .signing import split_key

            key = split_key(key)[0] + "_***"
        return f"DevClient(key={key or None!r}, signed={self.signed})"
