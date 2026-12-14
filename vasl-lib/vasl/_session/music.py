"""Music store, playback queue, playlists, lyrics, resongs and calls."""

from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional

from ..signing import quote_segment
from ..utils import clean_params, data_of, extract_items
from .common import _ids


class MusicMixin:
    def music_search(
        self,
        query: Optional[str] = None,
        *,
        sort_by: Optional[str] = None,
        page: int = 1,
        limit: int = 8,
    ) -> List[Any]:
        """Browse/search the music store.

        ``sortBy`` defaults to relevance for a search and popularity for a
        plain browse; an explicit ``sort_by`` always wins.
        """

        payload = self.transport.get(
            "/music/browse",
            params={
                "search": query or "",
                "sortBy": sort_by or ("relevance" if query else "popular"),
                "page": page,
                "limit": limit,
            },
        )
        return extract_items(payload, "songs")

    def music_discover(self, **params: Any) -> Any:
        return self.transport.get("/music/discover", params=clean_params(params))

    def music_playlists(self, **params: Any) -> List[Any]:
        payload = self.transport.get("/music/playlists", params=clean_params(params))
        return extract_items(payload, "playlists")

    def music_liked(self, **params: Any) -> List[Any]:
        payload = self.transport.get("/music/liked", params=clean_params(params))
        return extract_items(payload, "songs")

    def music_search_instant(self, query: str, page: int = 1, limit: int = 30) -> Any:
        """Type-ahead search (``GET /music/search/instant``)."""

        return data_of(
            self.transport.get(
                "/music/search/instant",
                params={"q": query, "page": page, "limit": limit},
            )
        )

    def music_search_extended(self, query: str, **params: Any) -> Any:
        """Full search with the server's filters and shelves."""

        return data_of(
            self.transport.get(
                "/music/search", params=clean_params({"q": query, **params})
            )
        )

    def music_search_history(self) -> Any:
        return data_of(self.transport.get("/music/search/history"))

    def add_music_search(self, **fields: Any) -> Any:
        return self.transport.post("/music/search/history", json_body=fields)

    def delete_music_search(self, entry_id: str) -> Any:
        return self.transport.delete(f"/music/search/history/{quote_segment(entry_id)}")

    def clear_music_search(self) -> Any:
        return self.transport.delete("/music/search/history")

    def search_artists(self, query: str, limit: int = 20) -> Any:
        """Artist search (``GET /music/artists/search``)."""

        return data_of(
            self.transport.get(
                "/music/artists/search", params={"q": query, "limit": limit}
            )
        )

    def artist(self, artist_id: str) -> Any:
        return data_of(self.transport.get(f"/music/artists/{quote_segment(artist_id)}"))

    def artist_album(self, artist_id: str, album: str) -> Any:
        return data_of(
            self.transport.get(
                f"/music/artists/{quote_segment(artist_id)}/albums/"
                f"{quote_segment(album)}"
            )
        )

    def music_rec_shelves(self, **params: Any) -> Any:
        return data_of(
            self.transport.get("/music-rec/shelves", params=clean_params(params))
        )

    def followed_artists(self, cursor: Optional[str] = None) -> Any:
        return data_of(
            self.transport.get(
                "/music/artists/following", params=clean_params({"cursor": cursor})
            )
        )

    def my_artists(self, limit: int = 12) -> Any:
        return data_of(
            self.transport.get("/music/artists/mine", params={"limit": limit})
        )

    def liked_status(self, song_id: str) -> Any:
        return data_of(
            self.transport.get(f"/music/liked/{quote_segment(song_id)}/status")
        )

    def download_links(self, file_ids: Any) -> Any:
        return data_of(
            self.transport.post(
                "/music/download-links", json_body={"fileIds": _ids(file_ids)}
            )
        )

    def friends_listening(self, friend_ids: Any) -> Any:
        return data_of(
            self.transport.post(
                "/music/friends-listening", json_body={"friendIds": _ids(friend_ids)}
            )
        )

    def mutual_vaslers_listening(self) -> Any:
        return data_of(self.transport.get("/music/mutual-vaslers-listening"))

    def listen_along(self, song_id: str) -> Any:
        return data_of(
            self.transport.get(f"/music/listen-along/{quote_segment(song_id)}")
        )

    def my_lyrics_submissions(self, song_id: str) -> Any:
        return data_of(
            self.transport.get(
                f"/music/lyrics/{quote_segment(song_id)}/submissions/mine"
            )
        )

    def withdraw_lyrics_submission(self, submission_id: str) -> Any:
        return self.transport.delete(
            f"/music/lyrics/submissions/{quote_segment(submission_id)}"
        )

    def yt_import(self, video_id: str) -> Any:
        return data_of(
            self.transport.post("/music/yt/import", json_body={"videoId": video_id})
        )

    def yt_import_status(self, job_id: str) -> Any:
        return data_of(self.transport.get(f"/music/yt/import/{quote_segment(job_id)}"))

    def music_store_job(self, job_id: str) -> Any:
        return data_of(self.transport.get(f"/music-store/jobs/{quote_segment(job_id)}"))

    def artist_songs_by_name(self, name: str, page: int = 1, limit: int = 30) -> Any:
        """Songs by artist *name*; see :meth:`artist_songs` for the id route."""

        return data_of(
            self.transport.get(
                "/music/songs-by-artist",
                params={"name": name, "page": page, "limit": limit},
            )
        )

    def music_play_counts(self, song_ids: Any) -> Any:
        """Play counts for several songs; ids are sent comma-joined."""

        return data_of(
            self.transport.get(
                "/music/play-counts", params={"ids": ",".join(_ids(song_ids))}
            )
        )

    def yt_search(self, query: str, limit: int = 20) -> Any:
        return data_of(
            self.transport.get("/music/yt/search", params={"q": query, "limit": limit})
        )

    def music_store_status(self) -> Any:
        return data_of(self.transport.get("/music-store/status"))

    def music_store_search(self, query: str) -> Any:
        return data_of(self.transport.get("/music-store/search", params={"q": query}))

    def profile_music_browse(self, query: str = "", page: int = 1) -> Any:
        """Songs selectable for the profile music card."""

        return data_of(
            self.transport.get(
                "/user/profile/music/browse", params={"q": query, "page": page}
            )
        )

    def follow_artist(self, artist_id: str) -> Any:
        return self.transport.post(f"/music/artists/{quote_segment(artist_id)}/follow")

    def unfollow_artist(self, artist_id: str) -> Any:
        return self.transport.delete(
            f"/music/artists/{quote_segment(artist_id)}/follow"
        )

    def artist_songs(self, artist_id: str, **params: Any) -> Any:
        return data_of(
            self.transport.get(
                f"/music/artists/{quote_segment(artist_id)}/songs",
                params=clean_params(params),
            )
        )

    def similar_songs(self, song_id: str, limit: int = 20) -> Any:
        return data_of(
            self.transport.get(
                f"/music/similar/{quote_segment(song_id)}", params={"limit": limit}
            )
        )

    def discover_shelves(self, **params: Any) -> Any:
        return data_of(
            self.transport.get("/music/discover-shelves", params=clean_params(params))
        )

    def music_charts(self, period: str = "week") -> Any:
        """Charts for ``day``, ``week`` or ``month``."""

        return data_of(
            self.transport.get("/music-mixes/charts", params={"range": period})
        )

    def daily_mixes(self) -> Any:
        return data_of(self.transport.get("/music-mixes/daily-mixes"))

    def artist_radio(self, name: str) -> Any:
        return data_of(
            self.transport.get("/music-mixes/artist-radio", params={"name": name})
        )

    def ai_playlist(self, prompt: str) -> Any:
        """Ask the server to build a playlist from a prompt (slow call)."""

        return data_of(
            self.transport.post(
                "/music-mixes/ai-playlist", json_body={"prompt": prompt}, timeout=45
            )
        )

    def ai_playlist_status(self) -> Any:
        return data_of(self.transport.get("/music-mixes/ai-status"))

    def music_queue(self) -> Any:
        return data_of(self.transport.get("/music/queue"))

    def set_music_queue(self, queue: Mapping[str, Any]) -> Any:
        """Replace the playback queue (``PUT /music/queue``)."""

        return data_of(
            self.transport.request_json("PUT", "/music/queue", json_body=dict(queue))
        )

    def clear_music_queue(self) -> Any:
        return self.transport.delete("/music/queue")

    def queue_related(self, **params: Any) -> Any:
        return data_of(
            self.transport.get("/music/queue-related", params=clean_params(params))
        )

    def resong(self, payload: Mapping[str, Any]) -> Any:
        """Share what you are listening to (music resong)."""

        return data_of(self.transport.post("/music/resong", json_body=dict(payload)))

    def delete_resong(self) -> Any:
        return self.transport.delete("/music/resong")

    def resongs_feed(self, **params: Any) -> Any:
        return data_of(
            self.transport.get("/music/resongs-feed", params=clean_params(params))
        )

    def like_resong(self, resong_id: str) -> Any:
        return self.transport.request_json(
            "PUT", f"/music/resong/{quote_segment(resong_id)}/like", json_body={}
        )

    def unlike_resong(self, resong_id: str) -> Any:
        return self.transport.delete(f"/music/resong/{quote_segment(resong_id)}/like")

    def resong_likes(self, resong_id: str, **params: Any) -> Any:
        return data_of(
            self.transport.get(
                f"/music/resong/{quote_segment(resong_id)}/likes",
                params=clean_params(params),
            )
        )

    def music_playlists_discover(self, **params: Any) -> Any:
        return data_of(
            self.transport.get("/music/playlists/discover", params=clean_params(params))
        )

    def music_playlists_search(self, query: str, **params: Any) -> Any:
        return data_of(
            self.transport.get(
                "/music/playlists/search",
                params=clean_params({"q": query, **params}),
            )
        )

    def saved_playlists(self) -> Any:
        return data_of(self.transport.get("/music/playlists/saved"))

    def public_playlist(self, owner_user_id: str, playlist_id: str) -> Any:
        """A public playlist by owner and id (``GET …/playlists/public``)."""

        return data_of(
            self.transport.get(
                f"/music/playlists/public/{quote_segment(owner_user_id)}/"
                f"{quote_segment(playlist_id)}"
            )
        )

    def playlist_collaborators(self, playlist_id: str) -> Any:
        return data_of(
            self.transport.get(
                f"/music/playlists/{quote_segment(playlist_id)}/collaborators"
            )
        )

    def add_playlist_collaborators(
        self, playlist_id: str, user_ids: Any, *, silent: bool = False
    ) -> Any:
        body: Dict[str, Any] = {"userIds": _ids(user_ids)}
        if silent:
            body["silent"] = True
        return self.transport.post(
            f"/music/playlists/{quote_segment(playlist_id)}/collaborators",
            json_body=body,
        )

    def remove_playlist_collaborator(self, playlist_id: str, user_id: str) -> Any:
        return self.transport.delete(
            f"/music/playlists/{quote_segment(playlist_id)}/collaborators/"
            f"{quote_segment(user_id)}"
        )

    def search_collaborators(self, query: str) -> Any:
        return data_of(
            self.transport.get("/music/collaborators/search", params={"q": str(query)})
        )

    def reorder_playlist(self, playlist_id: str, song_ids: Any) -> Any:
        return self.transport.request_json(
            "PUT",
            f"/music/playlists/{quote_segment(playlist_id)}/reorder",
            json_body={"songIds": _ids(song_ids)},
        )

    def add_playlist_song(self, playlist_id: str, song_id: str) -> Any:
        return self.transport.post(
            f"/music/playlists/{quote_segment(playlist_id)}/songs",
            json_body={"songId": str(song_id)},
        )

    def remove_playlist_song(self, playlist_id: str, song_id: str) -> Any:
        return self.transport.delete(
            f"/music/playlists/{quote_segment(playlist_id)}/songs/"
            f"{quote_segment(song_id)}"
        )

    def upvote_playlist(self, playlist_id: str) -> Any:
        return self.transport.post(
            f"/music/playlists/{quote_segment(playlist_id)}/upvote",
            json_body={},
        )

    def open_playlist(self, playlist_id: str, owner_user_id: str) -> Any:
        """Tell the server a playlist was opened (play-count analytics)."""

        return self.transport.post(
            f"/music/playlists/{quote_segment(playlist_id)}/open",
            json_body={"ownerUserId": str(owner_user_id)},
        )

    def music_lyrics(self, song_id: str) -> Any:
        return data_of(self.transport.get(f"/music/lyrics/{quote_segment(song_id)}"))

    def set_music_lyrics(self, song_id: str, lyrics: str) -> Any:
        return self.transport.request_json(
            "PUT",
            f"/music/lyrics/{quote_segment(song_id)}",
            json_body={"lyrics": lyrics},
        )

    def report_music_lyrics(self, song_id: str, reason: str = "") -> Any:
        body = {"reason": reason} if reason else {}
        return self.transport.post(
            f"/music/lyrics/{quote_segment(song_id)}/report", json_body=body
        )

    def play_event(self, song_id: str, **fields: Any) -> Any:
        """Record a play (``POST /music/play-event``)."""

        body = {"songId": str(song_id)}
        body.update(fields)
        return self.transport.post("/music/play-event", json_body=body)

    def listening_status(self, payload: Mapping[str, Any]) -> Any:
        return self.transport.request_json(
            "PUT", "/music/listening-status", json_body=dict(payload)
        )

    def listening_stats(self, **params: Any) -> Any:
        return data_of(
            self.transport.get("/music/listening-stats", params=clean_params(params))
        )

    def ice_servers(self) -> List[Any]:
        """TURN/STUN servers handed to voice clients."""

        payload = data_of(self.transport.get("/calls/ice-servers"))
        if isinstance(payload, dict):
            servers = payload.get("iceServers")
            if isinstance(servers, list):
                return servers
        return extract_items(payload, "iceServers")

    def room_call(self, room_id: str) -> Any:
        """Voice-session state and ICE data for a room."""

        return data_of(self.transport.get(f"/calls/room/{quote_segment(room_id)}/vc"))
