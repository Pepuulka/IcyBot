<div align="center">
  <img src="assets/banner.svg" alt="vasl-sdk — Python client for vasl.social" width="100%">
</div>

<h1 align="center">vasl-sdk</h1>

<p align="center">
  <strong>کلاینت پایتونی وصل (Vasl)؛ از اولین درخواست تا ربات همیشه‌روشن.</strong><br>
  دو سطح API، ۳۵۸ متد، سوکت زنده، آپلود، مدیریت روم و یک فریم‌ورک ربات — همه در یک پکیج تمیز.
</p>

<p align="center">
  <a href="#نصب"><img alt="Python 3.9+" src="https://img.shields.io/badge/python-3.9%2B-3776AB?style=flat-square&logo=python&logoColor=white"></a>
  <a href="https://github.com/TahaPsycho/vasl-lib/releases"><img alt="version 0.2.0" src="https://img.shields.io/badge/version-0.2.0-8B5CF6?style=flat-square"></a>
  <a href="https://github.com/TahaPsycho/vasl-lib/actions/workflows/ci.yml"><img alt="CI passing" src="https://img.shields.io/badge/CI-passing-2EA043?style=flat-square&logo=githubactions&logoColor=white"></a>
  <a href="#تست-و-توسعه"><img alt="270 tests passing" src="https://img.shields.io/badge/tests-270%20passing-2EA043?style=flat-square&logo=pytest&logoColor=white"></a>
  <a href="#تست-و-توسعه"><img alt="ruff clean" src="https://img.shields.io/badge/lint-ruff%20clean-261230?style=flat-square"></a>
  <a href="#realtime"><img alt="Socket.IO realtime" src="https://img.shields.io/badge/socket.io-realtime-010101?style=flat-square&logo=socketdotio&logoColor=white"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-3B82F6?style=flat-square"></a>
</p>

<p align="center">
  <a href="#نصب">نصب</a> ·
  <a href="#شروع-سریع">شروع سریع</a> ·
  <a href="#دو-سطح-api">دو سطح API</a> ·
  <a href="#ربات">ربات</a> ·
  <a href="#نقشهٔ-اندپوینتها">نقشهٔ اندپوینت‌ها</a> ·
  <a href="README.en.md">English</a>
</p>

<div align="center">
  <sub><b>۲۷۰</b> تست آفلاین · <b>۳۵۸</b> متد · <b>۲</b> سطح API · <b>۱</b> وابستگی اجباری · <b>۰</b> اعتبارنامه برای تست</sub>
</div>

```python
from vasl import SessionClient

client = SessionClient()                        # توکن از VASL_TOKEN
print(client.me()["displayName"])               # پروفایل
client.send_message("room_id", "سلام از vasl-sdk")
```

> [!NOTE]
> این پروژه **رسمی نیست** و وابستگی به تیم وصل ندارد. `DevClient` روی API رسمی توسعه‌دهنده (`/api/v1`) کار می‌کند. `SessionClient` روی همان API داخلی اپ کار می‌کند که مستند رسمی ندارد و ممکن است بدون اطلاع تغییر کند؛ برای محصول جدی، `DevClient` انتخاب پایدارتری است.

---

| 🚀 شروع | 🧰 مرجع | 📦 پروژه |
|:---|:---|:---|
| [نصب](#نصب) · [شروع سریع](#شروع-سریع)<br>[احراز هویت](#احراز-هویت)<br>[نمونه‌های آماده](#نمونههای-آماده) | [دو سطح API](#دو-سطح-api)<br>[DevClient](#devclient) · [SessionClient](#sessionclient)<br>[Realtime](#realtime) · [ربات](#ربات)<br>[مدیریت روم](#مدیریت-روم-و-کانال)<br>[آپلود فایل](#آپلود-فایل) | [نقشهٔ اندپوینت‌ها](#نقشهٔ-اندپوینتها)<br>[امضای HMAC](#امضای-hmac-سطح-۲)<br>[خطاها و ری‌ترای](#خطاها-ریترای-و-محدودیت-نرخ)<br>[تست و توسعه](#تست-و-توسعه)<br>[امنیت](#امنیت-و-محدودیتها)<br>[سوالات متداول](#سوالات-متداول) |

---

## چرا vasl-sdk؟

| ویژگی | چه چیزی به شما می‌دهد |
|:---|:---|
| ⚡ **شروع بدون اصطکاک** | کلید یا توکن را بدهید و جواب بگیرید؛ احراز هویت، خطاها، ری‌ترای و پیمایش صفحه‌به‌صفحه از قبل حل شده‌اند. |
| 🧩 **یک پکیج، دو دنیا** | API رسمی برای پایداری، API نشست برای چت، موزیک و آپلود — با کلاینت‌های جدا و بدون قاطی شدن توکن‌ها. |
| 🤖 **ربات واقعی، نه دمو** | کول‌داون، نقش ادمین، فیلتر پیام خود، اتصال مجدد و جداسازی خطای هندلرها از روز اول ساخته شده‌اند. |
| 🛡 **رفتار قابل پیش‌بینی** | خطاهای تایپ‌شده، امضای HMAC خودکار، ری‌ترای فقط روی درخواست‌های امن و احترام کامل به `Retry-After`. |

---

## نصب

```bash
git clone https://github.com/TahaPsycho/vasl-lib.git
cd vasl-lib

python -m pip install -e .              # هستهٔ سبک
python -m pip install -e ".[realtime]"  # + سوکت و فریم‌ورک ربات
```

- پایتون **۳.۹ به بالا**
- تنها وابستگی اجباری: `requests`
- سوکت و ربات: `python-socketio[client]` (اختیاری)
- توسعه: `python -m pip install -e ".[dev]"` (pytest + ruff)

> [!TIP]
> نصب بالا از سورس است. بعد از آن هم `import vasl` کار می‌کند و هم دستور `vasl` در دسترس قرار می‌گیرد؛ در ویندوز اگر `vasl` در `PATH` نبود از `python -m vasl` استفاده کنید.

---

## دو سطح API

| سطح | کلاس | احراز هویت | مناسب برای |
|:---|:---|:---|:---|
| API رسمی توسعه‌دهنده (`/api/v1`) | `DevClient` | کلید `vsk_live_...` — Bearer یا امضاشده | ربات‌های مجاز، ابزارهای داده، یکپارچه‌سازی‌های پایدار |
| API داخلی اپ (`/api`) | `SessionClient` | JWT نشست | کلاینت شخصی، ربات چت، آپلود، موزیک |
| سوکت (`wss://ws.vasl.social`) | `Realtime` | همان JWT نشست | پیام زنده، typing، سیگنالینگ ویس |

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

این دو realm عمداً جدا هستند: توکن نشست روی `/api/v1` با خطای `session_token_not_accepted` رد می‌شود و کلید API هم روی مسیرهای قدیمی `/api` پذیرفته نمی‌شود. کتابخانه همین تفکیک را رعایت می‌کند.

---

## احراز هویت

### ۱) کلید API توسعه‌دهنده

از اپ: **Settings → Account → Developer** یا صفحهٔ [vasl.social/developers](https://vasl.social/developers). کلید فقط یک‌بار نمایش داده می‌شود.

```python
from vasl import DevClient

api = DevClient("vsk_live_<keyid>_<secret>")              # سطح ۱ — Bearer
api = DevClient("vsk_live_<keyid>_<secret>", signed=True)  # سطح ۲+ — HMAC
```

یا فقط `VASL_API_KEY` را تنظیم کنید و `DevClient()` بسازید.

### ۲) توکن نشست از مرورگر

1. وارد `vasl.social` شوید
2. DevTools → Application → Local Storage → `https://vasl.social`
3. مقدار `vasl_jwt_token` را کپی کنید

```python
from vasl import SessionClient

client = SessionClient("eyJhbGciOi...")
```

### ۳) نام نمایشی + رمز

```python
from vasl import SessionClient

client = SessionClient()
client.login("my_name", "my_password")  # اگر CAPTCHA_REQUIRED بیاید، Cap PoW حل و دوباره تلاش می‌شود
print(client.user_id)
```

حل‌کنندهٔ کپچا مستقل هم در دسترس است:

```python
from vasl import solve_captcha

cap_token = solve_captcha()
```

| متغیر محیطی | مصرف‌کننده |
|:---|:---|
| `VASL_API_KEY` | `DevClient` |
| `VASL_TOKEN` | `SessionClient` و `Realtime` |
| `VASL_API_ORIGIN` / `VASL_WS_URL` | میزبان جایگزین یا محیط staging |

> [!WARNING]
> توکن و کلید را در گیت، لاگ یا کد نگذارید. کتابخانه خودش هیچ اعتبارنامه‌ای را ذخیره نمی‌کند؛ فقط CLI توکن را در `~/.config/vasl/credentials.json` با مجوز `0600` می‌نویسد.

---

## شروع سریع

### با کلید API

```python
from vasl import DevClient

api = DevClient()                 # از VASL_API_KEY
print(api.me())                   # سطح، اسکوپ‌ها، سهمیهٔ باقی‌مانده

for track in api.search.tracks(artist="Shajarian", limit=5):
    print(track.get("name"), track.get("id"))
```

### با توکن نشست

```python
from vasl import SessionClient

client = SessionClient()          # از VASL_TOKEN
print(client.me()["displayName"])

songs = client.music_search("Ye Roozi", limit=5)
url = client.playable_url(songs[0])
client.download(url, "downloads/ye-roozi.mp3")
```

### نمونه‌های آماده

| مثال | چه چیزی نشان می‌دهد |
|:---|:---|
| [`01_devapi_quickstart.py`](examples/01_devapi_quickstart.py) | جست‌وجو، وصل‌ها، موزیک و چت با API رسمی |
| [`02_session_and_music.py`](examples/02_session_and_music.py) | پروفایل، جست‌وجوی موزیک و دانلود فایل |
| [`03_upload.py`](examples/03_upload.py) | مسیر کامل presign → PUT → finalize |
| [`04_chat_bot.py`](examples/04_chat_bot.py) | یک ربات کامل با دستور، alias و هندلر خطا |
| [`05_socket_events.py`](examples/05_socket_events.py) | اتصال سوکت و چاپ رویدادهای زنده |

---

## DevClient

کلاینت API رسمی. هر جست‌وجو حداقل یک **فیلتر لنگر** لازم دارد (`artist`، `album`، `genre`، `tags`، `uploader`، `uploaded_after`/`before`).

```python
from vasl import DevClient, PermissionDeniedError, RateLimitError

api = DevClient("vsk_live_..._...")  # سطح ۲+ → signed=True

print(api.me())        # سطح، اسکوپ‌ها، سهمیه
print(api.limits())    # نرخ مجاز
print(api.health())

tracks = api.search.tracks(artist="Shajarian", limit=10)
users = api.search.users(q="ali")
rooms = api.search.rooms(tags=["music"])

post = api.vasls.get("6aa67d9b5f5ebb88e9552819")
api.vasls.like(post["id"])
api.vasls.comment(post["id"], "سلام!")

print(api.music.genres())
print(api.music.track("track_id"))
print(api.music.playlists())

api.users.update_me(bio="new bio")        # فقط bio و telegram قابل ویرایش‌اند
api.chat.send("room_id", "سلام از ربات")  # نیازمند اسکوپ chat.bot

for item in api.paginate("/vasls", limit=50):
    ...
```

محدودیت نرخ بر اساس سطح کلید: **۶۰ / ۳۰۰ / ۱۲۰۰ / ۶۰۰۰** درخواست در دقیقه برای سطوح ۱ تا ۴.

اسکوپ‌ها هنگام ساخت کلید انتخاب می‌شوند: `search.read`، `vasls.read/write`، `music.read/write`، `playlists.read/write`، `users.read/write`، `social.read/write`، `chat.read`، `chat.bot`، `feed.read`، `notifications.read`، `upload.write` و…

---

## SessionClient

کلاینت همان APIای که وب و اپ موبایل استفاده می‌کنند: پروفایل، فید، چت، آپلود و موزیک.

```python
from vasl import SessionClient

client = SessionClient(token="eyJ...")

print(client.me())
print(client.user_id)                       # از claim توکن، بدون درخواست شبکه
print(client.public_rooms())
client.join_room("room_id")
print(client.room_messages("room_id")[:5])
print(client.feed()[:3])

songs = client.music_search("Ye Roozi", limit=5)
client.download(client.playable_url(songs[0]), "song.mp3")

print(client.ice_servers())                 # TURN/STUN برای ویس
print(client.app_config())
print(client.vpoints_balance())
```

سایر متدهای کاربردی: `auth_session()`، `sessions()`، `revoke_session()`، `change_password()`، `user_by_mention()`، `file()`، `share_link()`، `delete_file()`، `liked_files()`، `notifications()`.

`change_password` رمز جدید را اول می‌گیرد و رمز فعلی اختیاری است:

```python
client.change_password("new-pass", current_password="old-pass")
client.change_password("new-pass", sign_out_others=False)
```

`old_password=` نام قدیمی `current_password` است و فقط برای سازگاری باقی مانده؛ هر دو را هم‌زمان با مقدار متفاوت ندهید.

---

## Realtime

```python
from vasl import Realtime, SessionClient

client = SessionClient()  # از VASL_TOKEN
rt = Realtime(token_provider=lambda: client.token, logger=print)

@rt.on("new-message")
def on_message(message):
    print(message["roomId"], message["content"])

@rt.on_ready()
def ready():
    print("subscribed:", rt.rooms)

rt.connect()                  # join-chat + بازگرداندن اشتراک اتاق‌ها بعد از reconnect
rt.subscribe("room_id")       # رویداد new-message بعد از این ack جاری می‌شود
rt.send_message("room_id", "سلام")
rt.typing("room_id")
rt.run_forever()
```

چیزهایی که خودش مدیریت می‌کند:

- امضای هدر `Authorization` روی handshake سوکت
- ارسال `join-chat` و `chat:room:messages-init`؛ اشتراک به اتصال گره خورده و بعد از reconnect تکرار می‌شود
- فاصلهٔ پیش‌فرض ۱.۵ ثانیه بین ارسال‌ها (سرور اکانت اسپم‌کننده را فریز می‌کند)
- برداشتن توکن تازه از `token_provider` در هر reconnect
- نادیده گرفتن رویدادهای داخلی در dispatch و تنظیم `rt.frozen` وقتی اکانت فریز/بن است

رویدادهای ویس (`vc:*`، `rtc:*`) قابل دریافت هستند؛ پخش/دریافت صدای Opus/RTP در این نسخه پیاده نشده و خارج از محدوده است.

---

## ربات

```python
from vasl import VaslBot

bot = VaslBot(
    display_name="my_bot",
    password="...",     # یا token="eyJ..."
    rooms="auto",       # کشف خودکار اتاق‌های اکانت
    prefix=".",
    logger=print,
)

@bot.command("ping", description="تست سلامت")
def ping(ctx):
    ctx.reply("pong 🏓")

@bot.command("echo", aliases=("e",), cooldown=3)
def echo(ctx):
    ctx.reply(" ".join(ctx.args))

@bot.command("ban", admin_only=True, deny_message="فقط ادمین‌ها")
def ban(ctx):
    ctx.ban(ctx.args[0], reason=" ".join(ctx.args[1:]))

@bot.on_message
def every_message(message):
    print(message.sender_name, message.content)

bot.run()
```

داخل `ctx` این‌ها را دارید: `ctx.message` (پیام خام + فیلدهای نرمال‌شده)، `ctx.room_id`، `ctx.sender_id`، `ctx.args`، `ctx.text`، `ctx.client` و `ctx.reply()`.

فریم‌ورک خودش: بررسی توکن در شروع و ورود مجدد با رمز در صورت رد شدن، عضویت در اتاق‌ها پیش از subscribe، جدا کردن خطای هر هندلر، کول‌داون هر کاربر/دستور، فیلتر اتاق‌ها و پیام‌های خود ربات، و بررسی fail-closed نقش ادمین را انجام می‌دهد.

> [!NOTE]
> اگر توکن وسط اجرا منقضی شود، ربات باید restart شود. برای توکن‌های کوتاه‌عمر از نام نمایشی + رمز استفاده کنید تا لاگین مجدد خودکار انجام شود.

---

## مدیریت روم و کانال

همان اندپوینت‌هایی که پنل ادمین وب/اپ صدا می‌زند. دسترسی را سرور تصمیم می‌گیرد (مالک/ادمین)؛ اگر مجاز نباشید خطای سرور بالا می‌آید و کتابخانه آن را قورت نمی‌دهد.

**شناسهٔ روم:** این اندپوینت‌ها با `roomId` کار می‌کنند (`room_4fbr...`)، نه `_id` مونگو (`6a7488...`) که در `my_rooms()` هم دیده می‌شود؛ فرم `_id` جواب 404 می‌دهد.

`room()` فقط وقتی صفحهٔ اعضا را درخواست می‌کند که `members_page` بدهید؛ `members_limit` اندازهٔ صفحه است و هر دو به‌صورت `membersPage`/`membersLimit` ارسال می‌شوند.

```python
from vasl import SessionClient

client = SessionClient()

client.kick_user(room_id, user_id)
client.ban_user(room_id, user_id, reason="اسپم")
client.mute_user(room_id, user_id, duration="10m")           # mutedAll
client.restrict_user(room_id, user_id, ["text", "images"])   # فقط متن و عکس بسته
client.promote_admin(room_id, user_id)                        # permissions پیش‌فرض سرور
client.set_room_read_only(room_id, True)                      # حالت کانال: فقط ادمین بنویسد
client.pin_message(room_id, message_id)
```

مدت زمان را به شکل خوانا بدهید: `"30s"`، `"10m"`، `"1h30m"`، `"2d"`، `"۲ روز"`، `"دائمی"`. `None`/`0`/`"permanent"` یعنی دائمی و `durationSec` اصلاً فرستاده نمی‌شود. فهرست کلیدهای مجاز در `RESTRICTIONS` است و `mutedAll` یعنی سکوت کامل.

```python
@bot.command("سکوت", admin_only=True)
def mute(ctx):
    ctx.mute(ctx.args[0], duration=ctx.args[1] if len(ctx.args) > 1 else None)

@bot.command("مالک", owner_only=True)
def owner_only(ctx):
    ctx.require_admin()  # بررسی دستی داخل هندلر
```

`admin_only`/`owner_only` نقش **فرستنده** را می‌خوانند (نه نقش خود ربات) و نتیجه را `role_cache_ttl` ثانیه (پیش‌فرض ۶۰) کش می‌کنند؛ اگر نقش قابل تشخیص نباشد دستور اجرا نمی‌شود. میان‌برهای `ctx`: `kick`، `ban`، `unban`، `mute`، `unmute`، `restrict`، `unrestrict`، `promote`، `demote`، `pin`، `unpin`.

مدیریت ویس‌چت روی `Realtime`:

```python
rt.vc_mute_all(room_id)
rt.vc_unmute_all(room_id)
rt.vc_mod_mute(room_id, user_id, mute=True)
rt.vc_mod_kick(room_id, user_id)
rt.vc_mod_media_off(room_id, user_id, "screen")   # camera | screen
rt.vc_set_media_policy(room_id, cam_policy="admins", scr_policy="everyone")
rt.vc_set_mute_newcomers(room_id, on=True)
```

رویدادهایی که هنگام اعمال مدیریت روی خودِ کاربر می‌رسند: `room-banned`، `you-were-removed`، `room-deleted`، `vc:kicked`، `vc:force-muted`، `vc:media-forced-off` (ثابت `MODERATION_EVENTS`). با `@bot.event("vc:kicked")` یا `rt.add_handler` بگیرید.

<details>
<summary><b>فهرست کامل متدهای مدیریتی</b></summary>

| گروه | متدهای `SessionClient` |
|:---|:---|
| ادمین | `promote_admin`، `demote_admin`، `update_admin_permissions` |
| اخراج/بن | `kick_user`، `ban_user`، `unban_user`، `banned_users` |
| سکوت/محدودیت | `mute_user`، `unmute_user`، `restrict_user`، `unrestrict_user`، `restricted_users` |
| تنظیمات | `update_room_settings`، `set_room_read_only`، `set_default_restrictions`، `transfer_owner` |
| پیام | `pin_message`، `unpin_message`، `unpin_all_messages`، `pinned_messages`، `batch_delete_messages`، `clear_room_messages`، `purge_member_messages` |
| پایش و نقش | `room` (`/info`)، `room_init`/`room_state` (`/init`)، `room_type`، `is_channel`، `room_role`، `is_room_admin`، `search_room_members`، `room_actions`، `room_action_message` |

</details>

---

## آپلود فایل

```python
from vasl import SessionClient

result = SessionClient().upload("photo.jpg")
print(result.file_id, result.public_url, result.size)
```

مسیر کامل: `POST /files/presign-upload` → `PUT` به URL امضاشدهٔ ArvanCloud → `POST /files/finalize-upload`.

برای GIFهای چت، `upload_gif("cat.gif")` فایل را با فیلد multipart `file` به `POST /chat/gifs/upload` می‌فرستد. `replace_file_media` هم رسانهٔ پست را با `PUT /files/:id/media` عوض می‌کند و بدنهٔ اپ (`mimeType`، `originalName`، `slideIndex` و `reason`/`key`) را همان‌طور می‌فرستد؛ `replace`/`crop` بدون `key` پیش از درخواست خطا می‌دهند.

خط پایپ‌لاین رسانه حدوداً هر ۳ دقیقه یک finalize را قبول می‌کند؛ `429` یعنی آبجکت روی CDN هست ولی رکورد فایل ساخته نشده (یتیم).

روی API توسعه‌دهنده قرارداد تازه snake_case است: presign بدنهٔ `mime_type`/`file_size`، پاسخ `data.upload.url` + `data.storage_key`، و finalize بدنهٔ `storage_key` (به‌همراه `name`/`tags`). `api.uploads.upload(..., name=..., tags=[...])` همین را می‌فرستد و اگر سرور بدنه را رد کند خودکار به camelCase برمی‌گردد. مجوز `upload.batch` هم `api.uploads.batch([...])` را فعال می‌کند (تا ۵۰ فایل، هر ورودی نتیجهٔ خودش را دارد).

---

## تازه‌های ۰.۲.۰ (بازبینی API در ۲۰۲۶-۱۱)

**API توسعه‌دهنده**

- آدرس مستندشده `https://vasl.club/api/v1` است، ولی این هاست الان گواهی TLS منقضی دارد (بررسی ۲۰۲۶-۱۱-۲۶)؛ پیش‌فرض کتابخانه همان میزبان کارکننده است. با `VASL_DEV_BASE` یا `base_url=` به هاست مستند وصل شوید.
- `uploads.batch` تازه است (مجوز `upload.batch`).
- قرارداد آپلود به snake_case تغییر کرده (بالا) و `uploads.presign/finalize` دیگر پارامتر `legacy=` ندارند؛ برگشت خودکار به camelCase فقط وقتی رخ می‌دهد که سرور بدنه را نامعتبر بداند.
- `SessionClient` به هسته (شناسه، ورود، URL، دانلود) و mixinهای دامنه‌ای در `vasl/_session/` تقسیم شد؛ `from vasl.session import SessionClient` بدون تغییر است.
- لنگرهای جست‌وجو حالا `q` را هم شامل می‌شوند؛ `year_from`/`year_to`، `duration_min`/`_max`، `bitrate_min`، `has_lyrics`، `language`، `min_plays`/`min_likes`/`min_upvotes`، `sort` و `fields` مستند شده‌اند. `next_cursor` فقط با `sort="newest"` می‌آید. `/search/vasls` هم `media`، `has_poll`، `is_revasl`، `min_views` و `min_upvotes` گرفته است.

**API نشست — گروه‌های تازه**

- بازی‌های چت (شطرنج، xo، rps، connect4، memory): `invite_game`، `accept_game`، `decline_game`، `game_move`، `resign_game`، `game`.
- نظرسنجی: `vote_poll`، `retract_poll_vote`، `close_poll`، `poll_states`، `poll_voters`.
- استوری: `stories`، `user_stories`، `story_archive`، `mark_stories_seen`، `story_viewers`، `vote_story_poll`، `answer_story_question`، `story_sticker_results`، `comment_story`.
- کامنت پست: `file_comments`، `comment_file`، `delete_comment`، `like_comment`، `pin_comment`، `set_comments_closed`، `comment_media_presign`.
- پیام: `forward_messages`، `delete_message_for_me`، `react`/`unreact`، `reactions`، `seen_by`، `presign_chat_media`.
- زمان‌بندی: `schedule_message`، `scheduled_counts`، `scheduled_in_room`، `update_scheduled`، `send_scheduled_now`، `delete_scheduled`، `scheduled_files`.
- موزیک: صف پخش (`music_queue`)، ری‌سانگ (`resong`)، چارت/دیلی‌میکس/رادیو/پلی‌لیست AI، همکاران پلی‌لیست، لیریک، `play_event`، وضعیت گوش‌دادن.
- vpoints: `transfer_vpoints`، `topup_vpoints`، `active_topup`، `cancel_topup`، `vpoints_transactions`.
- روم: `create_room`، `leave_room`، `delete_room`، `room_media`، `room_photos`، `room_summary`، `room_unread`، `mark_room_read`، `active_members`، موسیقی روم.
- متفرقه: `song_detect`، `invite_collab`/`accept_collab`، `upload_limits`، `notification_tab_counts`، `mentions_and_comments`، `leaderboard`، `block_user`، `room_call`.

**بدنه‌های استخراج‌شده در برابر pass-through**

مسیر و بدنهٔ `unblock_user` (همان `POST /user/:id/block` با `{"block": false}`)، `unreact` (`DELETE` بدون بدنه؛ ایموجی انتخاب نمی‌شود)، `answer_story_question` (`{"text": …}`) و بازی/نظرسنجی (`game_move` فقط `{"move": …}`، `resign`/`decline`/`close`/`send-now` بدون بدنه) از باندل وب استخراج و اصلاح شده‌اند. `schedule_message` در باندل وب با `{roomId, sendAt, clientId, content}` (و به‌صورت اختیاری `replyTo`/`attachments`/`location`) ساخته می‌شود و `sendAt` ایزو است؛ متد SDK همین قرارداد را با `send_at` و `client_id` خودساز پیاده می‌کند. برای `post_text` باندل فقط نشان می‌دهد که کل آبجکت پاس داده می‌شود؛ بنابراین payload بدون افزودن یا تغییر هیچ فیلدی ارسال می‌شود و کلیدها مسؤولیت فراخوان‌کننده هستند.

---

## نقشهٔ اندپوینت‌ها

<details>
<summary><b>DevClient — <code>/api/v1</code></b></summary>

| گروه | متدهای کتابخانه | مسیر |
|:---|:---|:---|
| متا | `me`، `limits`، `health` | `/me`، `/meta/limits`، `/meta/health` |
| جست‌وجو | `search.tracks/vasls/users/rooms/playlists/export` | `/search/{kind}` |
| وصل | `vasls.list/get/like/unlike/upvote/downvote/comments/comment/revasls` | `/vasls…` |
| فید | `vasls.feed` | `/feed` |
| موزیک | `music.track/lyrics/similar/lyrics_bulk/artist/album/genres/liked/like/play_event` | `/music…` |
| پلی‌لیست | `music.playlists/playlist/create_playlist/update_playlist/delete_playlist/playlist_tracks/add_track/remove_track` | `/music/playlists…` |
| کاربران | `users.me/update_me/vpoints/blocked/get/vasls/vaslers/vasling/vasler/unvasler` | `/users…` |
| چت | `chat.rooms/room/members/messages/send` | `/chat/rooms…` |
| آپلود | `uploads.quota/presign/batch/finalize/upload` | `/uploads…` |
| نوتیفیکیشن | `notifications.list/unseen_count/mark_seen` | `/notifications…` |

</details>

<details>
<summary><b>SessionClient — <code>/api</code></b></summary>

| گروه | متد | مسیر |
|:---|:---|:---|
| ورود | `login`، `register` | `/auth/login`، `/auth/register` |
| نشست | `auth_session`، `sessions`، `revoke_session` | `/auth/session`، `/auth/sessions` |
| حساب | `me`، `change_password` | `/user/profile…` |
| منشن | `user_by_mention` | `/chat/users/mention-search?q=` |
| فید | `feed`، `liked_files` | `/files`، `/files/liked` |
| فایل | `file`، `upload`، `delete_file`، `replace_file_media`، `share_link`، `like_file`، `upvote_file`، `vote_file_poll`، `file_voters`، `activity` | `/files…` |
| کامنت/استوری | `file_comments`، `comment_file`، `pin_comment`، `stories`، `user_stories`، `vote_story_poll`، `comment_story` | `/files…` |
| کالاب/تشخیص | `invite_collab`، `accept_collab`، `song_detect`، `song_detect_status` | `/files…` |
| چت | `public_rooms`، `my_rooms`، `join_room`، `room_messages`، `create_room`، `leave_room`، `delete_private_chat` | `/chat/rooms…`، `/chat/private…` |
| پیام | `send_message`، `edit_message`، `delete_message`، `forward_messages`، `delete_message_for_me`، `react`، `seen_by` | `/chat/messages…` |
| رسانه | `send_file`، `send_voice`، `send_video_note` | `/chat/send-file`، `/chat/send-voice`، `/chat/send-video-note` |
| نظرسنجی | `vote_poll`، `retract_poll_vote`، `close_poll`، `poll_states`، `poll_voters` | `/chat/polls…` |
| بازی | `invite_game`، `accept_game`، `decline_game`، `game_move`، `resign_game`، `game` | `/chat/games…` |
| زمان‌بندی | `schedule_message`، `scheduled_counts`، `scheduled_in_room`، `update_scheduled`، `send_scheduled_now`، `delete_scheduled`، `scheduled_files`، `update_scheduled_file`، `publish_scheduled_file`، `delete_scheduled_file` | `/chat/scheduled…`، `/files/scheduled…` |
| مدیریت/تنظیمات | `promote_admin`، `kick_user`، `ban_user`، `mute_user`، `restrict_user`، `set_room_read_only`، `set_room_hidden_from`، `pin_message` … | `/chat/rooms…` |
| موزیک | `music_search`، `music_discover`، `music_playlists`، `music_liked`، `music_queue`، `resong`، `music_charts`، `playlist_collaborators`، `public_playlist` | `/music…` |
| تماس | `ice_servers`، `room_call` | `/calls…` |
| vpoints | `vpoints_balance`، `transfer_vpoints`، `topup_vpoints`، `vpoints_transactions` | `/vpoints…` |
| پیکربندی | `app_config`، `upload_limits` | `/app/config`، `/app/upload-limits` |
| نوتیفیکیشن | `notifications`، `notification_tab_counts`، `mentions_and_comments`، `votes_and_likes`، `new_vaslers`، `clear_notifications`، `delete_notifications`، `restore_notifications`، `notification_settings` | `/notifications…`، `/chat/notifications/settings` |
| کشف/حضور چت | `discover_rooms`، `recommended_rooms`، `global_top`، `open_private_chat`، `saved_messages_room`، `create_room_check`، `search_chat_users`، `room_preview`، `common_rooms`، `general_online_users` | `/chat…` |
| خواندن و منشن | `mark_messages_seen`، `newer_messages`، `messages_around`، `search_room_messages`، `message_date_anchor`، `room_mentions`، `check_mentions`، `unread_rooms`، `rooms_with_unread`، `mark_rooms_read`، `room_hidden_from`، `check_room_custom_id` | `/chat/messages…`، `/chat/rooms…` |
| استیکر و GIF | `send_sticker`، `stickers`، `frequent_stickers`، `popular_stickers`، `search_stickers`، `use_sticker`، `save_sticker_url`، `upload_gif`، `gif_status`، `trending_gifs`، `search_gifs`، `saved_gifs`، `save_gif`، `unsave_gif`، `send_gif`، `report_gif` | `/chat/stickers…`، `/chat/gifs…` |
| پروفایل/پیوست چت | `chat_profile`، `set_chat_display_name`، `check_chat_display_name`، `remove_attachment`، `presign_chat_thumbnail`، `chat_image_copy` | `/chat…` |
| فید و کاور | `refresh_feed`، `presign_thumbnail`، `cover_frames`، `cover_frame` | `/files…` |
| فیدپرف | `feed_prefs`، `set_feed_pref`، `clear_file_feed_pref`، `delete_feed_pref_entry`، `clear_feed_prefs`، `mute_author`، `unmute_author` | `/feed-prefs…` |
| ویدئو ادیت | `start_video_edit`، `video_edit_status`، `cancel_video_edit` | `/files/video-edit…` |
| عکس/آواتار | `upload_room_avatar`، `upload_room_banner`، `upload_profile_avatar`، `upload_profile_background`، `delete_room_photo`، `set_main_room_photo`، `remove_room_avatar`، `remove_room_banner`، `delete_profile_photo`، `set_main_profile_photo`، `remove_profile_avatar`، `remove_profile_background` | `/chat/rooms…`، `/user/profile…` |
| آرتیست | `search_artists`، `artist_songs`، `artist_songs_by_name`، `follow_artist`، `unfollow_artist`، `followed_artists`، `my_artists`، `liked_status`، `similar_songs`، `discover_shelves` | `/music…` |
| لیریک | `music_lyrics`، `set_music_lyrics`، `report_music_lyrics`، `my_lyrics_submissions`، `withdraw_lyrics_submission` | `/music/lyrics…` |
| شنیدن/فروشگاه | `download_links`، `friends_listening`، `mutual_vaslers_listening`، `listen_along`، `yt_search`، `yt_import`، `yt_import_status`، `music_store_status`، `music_store_search`، `music_store_job`، `music_play_counts`، `profile_music_browse` | `/music…`، `/music-store…` |
| پروفایل کاربر | `set_display_name`، `set_profile_emoji`، `set_profile_music`، `remove_profile_music`، `update_activity`، `report_context`، `report_user` | `/user…` |
| فولدر چت | `chat_folders`، `create_chat_folder`، `update_chat_folder`، `reorder_chat_folders`، `delete_chat_folder`، `set_chat_pins`، `reorder_chat_tabs` | `/user/chat-folders…`، `/user/chat-pins`، `/user/chat-tabs/reorder` |
| سوشال کاربر | `vaslers`، `vasling`، `user_vasls`، `toggle_vasler`، `remove_vasler`، `message_exceptions`، `clear_message_exceptions`، `referral`، `regenerate_referral`، `report_room` | `/user…` |
| تم | `themes_mine`، `theme_by_code`، `set_active_theme`، `share_theme`، `unshare_theme`، `delete_theme` | `/themes…` |

</details>

---

## امضای HMAC (سطح ۲+)

کلیدهای سطح ۲ به بالا باید امضا شوند. کتابخانه این کار را خودکار انجام می‌دهد؛ فقط `signed=True` بدهید.

<details>
<summary><b>جزئیات رشتهٔ کانونیکال و هدرها</b></summary>

رشتهٔ کانونیکال (شش خط، بدون خط آخر):

```text
v1
METHOD
path?canonical-query
timestamp
nonce
sha256hex(body)
```

هدرها: `X-Vasl-Key` (فقط شناسه)، `X-Vasl-Timestamp`، `X-Vasl-Nonce`، `X-Vasl-Signature: v1=<hex>`.

کانونیکال‌سازی کوئری (شایع‌ترین منبع خطای `signature_mismatch`): هر جفت percent-decode می‌شود، بر اساس نام و بعد مقدار مرتب می‌شود، با RFC 3986 دوباره encode می‌شود و اگر پارامتری نباشد `?` حذف می‌شود.

```python
from vasl import canonical_query, sign_headers

canonical_query("/api/v1/vasls?b=2&a=1")   # '/api/v1/vasls?a=1&b=2'
headers = sign_headers("vsk_live_x", "secret", "GET", "/api/v1/me")
```

</details>

---

## خطاها، ری‌ترای و محدودیت نرخ

همهٔ خطاها از `VaslError` ارث می‌برند:

| کلاس | معنی |
|:---|:---|
| `TransportError` | خطای شبکه/DNS/TLS/تایم‌اوت |
| `AuthenticationError` | کلید یا توکن نامعتبر |
| `SessionExpiredError` | توکن نشست رد شد (`INVALID_SESSION`) |
| `SignatureError` | امضا/نانس/تایم‌استمپ رد شد |
| `PermissionDeniedError` | اسکوپ یا سطح کلید کافی نیست |
| `NotFoundError` / `ConflictError` | ۴۰۴ / ۴۰۹ |
| `ValidationError` | پارامتر بد (`query_needs_anchor`، `offset_too_deep`) |
| `UploadTooLargeError` | سقف حجم آپلود |
| `RateLimitError` | `retry_after` را بخوانید |
| `ServerError` | خطای ۵xx |

هر خطا `status`، `code`، `message`، `message_fa`، `doc_url` و `request_id` را نگه می‌دارد. هنگام تماس با پشتیبانی `request_id` را بفرستید.

```python
from vasl import RateLimitError, SessionExpiredError, VaslError

try:
    client.feed()
except SessionExpiredError:
    client.login(...)                 # نشست تازه
except RateLimitError as exc:
    print("retry in", exc.retry_after)
except VaslError as exc:
    print(exc.status, exc.code, exc.request_id)
```

ری‌ترای خودکار فقط برای درخواست‌های idempotent (GET/HEAD/OPTIONS/PUT/DELETE) روی ۴۲۹ و ۵xx انجام می‌شود و `Retry-After` را رعایت می‌کند؛ POSTها هرگز خودکار تکرار نمی‌شوند تا پیام یا بن تکراری ساخته نشود.

در کنسول قدیمی ویندوز (cp1252) چاپ متن فارسی، خطای `UnicodeEncodeError` می‌دهد؛ یک‌بار در ابتدای برنامه صدا بزنید:

```python
from vasl.utils import enable_utf8_console

enable_utf8_console()
```

---

## CLI

```bash
vasl login --user my_name       # رمز پرسیده می‌شود؛ توکن در ~/.config/vasl/credentials.json (۰۶۰۰)
vasl me
vasl search "Ye Roozi" --limit 5
vasl rooms --public
vasl send ROOM_ID "سلام"
vasl devapi me --key vsk_live_...    # یا VASL_API_KEY
vasl devapi health --signed          # سطح ۲+
```

---

## تست و توسعه

```bash
python -m pip install -e ".[dev]"

pytest
ruff check .
ruff format --check .
```

**۲۷۰ تست، کاملاً آفلاین:** امضای HMAC با وکتورهای مستند، کپچا با هش‌های محلی، کلاینت‌ها با `FakeSession`، ربات با سوکت جعلی و مسیر realtime بدون وابستگی اختیاری. هیچ اعتبارنامه‌ای لازم نیست و هیچ درخواستی به سرور زده نمی‌شود.

---

## ساختار پروژه

<details>
<summary><b>نقشهٔ فایل‌ها</b></summary>

```text
vasl-sdk/
├── vasl/
│   ├── config.py      # میزبان‌ها و override با متغیر محیطی
│   ├── errors.py      # سلسله‌مراتب خطا و نگاشت پاسخ HTTP
│   ├── signing.py     # کانونیکال‌سازی کوئری + HMAC
│   ├── http.py        # Transport: auth، ری‌ترای، 429، PUT به storage
│   ├── models.py      # UploadResult مشترک دو سطح
│   ├── uploads.py     # جریان مشترک presign → PUT → finalize
│   ├── utils.py       # استخراج payload، claim توکن، MIME و UTF-8
│   ├── captcha.py     # حل‌کنندهٔ Cap PoW (FNV-1a + xorshift32 + SHA-256)
│   ├── devapi.py      # DevClient + منابع /api/v1
│   ├── session.py     # SessionClient برای /api
│   ├── _session/      # mixinهای دامنه‌ای SessionClient
│   ├── realtime.py    # Realtime روی Socket.IO
│   ├── bot.py         # VaslBot، Context، Message، Command
│   └── cli.py         # دستور vasl
├── examples/          # ۵ مثال قابل اجرا
├── assets/            # بنر README
└── tests/             # تست‌های آفلاین (بدون تماس با سرور)
```

</details>

---

## امنیت و محدودیت‌ها

> [!WARNING]
> **توکن = رمز.** JWT را در کد، گیت یا لاگ قرار ندهید؛ از متغیر محیطی یا فایل `0600` استفاده کنید.

- کتابخانه توکن را فقط به دامنهٔ خود API می‌فرستد و برای دانلود از CDN هدر `Authorization` اضافه نمی‌کند.
- مسیرهای داخلی (`SessionClient`) مستند رسمی ندارند و ممکن است تغییر کنند؛ برای محصول جدی از `DevClient` استفاده کنید.
- محدودیت نرخ و ضداسپم سرور را رعایت کنید. رفتار اسپم‌گونه باعث فریز شدن اکانت می‌شود.
- ویس/WebRTC (پخش Opus و RTP) در محدودهٔ این نسخه نیست؛ فقط سیگنالینگ و ICE در دسترس است.
- کپچا فقط برای ورود قانونی اکانت خودتان پیاده شده است؛ این کتابخانه مکانیزم دور زدن محدودیت، ساخت انبوه حساب یا بروت‌فورس ندارد.
- این پکیج برای استفادهٔ قانونی روی اکانت خودتان است؛ قوانین و شرایط وصل را رعایت کنید.

---

## سوالات متداول

<details>
<summary><b>این SDK رسمی است؟</b></summary>

نه. یک کلاینت مستقل برای vasl.social است. `DevClient` روی API رسمی توسعه‌دهنده کار می‌کند، اما خود پروژه وابسته به تیم وصل نیست.
</details>

<details>
<summary><b>کدام کلاینت را انتخاب کنم؟</b></summary>

اگر کلید `vsk_...` دارید، `DevClient`؛ پایدارتر است و اسکوپ‌ها و محدودیت نرخ مشخصی دارد. اگر می‌خواهید مثل خود اپ وارد شوید، چت کنید، فایل آپلود کنید یا موزیک بگیرید، `SessionClient` را انتخاب کنید (به‌همراه `Realtime` برای پیام زنده).
</details>

<details>
<summary><b>توکن نشست را از کجا بیاورم؟</b></summary>

از Local Storage مرورگر بعد از ورود به `vasl.social`، کلید `vasl_jwt_token` را کپی کنید. یا با `SessionClient().login(user, password)` که کپچا را خودکار حل می‌کند. توکن را commit نکنید.
</details>

<details>
<summary><b>تفاوت ۴۰۱ و ۴۰۳ چیست؟</b></summary>

۴۰۱ یعنی اعتبارنامه نامعتبر یا منقضی (`SessionExpiredError` وقتی کد نشست باشد). ۴۰۳ یعنی اعتبارنامه معتبر است ولی اسکوپ/سطح کلید یا نقش شما اجازهٔ آن کار را نمی‌دهد (`PermissionDeniedError`).
</details>

<details>
<summary><b>چرا POSTها ری‌ترای نمی‌شوند؟</b></summary>

چون ارسال دوبارهٔ یک POST می‌تواند پیام، کامنت یا بن تکراری بسازد. ری‌ترای خودکار فقط روی متدهای idempotent و فقط برای ۴۲۹/۵xx انجام می‌شود.
</details>

<details>
<summary><b>روی ویندوز برای متن فارسی خطا می‌گیرم.</b></summary>

یک‌بار `enable_utf8_console()` را صدا بزنید. اگر دستور `vasl` در `PATH` نبود، از `python -m vasl` استفاده کنید.
</details>

<details>
<summary><b>صدای ویس‌چت را هم پخش می‌کند؟</b></summary>

نه. سیگنالینگ، رویدادهای `vc:*` و دریافت سرورهای ICE پشتیبانی می‌شوند، اما پخش/دریافت Opus و RTP در محدودهٔ این نسخه نیست.
</details>

---

## مشارکت

- باگ یا رفتار مشکوک API را در [Issues](https://github.com/TahaPsycho/vasl-lib/issues) ثبت کنید؛ `request_id` و نسخهٔ پایتون را ضمیمه کنید.
- برای تغییر کد: تست جدید اضافه کنید، `pytest` و `ruff check .` را سبز نگه دارید و در PR توضیح دهید چه رفتاری تغییر کرده است.
- برای رفتارهای مستند‌نشدهٔ `SessionClient`، نمونهٔ درخواست/پاسخ (بدون توکن) بیشترین کمک را می‌کند.

---

## لایسنس

MIT — [LICENSE](LICENSE)

**نویسنده:** Taha Psycho · [README انگلیسی](README.en.md)

<div align="center">
  <sub>ساخته‌شده برای جامعهٔ وصل · بدون وابستگی رسمی به تیم وصل</sub>
</div>
