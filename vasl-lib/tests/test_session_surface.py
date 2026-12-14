"""Route coverage for the session API surface added in 0.2.0.

Each case asserts the exact method, path and JSON body, so a typo in a path or
a renamed field fails here instead of at runtime against the live server.
"""

import json
from datetime import datetime, timezone
from urllib.parse import quote
from uuid import UUID

import pytest
from conftest import FakeResponse, FakeSession

from vasl.session import SessionClient


def _call(func, responses=1):
    session = FakeSession([FakeResponse(200, {"data": {}}) for _ in range(responses)])
    client = SessionClient("t", session=session)
    func(client)
    return session.last_call


def _assert(call, method, path, body=None, query=None):
    assert call["method"] == method
    assert path in call["url"]
    if query:
        for part in query:
            assert part in call["url"], f"{part!r} missing from {call['url']}"
    if body is None:
        assert call["data"] in (None, b"")
    else:
        assert json.loads(call["data"]) == body


CASES = [
    (lambda c: c.update_profile(bio="hi"), "PUT", "/user/profile", {"bio": "hi"}),
    (lambda c: c.user_profile("u1"), "GET", "/user/profile/u1"),
    (
        lambda c: c.set_pinned_vasls(["a", "a", "b"]),
        "PUT",
        "/user/profile/pinned-vasls",
        {"fileIds": ["a", "b"]},
    ),
    (
        lambda c: c.leaderboard(limit=5),
        "GET",
        "/user/leaderboard/score",
        None,
        ["limit=5"],
    ),
    (lambda c: c.blocked_users(), "GET", "/user/blocked"),
    (lambda c: c.upload_limits(), "GET", "/app/upload-limits"),
    (
        lambda c: c.vpoints_transactions(2, 10),
        "GET",
        "/vpoints/transactions",
        None,
        ["page=2", "limit=10"],
    ),
    (
        lambda c: c.transfer_vpoints("bob", 50),
        "POST",
        "/vpoints/transfer",
        {"displayName": "bob", "amount": 50},
    ),
    (lambda c: c.notification_tab_counts(), "GET", "/notifications/tab-counts"),
    (lambda c: c.clear_notifications(), "POST", "/notifications/clear-all", {}),
    (
        lambda c: c.activity("like", "c1"),
        "GET",
        "/files/activity",
        None,
        ["type=like", "cursor=c1"],
    ),
    (
        lambda c: c.mark_files_seen("f1"),
        "POST",
        "/files/seen",
        {"fileIds": ["f1"]},
    ),
    (
        lambda c: c.post_text(content="hi"),
        "POST",
        "/files/text",
        {"content": "hi"},
    ),
    (
        lambda c: c.block_user("u1"),
        "POST",
        "/user/u1/block",
        {"block": True},
    ),
    (
        lambda c: c.unblock_user("u1"),
        "POST",
        "/user/u1/block",
        {"block": False},
    ),
    (lambda c: c.like_file("f1"), "POST", "/files/f1/like", {}),
    (
        lambda c: c.vote_file_poll("f1", 2),
        "POST",
        "/files/f1/poll/vote",
        {"optionIndex": 2},
    ),
    (
        lambda c: c.file_comments("f1", limit=3),
        "GET",
        "/files/f1/comments",
        None,
        ["limit=3"],
    ),
    (
        lambda c: c.set_comments_closed("f1", False),
        "PUT",
        "/files/f1/comments-closed",
        {"closed": False},
    ),
    (lambda c: c.stories(), "GET", "/files/stories"),
    (
        lambda c: c.mark_stories_seen(["s1"]),
        "POST",
        "/files/stories/seen",
        {"fileIds": ["s1"]},
    ),
    (
        lambda c: c.vote_story_poll("s1", "st1", 2),
        "POST",
        "/files/stories/s1/polls/st1/vote",
        {"option": 2},
    ),
    (
        lambda c: c.answer_story_question("s1", "q1", "hey"),
        "POST",
        "/files/stories/s1/questions/q1/answer",
        {"text": "hey"},
    ),
    (
        lambda c: c.invite_collab("f1", "u2"),
        "POST",
        "/files/f1/collab",
        {"userId": "u2"},
    ),
    (
        lambda c: c.collab_invites("c1"),
        "GET",
        "/files/collab/invites",
        None,
        ["before=c1"],
    ),
    (
        lambda c: c.delete_message_for_me(["m1", "m1"]),
        "POST",
        "/chat/messages/delete-for-me",
        {"messageIds": ["m1"]},
    ),
    (
        lambda c: c.forward_messages(["m1"], "r2"),
        "POST",
        "/chat/messages/forward",
        {"messageIds": ["m1"], "targetRoomId": "r2"},
    ),
    (
        lambda c: c.react("m1", "fire"),
        "POST",
        "/chat/messages/m1/reactions",
        {"emoji": "fire"},
    ),
    (lambda c: c.unreact("m1"), "DELETE", "/chat/messages/m1/reactions"),
    (
        lambda c: c.reactions("m1", emoji="fire", cursor="c1", limit=10),
        "GET",
        "/chat/messages/m1/reactions",
        None,
        ["emoji=fire", "cursor=c1", "limit=10"],
    ),
    (
        lambda c: c.vote_poll("m1", "o1"),
        "POST",
        "/chat/polls/m1/vote",
        {"options": ["o1"]},
    ),
    (
        lambda c: c.poll_states(["m1", "m2"]),
        "POST",
        "/chat/polls/state",
        {"messageIds": ["m1", "m2"]},
    ),
    (lambda c: c.close_poll("m1"), "POST", "/chat/polls/m1/close"),
    (
        lambda c: c.invite_game("r1", "chess"),
        "POST",
        "/chat/games/invite",
        {"roomId": "r1", "gameType": "chess"},
    ),
    (
        lambda c: c.game_move("m1", {"from": "e2"}),
        "POST",
        "/chat/games/m1/move",
        {"move": {"from": "e2"}},
    ),
    (
        lambda c: c.game_move("m1", {"cell": 4}),
        "POST",
        "/chat/games/m1/move",
        {"move": {"cell": 4}},
    ),
    (
        lambda c: c.resign_game("m1"),
        "POST",
        "/chat/games/m1/resign",
        {},
    ),
    (
        lambda c: c.schedule_message(
            "r1", send_at="2026-12-01T10:00:00Z", content="hi", client_id="c1"
        ),
        "POST",
        "/chat/scheduled",
        {
            "roomId": "r1",
            "sendAt": "2026-12-01T10:00:00Z",
            "clientId": "c1",
            "content": "hi",
        },
    ),
    (
        lambda c: c.send_scheduled_now("s1"),
        "POST",
        "/chat/scheduled/s1/send-now",
    ),
    (
        lambda c: c.publish_scheduled_file("f1"),
        "POST",
        "/files/scheduled/f1/publish-now",
    ),
    (
        lambda c: c.music_charts("month"),
        "GET",
        "/music-mixes/charts",
        None,
        ["range=month"],
    ),
    (lambda c: c.music_queue(), "GET", "/music/queue"),
    (
        lambda c: c.reorder_playlist("p1", ["a", "b"]),
        "PUT",
        "/music/playlists/p1/reorder",
        {"songIds": ["a", "b"]},
    ),
    (
        lambda c: c.add_playlist_collaborators("p1", ["u1"], silent=True),
        "POST",
        "/music/playlists/p1/collaborators",
        {"userIds": ["u1"], "silent": True},
    ),
    (
        lambda c: c.resong({"songId": "s1"}),
        "POST",
        "/music/resong",
        {"songId": "s1"},
    ),
    (
        lambda c: c.play_event("s1"),
        "POST",
        "/music/play-event",
        {"songId": "s1"},
    ),
    (lambda c: c.room_media("r1"), "GET", "/chat/rooms/r1/media"),
    (
        lambda c: c.leave_room("r1", successor_id="u2"),
        "POST",
        "/chat/rooms/r1/leave",
        {"successorId": "u2"},
    ),
    (
        lambda c: c.set_room_music("r1", "f1"),
        "PUT",
        "/chat/rooms/r1/music",
        {"fileId": "f1"},
    ),
    (lambda c: c.room_call("r1"), "GET", "/calls/room/r1/vc"),
    (lambda c: c.song_detect_status("j1"), "GET", "/files/song-detect/j1"),
    (
        lambda c: c.send_message("r1", "hi", client_message_id="c1", replyTo="m0"),
        "POST",
        "/chat/messages",
        {
            "content": "hi",
            "roomId": "r1",
            "clientMessageId": "c1",
            "replyTo": "m0",
        },
    ),
    (
        lambda c: c.send_sticker(
            "c1", stickerUrl="https://cdn.v-storage.cloud/stickers/sticker_1.webp"
        ),
        "POST",
        "/chat/send-sticker",
        {
            "stickerUrl": "https://cdn.v-storage.cloud/stickers/sticker_1.webp",
            "clientMessageId": "c1",
        },
    ),
    (
        lambda c: c.discover_rooms("cats"),
        "GET",
        "/chat/discover",
        None,
        ["q=cats"],
    ),
    (lambda c: c.recommended_rooms(), "GET", "/chat/recommendations"),
    (lambda c: c.global_top(), "GET", "/chat/global-top"),
    (lambda c: c.chat_profile(), "GET", "/chat/profile"),
    (
        lambda c: c.open_private_chat("u2"),
        "POST",
        "/chat/private-chat",
        {"targetUserId": "u2"},
    ),
    (lambda c: c.saved_messages_room(), "POST", "/chat/saved-messages-room"),
    (
        lambda c: c.create_room_check(name="x"),
        "GET",
        "/chat/rooms/create-check",
        None,
        ["name=x"],
    ),
    (
        lambda c: c.stickers(2, 10),
        "GET",
        "/chat/stickers",
        None,
        ["page=2", "limit=10"],
    ),
    (lambda c: c.frequent_stickers(), "GET", "/chat/stickers/frequent"),
    (
        lambda c: c.popular_stickers(2, 5),
        "GET",
        "/chat/stickers/popular",
        None,
        ["page=2", "limit=5"],
    ),
    (
        lambda c: c.search_stickers("cat", 2, 5),
        "GET",
        "/chat/stickers/search",
        None,
        ["q=cat", "page=2", "limit=5"],
    ),
    (
        lambda c: c.use_sticker(stickerId="s1"),
        "POST",
        "/chat/stickers/use",
        {"stickerId": "s1"},
    ),
    (lambda c: c.refresh_feed(), "POST", "/files/refresh-feed"),
    (
        lambda c: c.presign_thumbnail(
            filename="t.jpg", mimeType="image/jpeg", fileSize=10
        ),
        "POST",
        "/files/presign-thumbnail",
        {"filename": "t.jpg", "mimeType": "image/jpeg", "fileSize": 10},
    ),
    (
        lambda c: c.cover_frames("f1", 2),
        "GET",
        "/files/f1/cover-frames",
        None,
        ["slide=2"],
    ),
    (
        lambda c: c.set_display_name("Neda"),
        "PUT",
        "/user/profile/display-name",
        {"displayName": "Neda"},
    ),
    (lambda c: c.chat_folders(), "GET", "/user/chat-folders"),
    (
        lambda c: c.set_chat_pins(["r1", "r1", "r2"]),
        "PUT",
        "/user/chat-pins",
        {"pinnedChatRoomIds": ["r1", "r2"]},
    ),
    (
        lambda c: c.reorder_chat_tabs(["t1", "t2"]),
        "PUT",
        "/user/chat-tabs/reorder",
        {"orderedTabIds": ["t1", "t2"]},
    ),
    (lambda c: c.referral(), "GET", "/user/referral"),
    (lambda c: c.themes_mine(), "GET", "/themes/mine"),
    (
        lambda c: c.search_artists("adele", 5),
        "GET",
        "/music/artists/search",
        None,
        ["q=adele", "limit=5"],
    ),
    (lambda c: c.follow_artist("a1"), "POST", "/music/artists/a1/follow"),
    (lambda c: c.unfollow_artist("a1"), "DELETE", "/music/artists/a1/follow"),
    (
        lambda c: c.artist_songs("a1", limit=5),
        "GET",
        "/music/artists/a1/songs",
        None,
        ["limit=5"],
    ),
    (
        lambda c: c.similar_songs("s1", 5),
        "GET",
        "/music/similar/s1",
        None,
        ["limit=5"],
    ),
    (
        lambda c: c.discover_shelves(limit=5),
        "GET",
        "/music/discover-shelves",
        None,
        ["limit=5"],
    ),
    (lambda c: c.notification_settings(), "GET", "/chat/notifications/settings"),
    (lambda c: c.general_online_users(), "GET", "/chat/online-general-users"),
    (
        lambda c: c.mark_messages_seen(["m1", "m1"], "r1"),
        "POST",
        "/chat/messages/mark-seen",
        {"messageIds": ["m1"], "roomId": "r1"},
    ),
    (
        lambda c: c.newer_messages("r1", "m9", 5),
        "GET",
        "/chat/messages/r1/newer",
        None,
        ["afterId=m9", "limit=5"],
    ),
    (
        lambda c: c.messages_around("m1", "m2", 10),
        "GET",
        "/chat/messages/m1/around/m2",
        None,
        ["limit=10"],
    ),
    (
        lambda c: c.search_room_messages(
            "r1", "hi", sender="u2", mentions_me=True, before="m9"
        ),
        "GET",
        "/chat/messages/r1/search",
        None,
        ["q=hi", "from=u2", "mentions=me", "before=m9"],
    ),
    (
        lambda c: c.message_date_anchor("r1", "2026-12-01"),
        "GET",
        "/chat/messages/r1/date-anchor",
        None,
        ["at=2026-12-01"],
    ),
    (
        lambda c: c.room_mentions("r1", after="m1", limit=50),
        "GET",
        "/chat/rooms/r1/mentions",
        None,
        ["after=m1", "limit=50"],
    ),
    (
        lambda c: c.check_mentions("r1", ["m1", "m1"]),
        "POST",
        "/chat/rooms/r1/mentions/check",
        {"messageIds": ["m1"]},
    ),
    (lambda c: c.room_hidden_from("r1"), "GET", "/chat/rooms/r1/hidden-from"),
    (
        lambda c: c.check_room_custom_id("r1", "cats"),
        "GET",
        "/chat/rooms/r1/custom-id-available",
        None,
        ["value=cats"],
    ),
    (lambda c: c.unread_rooms(), "GET", "/chat/rooms/unread-only"),
    (
        lambda c: c.rooms_with_unread(since="s1", full=True, limit=5),
        "GET",
        "/chat/rooms/with-unread",
        None,
        ["since=s1", "full=1", "limit=5"],
    ),
    (
        lambda c: c.mark_rooms_read(["r1", "r1"], scope="all"),
        "POST",
        "/chat/rooms/mark-read",
        {"roomIds": ["r1"], "scope": "all"},
    ),
    (lambda c: c.gif_status(), "GET", "/chat/gifs/status"),
    (
        lambda c: c.trending_gifs("p1"),
        "GET",
        "/chat/gifs/trending",
        None,
        ["limit=24", "pos=p1"],
    ),
    (
        lambda c: c.search_gifs("cat", "p1"),
        "GET",
        "/chat/gifs/search",
        None,
        ["q=cat", "limit=24", "pos=p1"],
    ),
    (
        lambda c: c.saved_gifs(20),
        "GET",
        "/chat/gifs/saved",
        None,
        ["limit=100", "offset=20"],
    ),
    (
        lambda c: c.followed_artists("c1"),
        "GET",
        "/music/artists/following",
        None,
        ["cursor=c1"],
    ),
    (
        lambda c: c.my_artists(5),
        "GET",
        "/music/artists/mine",
        None,
        ["limit=5"],
    ),
    (lambda c: c.liked_status("s1"), "GET", "/music/liked/s1/status"),
    (
        lambda c: c.artist_songs_by_name("adele", 2, 5),
        "GET",
        "/music/songs-by-artist",
        None,
        ["name=adele", "page=2", "limit=5"],
    ),
    (
        lambda c: c.music_play_counts(["a", "a", "b"]),
        "GET",
        "/music/play-counts",
        None,
        ["ids=a"],
    ),
    (
        lambda c: c.yt_search("cat", 5),
        "GET",
        "/music/yt/search",
        None,
        ["q=cat", "limit=5"],
    ),
    (lambda c: c.music_store_status(), "GET", "/music-store/status"),
    (
        lambda c: c.music_store_search("cat"),
        "GET",
        "/music-store/search",
        None,
        ["q=cat"],
    ),
    (
        lambda c: c.profile_music_browse("cat", 2),
        "GET",
        "/user/profile/music/browse",
        None,
        ["q=cat", "page=2"],
    ),
    (
        lambda c: c.report_context("u1"),
        "GET",
        "/user/u1/report-context",
    ),
    (
        lambda c: c.set_chat_display_name("Neda"),
        "POST",
        "/chat/profile/display-name",
        {"displayName": "Neda"},
    ),
    (
        lambda c: c.delete_private_chat("r1", True),
        "DELETE",
        "/chat/private/r1",
        None,
        ["deleteForBoth=true"],
    ),
    (
        lambda c: c.remove_attachment("m1", "https://x/a.jpg"),
        "POST",
        "/chat/messages/m1/attachments/remove",
        {"url": "https://x/a.jpg"},
    ),
    (
        lambda c: c.presign_chat_thumbnail("t.jpg", "image/jpeg", 3),
        "POST",
        "/chat/media/presign-thumbnail",
        {"filename": "t.jpg", "mimeType": "image/jpeg", "fileSize": 3},
    ),
    (
        lambda c: c.save_sticker_url("https://x/s.webp"),
        "POST",
        "/chat/stickers/save-url",
        {"url": "https://x/s.webp"},
    ),
    (lambda c: c.save_gif("g1"), "POST", "/chat/gifs/saved", {"gifId": "g1"}),
    (lambda c: c.unsave_gif("g1"), "DELETE", "/chat/gifs/saved/g1"),
    (
        lambda c: c.send_gif(
            "r1",
            "g1",
            reply_to="m0",
            temp_id="tmp-1",
            caption="hi",
            client_message_id="c1",
        ),
        "POST",
        "/chat/gifs/send",
        {
            "roomId": "r1",
            "gifId": "g1",
            "clientMessageId": "c1",
            "replyTo": "m0",
            "tempId": "tmp-1",
            "caption": "hi",
        },
    ),
    (
        lambda c: c.report_gif("g1", "spam"),
        "POST",
        "/chat/gifs/report",
        {"gifId": "g1", "reason": "spam"},
    ),
    (lambda c: c.update_activity(), "PUT", "/user/activity"),
    (
        lambda c: c.set_profile_emoji("cat"),
        "PUT",
        "/user/profile/emoji",
        {"profileEmoji": "cat"},
    ),
    (
        lambda c: c.set_profile_music("f1"),
        "PUT",
        "/user/profile/music",
        {"fileId": "f1"},
    ),
    (lambda c: c.remove_profile_music(), "DELETE", "/user/profile/music"),
    (
        lambda c: c.create_chat_folder("Work"),
        "POST",
        "/user/chat-folders",
        {"name": "Work"},
    ),
    (
        lambda c: c.update_chat_folder("f1", "New"),
        "PUT",
        "/user/chat-folders/f1",
        {"name": "New"},
    ),
    (
        lambda c: c.reorder_chat_folders(["a", "a", "b"]),
        "PUT",
        "/user/chat-folders/reorder",
        {"orderedFolderIds": ["a", "b"]},
    ),
    (lambda c: c.delete_chat_folder("f1"), "DELETE", "/user/chat-folders/f1"),
    (
        lambda c: c.vaslers("u1", 2),
        "GET",
        "/user/u1/vaslers",
        None,
        ["page=2"],
    ),
    (lambda c: c.vasling("u1"), "GET", "/user/u1/vasling", None, ["page=1"]),
    (
        lambda c: c.user_vasls("u1", 2, "video"),
        "GET",
        "/user/u1/vasls",
        None,
        ["page=2", "type=video"],
    ),
    (
        lambda c: c.toggle_vasler("u1", True),
        "POST",
        "/user/u1/vasler",
        {"follow": True},
    ),
    (lambda c: c.remove_vasler("u1"), "DELETE", "/user/vaslers/u1"),
    (lambda c: c.message_exceptions(), "GET", "/user/privacy/message-exceptions"),
    (
        lambda c: c.clear_message_exceptions("calls"),
        "DELETE",
        "/user/privacy/message-exceptions",
        None,
        ["list=calls"],
    ),
    (
        lambda c: c.regenerate_referral(),
        "POST",
        "/user/referral/regenerate",
    ),
    (
        lambda c: c.report_room("r1", "spam"),
        "POST",
        "/user/report-room/r1",
        {"reason": "spam"},
    ),
    (
        lambda c: c.set_active_theme("t1"),
        "PUT",
        "/themes/active",
        {"id": "t1"},
    ),
    (
        lambda c: c.download_links(["a", "a", "b"]),
        "POST",
        "/music/download-links",
        {"fileIds": ["a", "b"]},
    ),
    (
        lambda c: c.friends_listening(["u1"]),
        "POST",
        "/music/friends-listening",
        {"friendIds": ["u1"]},
    ),
    (
        lambda c: c.mutual_vaslers_listening(),
        "GET",
        "/music/mutual-vaslers-listening",
    ),
    (lambda c: c.listen_along("s1"), "GET", "/music/listen-along/s1"),
    (
        lambda c: c.my_lyrics_submissions("s1"),
        "GET",
        "/music/lyrics/s1/submissions/mine",
    ),
    (
        lambda c: c.withdraw_lyrics_submission("sub1"),
        "DELETE",
        "/music/lyrics/submissions/sub1",
    ),
    (
        lambda c: c.yt_import("v1"),
        "POST",
        "/music/yt/import",
        {"videoId": "v1"},
    ),
    (lambda c: c.yt_import_status("j1"), "GET", "/music/yt/import/j1"),
    (lambda c: c.music_store_job("j1"), "GET", "/music-store/jobs/j1"),
    (
        lambda c: c.cover_frame("f1", 0, 1500),
        "POST",
        "/files/f1/cover-frame",
        {"slideIndex": 0, "atMs": 1500},
    ),
    (
        lambda c: c.set_feed_pref("f1", "more"),
        "POST",
        "/feed-prefs/files/f1",
        {"pref": "more"},
    ),
    (lambda c: c.clear_file_feed_pref("f1"), "DELETE", "/feed-prefs/files/f1"),
    (
        lambda c: c.mute_author("u1", "f1"),
        "POST",
        "/feed-prefs/authors/u1",
        {"fileId": "f1"},
    ),
    (lambda c: c.unmute_author("u1"), "DELETE", "/feed-prefs/authors/u1"),
    (
        lambda c: c.start_video_edit("k1", {"trim": 1}),
        "POST",
        "/files/video-edit",
        {"key": "k1", "edit": {"trim": 1}},
    ),
    (lambda c: c.video_edit_status("j1"), "GET", "/files/video-edit/j1"),
    (lambda c: c.cancel_video_edit("j1"), "DELETE", "/files/video-edit/j1"),
    (
        lambda c: c.check_chat_display_name("Neda"),
        "GET",
        "/chat/profile/check-name/Neda",
    ),
    (
        lambda c: c.search_chat_users("Neda"),
        "GET",
        "/chat/users/search",
        None,
        ["q=Neda"],
    ),
    (
        lambda c: c.room_preview("music-lovers"),
        "GET",
        "/chat/rooms/preview/music-lovers",
    ),
    (
        lambda c: c.common_rooms("u1"),
        "GET",
        "/chat/common-rooms/u1",
        None,
        ["limit=30"],
    ),
    (
        lambda c: c.room("r1", members_page=2, members_limit=1),
        "GET",
        "/chat/rooms/r1/info",
        None,
        ["membersPage=2", "membersLimit=1"],
    ),
    (
        lambda c: c.private_chat_summary("u1"),
        "GET",
        "/chat/private-with/u1/shared-summary",
    ),
    (
        lambda c: c.check_display_name("Neda"),
        "GET",
        "/user/profile/check-name/Neda",
    ),
    (lambda c: c.theme_by_code("abc"), "GET", "/themes/code/abc"),
    (lambda c: c.delete_theme("t1"), "DELETE", "/themes/t1"),
    (lambda c: c.share_theme("t1"), "POST", "/themes/t1/share"),
    (lambda c: c.unshare_theme("t1"), "DELETE", "/themes/t1/share"),
    (lambda c: c.artist("a1"), "GET", "/music/artists/a1"),
    (
        lambda c: c.artist_album("a1", "LP"),
        "GET",
        "/music/artists/a1/albums/LP",
    ),
    (
        lambda c: c.music_rec_shelves(limit=5),
        "GET",
        "/music-rec/shelves",
        None,
        ["limit=5"],
    ),
    (
        lambda c: c.delete_room_photo("r1", "p1"),
        "DELETE",
        "/chat/rooms/r1/photos/p1",
    ),
    (
        lambda c: c.set_main_room_photo("r1", "p1"),
        "POST",
        "/chat/rooms/r1/photos/p1/main",
    ),
    (lambda c: c.remove_room_avatar("r1"), "DELETE", "/chat/rooms/r1/avatar"),
    (lambda c: c.remove_room_banner("r1"), "DELETE", "/chat/rooms/r1/banner"),
    (
        lambda c: c.set_room_hidden_from(
            "r1", "u1", "range", from_="2026-11-28T00:00:00Z"
        ),
        "PUT",
        "/chat/rooms/r1/hidden-from/u1",
        {"mode": "range", "from": "2026-11-28T00:00:00Z", "to": None},
    ),
    (
        lambda c: c.delete_profile_photo("p1"),
        "DELETE",
        "/user/profile/photos/p1",
    ),
    (
        lambda c: c.set_main_profile_photo("p1"),
        "POST",
        "/user/profile/photos/p1/main",
    ),
    (
        lambda c: c.remove_profile_avatar(),
        "DELETE",
        "/user/profile/avatar",
    ),
    (
        lambda c: c.remove_profile_background(),
        "DELETE",
        "/user/profile/background",
    ),
    (
        lambda c: c.feed_prefs("like", "p1", 10),
        "GET",
        "/feed-prefs",
        None,
        ["type=like", "limit=10", "before=p1"],
    ),
    (lambda c: c.delete_feed_pref_entry("x1"), "DELETE", "/feed-prefs/x1"),
    (
        lambda c: c.clear_feed_prefs(["like", "like", "author"]),
        "DELETE",
        "/feed-prefs",
        None,
        ["types=like"],
    ),
]


def test_new_session_routes():
    for case in CASES:
        func, method, path = case[:3]
        body = case[3] if len(case) > 3 else None
        query = case[4] if len(case) > 4 else None
        _assert(_call(func), method, path, body, query)


def test_accept_game_posts_an_empty_body():
    _assert(_call(lambda c: c.accept_game("m1")), "POST", "/chat/games/m1/accept", {})


def test_send_sticker_reuses_temp_id_or_generates_a_client_message_id():
    session = FakeSession(
        [FakeResponse(200, {"data": {}}), FakeResponse(200, {"data": {}})]
    )
    client = SessionClient("t", session=session)
    url = "https://cdn.v-storage.cloud/stickers/sticker_1.webp"

    client.send_sticker(stickerUrl=url, tempId="tmp-1")
    client.send_sticker(stickerUrl=url)

    reused = json.loads(session.calls[0]["data"])
    generated = json.loads(session.calls[1]["data"])
    assert reused["stickerUrl"] == url
    assert generated["stickerUrl"] == url
    assert reused["clientMessageId"] == "tmp-1"
    assert str(UUID(generated["clientMessageId"])) == generated["clientMessageId"]


def test_send_message_generates_a_client_message_id():
    call = _call(lambda c: c.send_message("r1", "hi"))

    body = json.loads(call["data"])
    assert body["roomId"] == "r1"
    assert body["content"] == "hi"
    assert str(UUID(body["clientMessageId"])) == body["clientMessageId"]


def test_schedule_message_serialises_datetime_and_generates_client_id():
    call = _call(
        lambda c: c.schedule_message(
            "r1",
            send_at=datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc),
            content="hi",
        )
    )

    body = json.loads(call["data"])
    assert body["sendAt"] == "2026-12-01T10:00:00+00:00"
    assert str(UUID(body["clientId"])) == body["clientId"]
    assert body["roomId"] == "r1"
    assert body["content"] == "hi"


def test_schedule_message_rejects_reserved_extra_fields():
    with pytest.raises(TypeError, match="roomId"):
        _call(
            lambda c: c.schedule_message(
                "r1", send_at="2026-12-01T10:00:00Z", roomId="r2"
            )
        )

    call = _call(
        lambda c: c.schedule_message("r1", send_at="2026-12-01T10:00:00Z", newField=1)
    )
    assert json.loads(call["data"])["newField"] == 1


def test_send_file_posts_one_file_with_its_form_fields():
    call = _call(
        lambda c: c.send_file(
            b"IMG",
            room_id="r1",
            filename="a.jpg",
            description="hi",
            reply_to={"id": "m1"},
            width=2,
            spoiler=True,
        )
    )

    assert call["method"] == "POST"
    assert call["url"].endswith("/chat/send-file")
    assert call["files"]["file"] == ("a.jpg", b"IMG", "image/jpeg")
    assert call["data"] == {
        "roomId": "r1",
        "description": "hi",
        "replyTo": '{"id":"m1"}',
        "width": "2",
        "spoiler": "true",
    }
    assert call["timeout"] == 120


def test_send_file_rejects_undocumented_form_fields():
    client = SessionClient("t", session=FakeSession())

    with pytest.raises(TypeError):
        client.send_file(b"IMG", room_id="r1", unsupported="x")


def test_send_voice_posts_duration_and_client_message_id():
    call = _call(lambda c: c.send_voice(b"WAV", room_id="r1", duration=1200))

    assert call["url"].endswith("/chat/send-voice")
    assert call["files"]["file"] == ("voice-message.webm", b"WAV", "audio/webm")
    assert call["data"]["roomId"] == "r1"
    assert call["data"]["description"] == "Voice message"
    assert call["data"]["duration"] == "1200"
    assert str(UUID(call["data"]["clientMessageId"])) == call["data"]["clientMessageId"]


def test_send_voice_keeps_a_path_filename_and_mime(tmp_path):
    path = tmp_path / "note.wav"
    path.write_bytes(b"WAV")

    call = _call(lambda c: c.send_voice(path, room_id="r1"))

    assert call["files"]["file"] == ("note.wav", b"WAV", "audio/wav")


def test_send_voice_uses_audio_mime_for_a_webm_path(tmp_path):
    path = tmp_path / "voice.webm"
    path.write_bytes(b"WEBM")

    call = _call(lambda c: c.send_voice(path, room_id="r1"))

    assert call["files"]["file"] == ("voice.webm", b"WEBM", "audio/webm")


def test_send_video_note_posts_its_duration():
    call = _call(lambda c: c.send_video_note(b"VID", room_id="r1", duration=900))

    assert call["url"].endswith("/chat/send-video-note")
    assert call["files"]["file"] == ("video-note.webm", b"VID", "video/webm")
    assert call["data"]["duration"] == "900"
    assert "replyTo" not in call["data"]


def test_song_detect_posts_the_clip_as_multipart():
    call = _call(lambda c: c.song_detect(b"RIFF", filename="clip.wav"))

    assert call["method"] == "POST"
    assert call["url"].endswith("/files/song-detect")
    assert call["files"]["clip"][0] == "clip.wav"
    assert call["files"]["clip"][1] == b"RIFF"
    assert call["data"] is None


def test_notifications_helper_reuses_the_list_envelope():
    call = _call(lambda c: c.mentions_and_comments(limit=2))
    _assert(call, "GET", "/notifications/mentions_comments", None, ["limit=2"])


def test_common_rooms_forwards_cursor_and_limit():
    call = _call(lambda c: c.common_rooms("u1", cursor="c1", limit=10))

    _assert(
        call,
        "GET",
        "/chat/common-rooms/u1",
        None,
        ["limit=10", "cursor=c1"],
    )


def test_report_user_builds_the_report_dialog_body():
    call = _call(
        lambda c: c.report_user(
            "u1",
            "spam",
            category="spam",
            message_ids=["m1"],
            room_id="r1",
            attach_recent_dm=True,
            source="chat",
        )
    )

    _assert(
        call,
        "POST",
        "/user/u1/report",
        {
            "reason": "spam",
            "category": "spam",
            "messageIds": ["m1"],
            "roomId": "r1",
            "attachRecentDm": True,
            "source": "chat",
        },
    )


def test_report_user_omits_a_room_without_messages():
    call = _call(lambda c: c.report_user("u1", "spam", room_id="r1"))

    _assert(call, "POST", "/user/u1/report", {"reason": "spam"})


def test_public_playlist_uses_its_owner_and_id_path():
    call = _call(lambda c: c.public_playlist("u1", "p1"))
    _assert(call, "GET", "/music/playlists/public/u1/p1")


def test_chat_image_copy_returns_blob_bytes():
    response = FakeResponse(200, content=b"IMG")
    session = FakeSession([response])
    client = SessionClient("t", session=session)
    url = "https://cdn.v-storage.cloud/chat-files/123/photo.png"

    assert client.chat_image_copy(url) == b"IMG"
    call = session.last_call
    assert call["method"] == "GET"
    assert call["url"].endswith(f"/chat/image-copy?u={quote(url, safe='')}")
    assert call["stream"] is True
    assert response.closed is True


def test_file_source_returns_the_blob_body():
    response = FakeResponse(200, content=b"RIFFdata")
    session = FakeSession([response])
    client = SessionClient("t", session=session)

    assert client.file_source("f1", slide=2) == b"RIFFdata"
    call = session.last_call
    assert call["method"] == "GET"
    assert call["url"].endswith("/files/f1/source?slide=2")
    assert call["stream"] is True
    assert response.closed is True


def test_room_omits_paging_by_default_but_sends_an_explicit_page():
    session = FakeSession(
        [FakeResponse(200, {"data": {}}), FakeResponse(200, {"data": {}})]
    )
    client = SessionClient("t", session=session)

    client.room("r1")
    client.room("r1", members_page=1)

    assert "membersPage" not in session.calls[0]["url"]
    assert "membersLimit" not in session.calls[0]["url"]
    assert "membersPage=1" in session.calls[1]["url"]
    assert "membersLimit" not in session.calls[1]["url"]


@pytest.mark.parametrize(
    ("call", "method", "path", "files", "timeout"),
    [
        (
            lambda c: c.upload_room_avatar("r1", b"IMG", filename="room.png"),
            "PUT",
            "/chat/rooms/r1/avatar",
            {"avatar": ("room.png", b"IMG", "image/png")},
            90,
        ),
        (
            lambda c: c.upload_room_banner("r1", b"IMG", filename="banner.jpg"),
            "PUT",
            "/chat/rooms/r1/banner",
            {"banner": ("banner.jpg", b"IMG", "image/jpeg")},
            90,
        ),
        (
            lambda c: c.upload_profile_avatar(b"IMG", filename="me.png"),
            "PUT",
            "/user/profile/avatar",
            {"avatar": ("me.png", b"IMG", "image/png")},
            90,
        ),
        (
            lambda c: c.upload_profile_background(b"IMG", filename="bg.webp"),
            "PUT",
            "/user/profile/background",
            {"background": ("bg.webp", b"IMG", "image/webp")},
            90,
        ),
        (
            lambda c: c.upload_gif(b"GIF89a", filename="cat.gif"),
            "POST",
            "/chat/gifs/upload",
            {"file": ("cat.gif", b"GIF89a", "image/gif")},
            120,
        ),
    ],
    ids=["room-avatar", "room-banner", "profile-avatar", "profile-background", "gif"],
)
def test_multipart_upload_sends_one_file(call, method, path, files, timeout):
    request = _call(call)

    assert request["method"] == method
    assert request["url"].endswith(path)
    assert request["files"] == files
    assert request["data"] is None
    assert request["timeout"] == timeout


@pytest.mark.parametrize(
    ("call", "body"),
    [
        (
            lambda c: c.replace_file_media(
                "f1",
                key="uploads/new.png",
                mimeType="image/png",
                originalName="new.png",
                slideIndex=0,
                reason="replace",
            ),
            {
                "key": "uploads/new.png",
                "mimeType": "image/png",
                "originalName": "new.png",
                "slideIndex": 0,
                "reason": "replace",
            },
        ),
        (
            lambda c: c.replace_file_media(
                "f1",
                mimeType="video/mp4",
                originalName="clip.mp4",
                slideIndex=1,
                reason="cover",
                thumbnailKey="uploads/cover.jpg",
                coverAtMs=1500,
            ),
            {
                "mimeType": "video/mp4",
                "originalName": "clip.mp4",
                "slideIndex": 1,
                "reason": "cover",
                "thumbnailKey": "uploads/cover.jpg",
                "coverAtMs": 1500,
            },
        ),
    ],
    ids=["replace", "cover"],
)
def test_replace_file_media_puts_the_app_body(call, body):
    _assert(_call(call), "PUT", "/files/f1/media", body)


def test_update_chat_folder_accepts_name_and_room_ids():
    call = _call(
        lambda c: c.update_chat_folder("f1", "New", room_ids=["r1", "r1", "r2"])
    )

    _assert(
        call,
        "PUT",
        "/user/chat-folders/f1",
        {"name": "New", "roomIds": ["r1", "r2"]},
    )


def test_update_chat_folder_can_update_rooms_only():
    call = _call(lambda c: c.update_chat_folder("f1", room_ids=["r1"]))

    _assert(call, "PUT", "/user/chat-folders/f1", {"roomIds": ["r1"]})


def test_update_chat_folder_requires_a_change():
    session = FakeSession()
    client = SessionClient("t", session=session)

    with pytest.raises(ValueError, match="name or room_ids"):
        client.update_chat_folder("f1")

    assert session.calls == []


@pytest.mark.parametrize("reason", ["replace", "crop"])
def test_replace_file_media_requires_a_key_before_request(reason):
    session = FakeSession()
    client = SessionClient("t", session=session)

    with pytest.raises(ValueError, match="requires key"):
        client.replace_file_media("f1", reason=reason, mimeType="image/png")

    assert session.calls == []
