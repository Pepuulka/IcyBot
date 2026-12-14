<div align="center">
  <img src="assets/banner.svg" alt="vasl-sdk — Python client for vasl.social" width="100%">
</div>

<h1 align="center">vasl-sdk</h1>

<p align="center">
  <strong>The Python client for Vasl — from your first request to an always-on bot.</strong><br>
  Two API surfaces, 358 methods, realtime chat, uploads, room moderation and a bot framework in one clean package.
</p>

<p align="center">
  <a href="#install"><img alt="Python 3.9+" src="https://img.shields.io/badge/python-3.9%2B-3776AB?style=flat-square&logo=python&logoColor=white"></a>
  <a href="https://github.com/TahaPsycho/vasl-lib/releases"><img alt="version 0.2.0" src="https://img.shields.io/badge/version-0.2.0-8B5CF6?style=flat-square"></a>
  <a href="https://github.com/TahaPsycho/vasl-lib/actions/workflows/ci.yml"><img alt="CI passing" src="https://img.shields.io/badge/CI-passing-2EA043?style=flat-square&logo=githubactions&logoColor=white"></a>
  <a href="#tests-and-development"><img alt="270 tests passing" src="https://img.shields.io/badge/tests-270%20passing-2EA043?style=flat-square&logo=pytest&logoColor=white"></a>
  <a href="#tests-and-development"><img alt="ruff clean" src="https://img.shields.io/badge/lint-ruff%20clean-261230?style=flat-square"></a>
  <a href="#realtime"><img alt="Socket.IO realtime" src="https://img.shields.io/badge/socket.io-realtime-010101?style=flat-square&logo=socketdotio&logoColor=white"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-3B82F6?style=flat-square"></a>
</p>

<p align="center">
  <a href="#install">Install</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#two-api-surfaces">Two API surfaces</a> ·
  <a href="#bots">Bots</a> ·
  <a href="#endpoint-map">Endpoint map</a> ·
  <a href="README.md">فارسی</a>
</p>

<div align="center">
  <sub><b>270</b> offline tests · <b>358</b> methods · <b>2</b> API surfaces · <b>1</b> required dependency · <b>0</b> credentials needed to test</sub>
</div>

```python
from vasl import SessionClient

client = SessionClient()                        # token from VASL_TOKEN
print(client.me()["displayName"])               # profile
client.send_message("room_id", "hello from vasl-sdk")
```

> [!NOTE]
> This is an **unofficial** project and is not affiliated with the Vasl team. `DevClient` targets the official developer API (`/api/v1`). `SessionClient` targets the same internal API the web and mobile apps use; it has no official documentation and may change without notice. For production integrations, `DevClient` is the more stable choice.

---

| 🚀 Start | 🧰 Reference | 📦 Project |
|:---|:---|:---|
| [Install](#install) · [Quick start](#quick-start)<br>[Authentication](#authentication)<br>[Examples](#examples) | [Two API surfaces](#two-api-surfaces)<br>[DevClient](#devclient) · [SessionClient](#sessionclient)<br>[Realtime](#realtime) · [Bots](#bots)<br>[Room moderation](#room-and-channel-moderation)<br>[File uploads](#file-uploads) | [Endpoint map](#endpoint-map)<br>[HMAC signing](#hmac-signing-level-2)<br>[Errors and retries](#errors-retries-and-rate-limits)<br>[Tests and development](#tests-and-development)<br>[Security](#security-and-limitations)<br>[FAQ](#faq) |

---

## Why vasl-sdk?

| Feature | What it gives you |
|:---|:---|
| ⚡ **Zero-friction start** | Hand it a key or a token and go; auth, errors, retries and pagination are already solved. |
| 🧩 **One package, two worlds** | The official API for stability, the app API for chat, music and uploads — separate clients, no token mix-ups. |
| 🤖 **A real bot, not a demo** | Cooldowns, admin roles, self-message filtering, reconnects and per-handler error isolation are built in. |
| 🛡 **Predictable by design** | Typed errors, automatic HMAC signing, retries only where they are safe, and full respect for `Retry-After`. |

---

## Install

```bash
git clone https://github.com/TahaPsycho/vasl-lib.git
cd vasl-lib

python -m pip install -e .              # lightweight core
python -m pip install -e ".[realtime]"  # + socket and bot framework
```

- Python **3.9+**
- Only required dependency: `requests`
- Socket and bots: `python-socketio[client]` (optional)
- Development: `python -m pip install -e ".[dev]"` (pytest + ruff)

> [!TIP]
> The command above installs from source. Afterwards both `import vasl` and the `vasl` command are available. On Windows, use `python -m vasl` if the script is not on `PATH`.

---

## Two API surfaces

| Surface | Client | Auth | Best for |
|:---|:---|:---|:---|
| Official developer API (`/api/v1`) | `DevClient` | `vsk_live_...` key — bearer or HMAC-signed | Authorized bots, data tools, stable integrations |
| Internal app API (`/api`) | `SessionClient` | Session JWT | Personal clients, chat bots, uploads, music |
| Socket (`wss://ws.vasl.social`) | `Realtime` | Same session JWT | Live messages, typing, voice signaling |

```mermaid
flowchart LR
    app["App · Bot · Tool"] --> sdk["vasl-sdk"]
    sdk --> dev["DevClient<br/>/api/v1"]
    sdk --> ses["SessionClient<br/>/api"]
    sdk --> rt["Realtime<br/>Socket.IO"]
    dev --> vasl["vasl.social"]
    ses --> vasl
    rt --> vasl
```

The two token realms are deliberately separate: a session token is rejected on `/api/v1` with `session_token_not_accepted`, and an API key is not accepted on the legacy `/api` routes. The SDK keeps that separation.

---

## Authentication

### 1) Developer API key

Create one in the app under **Settings → Account → Developer**, or at [vasl.social/developers](https://vasl.social/developers). The key is shown only once.

```python
from vasl import DevClient

api = DevClient("vsk_live_<keyid>_<secret>")              # level 1 — bearer
api = DevClient("vsk_live_<keyid>_<secret>", signed=True)  # level 2+ — HMAC
```

Or set `VASL_API_KEY` and let `DevClient()` pick it up.

### 2) Session token from the browser

1. Sign in to `vasl.social`
2. Open DevTools → Application → Local Storage → `https://vasl.social`
3. Copy the value of `vasl_jwt_token`

```python
from vasl import SessionClient

client = SessionClient("eyJhbGciOi...")
```

### 3) Display name + password

```python
from vasl import SessionClient

client = SessionClient()
client.login("my_name", "my_password")  # solves the Cap PoW captcha if CAPTCHA_REQUIRED is returned
print(client.user_id)
```

The captcha solver is also available on its own:

```python
from vasl import solve_captcha

cap_token = solve_captcha()
```

| Environment variable | Used by |
|:---|:---|
| `VASL_API_KEY` | `DevClient` |
| `VASL_TOKEN` | `SessionClient` and `Realtime` |
| `VASL_API_ORIGIN` / `VASL_WS_URL` | Mirror host or staging environment |

> [!WARNING]
> A token is a password. Never put one in source control, logs or client-side code. The library stores no credentials itself; only the CLI writes a token to `~/.config/vasl/credentials.json` with `0600` permissions.

---

## Quick start

### With an API key

```python
from vasl import DevClient

api = DevClient()                 # reads VASL_API_KEY
print(api.me())                   # level, scopes, remaining quota

for track in api.search.tracks(artist="Shajarian", limit=5):
    print(track.get("name"), track.get("id"))
```

### With a session token

```python
from vasl import SessionClient

client = SessionClient()          # reads VASL_TOKEN
print(client.me()["displayName"])

songs = client.music_search("Ye Roozi", limit=5)
url = client.playable_url(songs[0])
client.download(url, "downloads/ye-roozi.mp3")
```

### Examples

| Example | What it shows |
|:---|:---|
| [`01_devapi_quickstart.py`](examples/01_devapi_quickstart.py) | Search, posts, music and chat through the official API |
| [`02_session_and_music.py`](examples/02_session_and_music.py) | Profile, music search and file download |
| [`03_upload.py`](examples/03_upload.py) | The full presign → PUT → finalize flow |
| [`04_chat_bot.py`](examples/04_chat_bot.py) | A complete bot with commands, aliases and error handling |
| [`05_socket_events.py`](examples/05_socket_events.py) | Connect to the socket and print live events |

---

## DevClient

The official API client. Every search needs at least one **anchor** filter (`artist`, `album`, `genre`, `tags`, `uploader`, `uploaded_after`/`before`).

```python
from vasl import DevClient, PermissionDeniedError, RateLimitError

api = DevClient("vsk_live_..._...")  # level 2+ → signed=True

print(api.me())        # level, scopes, quota
print(api.limits())    # allowed rate
print(api.health())

tracks = api.search.tracks(artist="Shajarian", limit=10)
users = api.search.users(q="ali")
rooms = api.search.rooms(tags=["music"])

post = api.vasls.get("6aa67d9b5f5ebb88e9552819")
api.vasls.like(post["id"])
api.vasls.comment(post["id"], "hello!")

print(api.music.genres())
print(api.music.track("track_id"))
print(api.music.playlists())

api.users.update_me(bio="new bio")            # only bio and telegram are writable
api.chat.send("room_id", "hello from a bot")  # requires chat.bot

for item in api.paginate("/vasls", limit=50):
    ...
```

Rate limits by key level: **60 / 300 / 1200 / 6000** requests per minute for levels 1 through 4.

Scopes are chosen when the key is created: `search.read`, `vasls.read/write`, `music.read/write`, `playlists.read/write`, `users.read/write`, `social.read/write`, `chat.read`, `chat.bot`, `feed.read`, `notifications.read`, `upload.write`, and more.

---

## SessionClient

The same API the web and mobile apps use: profile, feed, chat, uploads and music.

```python
from vasl import SessionClient

client = SessionClient(token="eyJ...")

print(client.me())
print(client.user_id)                       # JWT claim, no network call
print(client.public_rooms())
client.join_room("room_id")
print(client.room_messages("room_id")[:5])
print(client.feed()[:3])

songs = client.music_search("Ye Roozi", limit=5)
client.download(client.playable_url(songs[0]), "song.mp3")

print(client.ice_servers())                 # TURN/STUN for voice
print(client.app_config())
print(client.vpoints_balance())
```

Other useful methods: `auth_session()`, `sessions()`, `revoke_session()`, `change_password()`, `user_by_mention()`, `file()`, `share_link()`, `delete_file()`, `liked_files()`, `notifications()`.

`change_password` takes the new password first; the current password is optional:

```python
client.change_password("new-pass", current_password="old-pass")
client.change_password("new-pass", sign_out_others=False)
```

`old_password=` is the legacy name for `current_password`; do not pass both with different values.

---

## Realtime

```python
from vasl import Realtime, SessionClient

client = SessionClient()  # reads VASL_TOKEN
rt = Realtime(token_provider=lambda: client.token, logger=print)

@rt.on("new-message")
def on_message(message):
    print(message["roomId"], message["content"])

@rt.on_ready()
def ready():
    print("subscribed:", rt.rooms)

rt.connect()                  # join-chat + replay room subscriptions after reconnect
rt.subscribe("room_id")       # new-message starts flowing after this ack
rt.send_message("room_id", "hello")
rt.typing("room_id")
rt.run_forever()
```

What the client handles for you:

- Signs the `Authorization` header on the socket handshake
- Sends `join-chat` and `chat:room:messages-init`; subscriptions are connection-bound and replayed after every reconnect
- Keeps a default 1.5-second gap between sends (the server freezes spammy accounts)
- Pulls a fresh token from `token_provider` on every reconnect
- Ignores internal events during dispatch and sets `rt.frozen` when the account is frozen or banned

Voice events (`vc:*`, `rtc:*`) can be consumed, but Opus/RTP media playback and capture are not implemented in this release and are out of scope.

---

## Bots

```python
from vasl import VaslBot

bot = VaslBot(
    display_name="my_bot",
    password="...",     # or token="eyJ..."
    rooms="auto",       # discover the account's rooms
    prefix=".",
    logger=print,
)

@bot.command("ping", description="health check")
def ping(ctx):
    ctx.reply("pong 🏓")

@bot.command("echo", aliases=("e",), cooldown=3)
def echo(ctx):
    ctx.reply(" ".join(ctx.args))

@bot.command("ban", admin_only=True, deny_message="admins only")
def ban(ctx):
    ctx.ban(ctx.args[0], reason=" ".join(ctx.args[1:]))

@bot.on_message
def every_message(message):
    print(message.sender_name, message.content)

bot.run()
```

Inside `ctx` you get `ctx.message` (raw payload plus normalized fields), `ctx.room_id`, `ctx.sender_id`, `ctx.args`, `ctx.text`, `ctx.client` and `ctx.reply()`.

The framework checks the token at startup and logs in again with the password if it is rejected, joins rooms before subscribing, isolates handler errors, applies per-user and per-command cooldowns, respects the configured room list, ignores its own messages, and resolves admin roles fail-closed.

> [!NOTE]
> If the token expires while the bot is running, restart it. For short-lived tokens, use display name + password so the bot can log in again automatically.

---

## Room and channel moderation

These are the same endpoints the web/mobile admin panel calls. The server decides who may act (owner/admin); unauthorized calls raise the server's error and the library does not swallow it.

**Room IDs:** these endpoints take a `roomId` (`room_4fbr...`), not the Mongo `_id` (`6a7488...`) that also appears in `my_rooms()`. The `_id` form returns 404.

`room()` only requests a member page when you pass `members_page`; `members_limit` sets its size, and they travel as `membersPage`/`membersLimit`.

```python
from vasl import SessionClient

client = SessionClient()

client.kick_user(room_id, user_id)
client.ban_user(room_id, user_id, reason="spam")
client.mute_user(room_id, user_id, duration="10m")           # mutedAll
client.restrict_user(room_id, user_id, ["text", "images"])   # block text and images
client.promote_admin(room_id, user_id)                        # server default permissions
client.set_room_read_only(room_id, True)                      # channel mode: admins post
client.pin_message(room_id, message_id)
```

Durations are human-readable: `"30s"`, `"10m"`, `"1h30m"`, `"2d"`, `"2 days"`, `"permanent"`. `None`/`0`/`"permanent"` mean permanent and `durationSec` is omitted. Persian and Arabic-Indic digits are normalized too. The allowed restriction keys live in `RESTRICTIONS`; `mutedAll` is a full mute.

```python
@bot.command("mute", admin_only=True)
def mute(ctx):
    ctx.mute(ctx.args[0], duration=ctx.args[1] if len(ctx.args) > 1 else None)

@bot.command("owner", owner_only=True)
def owner_only(ctx):
    ctx.require_admin()  # manual check inside the handler
```

`admin_only`/`owner_only` read the **sender's** role, not the bot's, and cache the result for `role_cache_ttl` seconds (60 by default). If the role cannot be resolved, the command does not run. `ctx` shortcuts include `kick`, `ban`, `unban`, `mute`, `unmute`, `restrict`, `unrestrict`, `promote`, `demote`, `pin` and `unpin`.

Voice moderation lives on `Realtime`:

```python
rt.vc_mute_all(room_id)
rt.vc_unmute_all(room_id)
rt.vc_mod_mute(room_id, user_id, mute=True)
rt.vc_mod_kick(room_id, user_id)
rt.vc_mod_media_off(room_id, user_id, "screen")   # camera | screen
rt.vc_set_media_policy(room_id, cam_policy="admins", scr_policy="everyone")
rt.vc_set_mute_newcomers(room_id, on=True)
```

The following events are delivered when moderation is applied to the current user: `room-banned`, `you-were-removed`, `room-deleted`, `vc:kicked`, `vc:force-muted`, `vc:media-forced-off` (the `MODERATION_EVENTS` constant). Subscribe with `@bot.event("vc:kicked")` or `rt.add_handler`.

<details>
<summary><b>Full moderation method list</b></summary>

| Group | `SessionClient` methods |
|:---|:---|
| Admin | `promote_admin`, `demote_admin`, `update_admin_permissions` |
| Kick/ban | `kick_user`, `ban_user`, `unban_user`, `banned_users` |
| Mute/restrict | `mute_user`, `unmute_user`, `restrict_user`, `unrestrict_user`, `restricted_users` |
| Settings | `update_room_settings`, `set_room_read_only`, `set_default_restrictions`, `transfer_owner` |
| Messages | `pin_message`, `unpin_message`, `unpin_all_messages`, `pinned_messages`, `batch_delete_messages`, `clear_room_messages`, `purge_member_messages` |
| Inspect/roles | `room` (`/info`), `room_init`/`room_state` (`/init`), `room_type`, `is_channel`, `room_role`, `is_room_admin`, `search_room_members`, `room_actions`, `room_action_message` |

</details>

---

## File uploads

```python
from vasl import SessionClient

result = SessionClient().upload("photo.jpg")
print(result.file_id, result.public_url, result.size)
```

Full path: `POST /files/presign-upload` → `PUT` to the signed ArvanCloud URL → `POST /files/finalize-upload`.

For chat GIFs, `upload_gif("cat.gif")` posts the file in the multipart `file` field to `POST /chat/gifs/upload`. `replace_file_media` replaces a post's media through `PUT /files/:id/media`, forwarding the app's body (`mimeType`, `originalName`, `slideIndex`, `reason`/`key`); `replace`/`crop` fail before the request when `key` is missing.

The media pipeline accepts roughly one finalize every three minutes; a `429` means the object reached the CDN but no file record was created (an orphan).

On the developer API the contract is now snake_case: presign takes `mime_type`/`file_size`, answers `data.upload.url` plus `data.storage_key`, and finalize takes `storage_key` (with optional `name`/`tags`). `api.uploads.upload(..., name=..., tags=[...])` sends that shape and falls back to camelCase if a deployment rejects it. With the `upload.batch` grant, `api.uploads.batch([...])` handles up to 50 files per call.

---

## What's new in 0.2.0 (API review, 2026-11)

- The documented developer base is `https://vasl.club/api/v1`, but that host currently serves an expired TLS certificate (checked 2026-11-26); the SDK keeps the working host as its default. Point `VASL_DEV_BASE` or `base_url=` at the documented host when it is reachable.
- `uploads.presign/finalize` no longer take `legacy=`; the fallback to camelCase is automatic and fires only when the server rejects the documented body as invalid.
- `SessionClient` is split into a core (identity, auth, URLs, downloads) plus domain mixins under `vasl/_session/`; `from vasl.session import SessionClient` is unchanged.
- New `POST /uploads/batch` (`uploads.batch`), the snake_case upload contract (above), and search anchors that now include `q` (plus `year_from`, `duration_min`, `has_lyrics`, `language`, `min_plays`, `sort`, `fields`; `next_cursor` only with `sort="newest"`). `/search/vasls` also filters `media`, `has_poll`, `is_revasl`, `min_views`, `min_upvotes`.
- New session groups: chat games (chess, xo, rps, connect4, memory), polls, stories, post comments, message forward/delete-for-me/reactions/seen-by, scheduled messages and posts, music queue/resong/charts/daily mixes/playlist collaborators/lyrics, vpoints transfers and top-ups, room media/summary/read-state, song detection, post collaborations, upload limits, notification tabs, leaderboard and room call state.
- Bundle-verified bodies vs. pass-through: `unblock_user` is the same `POST /user/:id/block` with `{"block": false}` (not `DELETE`), `unreact` sends `DELETE …/reactions` with no body (it clears your reaction, no emoji), `answer_story_question` sends `{"text": …}`, and the game/poll calls match the app (`game_move` sends only `{"move": …}`; resign/decline/close/send-now carry no body). `schedule_message` is built in the web bundle as `{roomId, sendAt, clientId, content}` (optionally `replyTo`/`attachments`/`location`) with an ISO `sendAt`; the SDK method now implements that contract with `send_at` plus a generated `client_id`. For `post_text` the bundle only shows the whole object being forwarded, so the payload is sent unchanged and its keys are the caller's responsibility.

---

## Endpoint map

<details>
<summary><b>DevClient — <code>/api/v1</code></b></summary>

| Group | SDK methods | Path |
|:---|:---|:---|
| Meta | `me`, `limits`, `health` | `/me`, `/meta/limits`, `/meta/health` |
| Search | `search.tracks/vasls/users/rooms/playlists/export` | `/search/{kind}` |
| Posts | `vasls.list/get/like/unlike/upvote/downvote/comments/comment/revasls` | `/vasls…` |
| Feed | `vasls.feed` | `/feed` |
| Music | `music.track/lyrics/similar/lyrics_bulk/artist/album/genres/liked/like/play_event` | `/music…` |
| Playlists | `music.playlists/playlist/create_playlist/update_playlist/delete_playlist/playlist_tracks/add_track/remove_track` | `/music/playlists…` |
| Users | `users.me/update_me/vpoints/blocked/get/vasls/vaslers/vasling/vasler/unvasler` | `/users…` |
| Chat | `chat.rooms/room/members/messages/send` | `/chat/rooms…` |
| Uploads | `uploads.quota/presign/batch/finalize/upload` | `/uploads…` |
| Notifications | `notifications.list/unseen_count/mark_seen` | `/notifications…` |

</details>

<details>
<summary><b>SessionClient — <code>/api</code></b></summary>

| Group | Methods | Path |
|:---|:---|:---|
| Login | `login`, `register` | `/auth/login`, `/auth/register` |
| Session | `auth_session`, `sessions`, `revoke_session` | `/auth/session`, `/auth/sessions` |
| Account | `me`, `change_password` | `/user/profile…` |
| Mentions | `user_by_mention` | `/chat/users/mention-search?q=` |
| Feed | `feed`, `liked_files` | `/files`, `/files/liked` |
| Files | `file`, `upload`, `delete_file`, `replace_file_media`, `share_link`, `like_file`, `upvote_file`, `vote_file_poll`, `file_voters`, `activity` | `/files…` |
| Comments/stories | `file_comments`, `comment_file`, `pin_comment`, `stories`, `user_stories`, `vote_story_poll`, `comment_story` | `/files…` |
| Collab/detect | `invite_collab`, `accept_collab`, `song_detect`, `song_detect_status` | `/files…` |
| Chat | `public_rooms`, `my_rooms`, `join_room`, `room_messages`, `create_room`, `leave_room`, `delete_private_chat` | `/chat/rooms…`, `/chat/private…` |
| Messages | `send_message`, `edit_message`, `delete_message`, `forward_messages`, `delete_message_for_me`, `react`, `seen_by` | `/chat/messages…` |
| Media | `send_file`, `send_voice`, `send_video_note` | `/chat/send-file`, `/chat/send-voice`, `/chat/send-video-note` |
| Polls | `vote_poll`, `retract_poll_vote`, `close_poll`, `poll_states`, `poll_voters` | `/chat/polls…` |
| Games | `invite_game`, `accept_game`, `decline_game`, `game_move`, `resign_game`, `game` | `/chat/games…` |
| Scheduling | `schedule_message`, `scheduled_counts`, `scheduled_in_room`, `update_scheduled`, `send_scheduled_now`, `delete_scheduled`, `scheduled_files`, `update_scheduled_file`, `publish_scheduled_file`, `delete_scheduled_file` | `/chat/scheduled…`, `/files/scheduled…` |
| Moderation/settings | `promote_admin`, `kick_user`, `ban_user`, `mute_user`, `restrict_user`, `set_room_read_only`, `set_room_hidden_from`, `pin_message` … | `/chat/rooms…` |
| Music | `music_search`, `music_discover`, `music_playlists`, `music_liked`, `music_queue`, `resong`, `music_charts`, `playlist_collaborators`, `public_playlist` | `/music…` |
| Calls | `ice_servers`, `room_call` | `/calls…` |
| vpoints | `vpoints_balance`, `transfer_vpoints`, `topup_vpoints`, `vpoints_transactions` | `/vpoints…` |
| Config | `app_config`, `upload_limits` | `/app/config`, `/app/upload-limits` |
| Notifications | `notifications`, `notification_tab_counts`, `mentions_and_comments`, `votes_and_likes`, `new_vaslers`, `clear_notifications`, `delete_notifications`, `restore_notifications`, `notification_settings` | `/notifications…`, `/chat/notifications/settings` |
| Chat discovery/presence | `discover_rooms`, `recommended_rooms`, `global_top`, `open_private_chat`, `saved_messages_room`, `create_room_check`, `search_chat_users`, `room_preview`, `common_rooms`, `general_online_users` | `/chat…` |
| Reading and mentions | `mark_messages_seen`, `newer_messages`, `messages_around`, `search_room_messages`, `message_date_anchor`, `room_mentions`, `check_mentions`, `unread_rooms`, `rooms_with_unread`, `mark_rooms_read`, `room_hidden_from`, `check_room_custom_id` | `/chat/messages…`, `/chat/rooms…` |
| Stickers and GIFs | `send_sticker`, `stickers`, `frequent_stickers`, `popular_stickers`, `search_stickers`, `use_sticker`, `save_sticker_url`, `upload_gif`, `gif_status`, `trending_gifs`, `search_gifs`, `saved_gifs`, `save_gif`, `unsave_gif`, `send_gif`, `report_gif` | `/chat/stickers…`, `/chat/gifs…` |
| Chat profile/attachments | `chat_profile`, `set_chat_display_name`, `check_chat_display_name`, `remove_attachment`, `presign_chat_thumbnail`, `chat_image_copy` | `/chat…` |
| Feed and covers | `refresh_feed`, `presign_thumbnail`, `cover_frames`, `cover_frame` | `/files…` |
| Feed prefs | `feed_prefs`, `set_feed_pref`, `clear_file_feed_pref`, `delete_feed_pref_entry`, `clear_feed_prefs`, `mute_author`, `unmute_author` | `/feed-prefs…` |
| Video edit | `start_video_edit`, `video_edit_status`, `cancel_video_edit` | `/files/video-edit…` |
| Photos/avatars | `upload_room_avatar`, `upload_room_banner`, `upload_profile_avatar`, `upload_profile_background`, `delete_room_photo`, `set_main_room_photo`, `remove_room_avatar`, `remove_room_banner`, `delete_profile_photo`, `set_main_profile_photo`, `remove_profile_avatar`, `remove_profile_background` | `/chat/rooms…`, `/user/profile…` |
| Artists | `search_artists`, `artist_songs`, `artist_songs_by_name`, `follow_artist`, `unfollow_artist`, `followed_artists`, `my_artists`, `liked_status`, `similar_songs`, `discover_shelves` | `/music…` |
| Lyrics | `music_lyrics`, `set_music_lyrics`, `report_music_lyrics`, `my_lyrics_submissions`, `withdraw_lyrics_submission` | `/music/lyrics…` |
| Listening/store | `download_links`, `friends_listening`, `mutual_vaslers_listening`, `listen_along`, `yt_search`, `yt_import`, `yt_import_status`, `music_store_status`, `music_store_search`, `music_store_job`, `music_play_counts`, `profile_music_browse` | `/music…`, `/music-store…` |
| User profile | `set_display_name`, `set_profile_emoji`, `set_profile_music`, `remove_profile_music`, `update_activity`, `report_context`, `report_user` | `/user…` |
| Chat folders | `chat_folders`, `create_chat_folder`, `update_chat_folder`, `reorder_chat_folders`, `delete_chat_folder`, `set_chat_pins`, `reorder_chat_tabs` | `/user/chat-folders…`, `/user/chat-pins`, `/user/chat-tabs/reorder` |
| User social | `vaslers`, `vasling`, `user_vasls`, `toggle_vasler`, `remove_vasler`, `message_exceptions`, `clear_message_exceptions`, `referral`, `regenerate_referral`, `report_room` | `/user…` |
| Themes | `themes_mine`, `theme_by_code`, `set_active_theme`, `share_theme`, `unshare_theme`, `delete_theme` | `/themes…` |

</details>

---

## HMAC signing (level 2+)

Keys at level 2 and above must sign every request. The SDK does it automatically; pass `signed=True`.

<details>
<summary><b>Canonical string and headers</b></summary>

The canonical string (six lines, no trailing newline):

```text
v1
METHOD
path?canonical-query
timestamp
nonce
sha256hex(body)
```

Headers: `X-Vasl-Key` (key id only), `X-Vasl-Timestamp`, `X-Vasl-Nonce`, `X-Vasl-Signature: v1=<hex>`.

Query canonicalization (the usual source of `signature_mismatch`): percent-decode each pair, sort by name and then value, re-encode with RFC 3986, and drop the `?` when there are no parameters.

```python
from vasl import canonical_query, sign_headers

canonical_query("/api/v1/vasls?b=2&a=1")   # '/api/v1/vasls?a=1&b=2'
headers = sign_headers("vsk_live_x", "secret", "GET", "/api/v1/me")
```

</details>

---

## Errors, retries and rate limits

Every error inherits from `VaslError`:

| Class | Meaning |
|:---|:---|
| `TransportError` | Network/DNS/TLS/timeout failure |
| `AuthenticationError` | Invalid key or token |
| `SessionExpiredError` | Session token rejected (`INVALID_SESSION`) |
| `SignatureError` | Signature/nonce/timestamp rejected |
| `PermissionDeniedError` | Key scope or level is insufficient |
| `NotFoundError` / `ConflictError` | 404 / 409 |
| `ValidationError` | Bad parameter (`query_needs_anchor`, `offset_too_deep`) |
| `UploadTooLargeError` | Upload size limit exceeded |
| `RateLimitError` | Read `retry_after` |
| `ServerError` | 5xx response |

Each error carries `status`, `code`, `message`, `message_fa`, `doc_url` and `request_id`. Include `request_id` when contacting support.

```python
from vasl import RateLimitError, SessionExpiredError, VaslError

try:
    client.feed()
except SessionExpiredError:
    client.login(...)                 # fresh session
except RateLimitError as exc:
    print("retry in", exc.retry_after)
except VaslError as exc:
    print(exc.status, exc.code, exc.request_id)
```

Automatic retries apply only to idempotent requests (GET/HEAD/OPTIONS/PUT/DELETE) and only on 429/5xx, honoring `Retry-After`. POSTs are never retried automatically, so a message or ban cannot be duplicated.

On a legacy Windows console (cp1252), printing Persian text raises `UnicodeEncodeError`; call this once at startup:

```python
from vasl.utils import enable_utf8_console

enable_utf8_console()
```

---

## CLI

```bash
vasl login --user my_name       # prompts for the password; token saved to ~/.config/vasl/credentials.json (0600)
vasl me
vasl search "Ye Roozi" --limit 5
vasl rooms --public
vasl send ROOM_ID "hello"
vasl devapi me --key vsk_live_...    # or VASL_API_KEY
vasl devapi health --signed          # level 2+
```

---

## Tests and development

```bash
python -m pip install -e ".[dev]"

pytest
ruff check .
ruff format --check .
```

**270 tests, fully offline:** HMAC signing against fixed test vectors, captcha hashing locally, clients through `FakeSession`, the bot through a fake socket, and the realtime path without the optional dependency. No credentials are required and no request reaches the network.

---

## Project structure

<details>
<summary><b>File map</b></summary>

```text
vasl-sdk/
├── vasl/
│   ├── config.py      # hosts and environment overrides
│   ├── errors.py      # exception hierarchy and HTTP error mapping
│   ├── signing.py     # query canonicalization + HMAC
│   ├── http.py        # Transport: auth, retries, 429, storage PUT
│   ├── models.py      # shared UploadResult
│   ├── uploads.py     # shared presign → PUT → finalize flow
│   ├── utils.py       # payload extraction, token claims, MIME, UTF-8
│   ├── captcha.py     # Cap PoW solver (FNV-1a + xorshift32 + SHA-256)
│   ├── devapi.py      # DevClient + /api/v1 resources
│   ├── session.py     # SessionClient for /api
│   ├── _session/      # SessionClient domain mixins
│   ├── realtime.py    # Realtime over Socket.IO
│   ├── bot.py         # VaslBot, Context, Message, Command
│   └── cli.py         # the vasl command
├── examples/          # 5 runnable examples
├── assets/            # README banner
└── tests/             # offline tests (no server calls)
```

</details>

---

## Security and limitations

> [!WARNING]
> **A token is a password.** Never put a JWT in source, git or logs; use an environment variable or a `0600` file.

- The library sends the token only to the API origin and never adds an `Authorization` header when downloading from the CDN.
- The internal routes (`SessionClient`) have no official documentation and may change; use `DevClient` for production integrations.
- Respect the server's rate limits and anti-spam rules. Spammy behavior can get an account frozen.
- Voice/WebRTC media (Opus/RTP playback and capture) is out of scope for this release; signaling and ICE are available.
- The captcha solver exists only for legitimate login to your own account. The library has no rate-limit bypass, bulk account creation or brute-force tooling.
- Use this package lawfully on your own account and follow Vasl's terms.

---

## FAQ

<details>
<summary><b>Is this SDK official?</b></summary>

No. It is an independent client for vasl.social. `DevClient` uses the official developer API, but the project itself is not affiliated with the Vasl team.
</details>

<details>
<summary><b>Which client should I use?</b></summary>

If you have a `vsk_...` key, use `DevClient`; it is more stable and has explicit scopes and rate limits. If you want to sign in like the app, chat, upload files or browse music, use `SessionClient` (plus `Realtime` for live messages).
</details>

<details>
<summary><b>Where do I get a session token?</b></summary>

From your browser's Local Storage after signing in to `vasl.social`: the `vasl_jwt_token` key. Or use `SessionClient().login(user, password)`, which solves the captcha automatically. Never commit the token.
</details>

<details>
<summary><b>What is the difference between 401 and 403?</b></summary>

401 means the credential is invalid or expired (`SessionExpiredError` when the code is session-related). 403 means the credential is valid but your key scope, level or role does not allow the operation (`PermissionDeniedError`).
</details>

<details>
<summary><b>Why are POSTs not retried?</b></summary>

Replaying a POST can create a duplicate message, comment or ban. Automatic retries are limited to idempotent methods and to 429/5xx responses.
</details>

<details>
<summary><b>I get an encoding error on Windows.</b></summary>

Call `enable_utf8_console()` once at startup. If the `vasl` command is not on `PATH`, use `python -m vasl`.
</details>

<details>
<summary><b>Does it play voice chat audio?</b></summary>

No. Signaling, `vc:*` events and ICE server discovery are supported, but Opus/RTP playback and capture are out of scope for this release.
</details>

---

## Contributing

- Report bugs or suspicious API behavior in [Issues](https://github.com/TahaPsycho/vasl-lib/issues); include the `request_id` and your Python version.
- For code changes, add a test, keep `pytest` and `ruff check .` green, and explain the behavior change in the PR.
- For undocumented `SessionClient` behavior, a request/response sample (without tokens) is the most useful report.

---

## License

MIT — [LICENSE](LICENSE)

**Author:** Taha Psycho · [Persian README](README.md)

<div align="center">
  <sub>Built for the Vasl community · not affiliated with the Vasl team</sub>
</div>
