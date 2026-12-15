"""Group moderation commands for Vasl rooms/channels (admin + bot owner only)."""
from __future__ import annotations

import threading
import time
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from vasl import PermissionDeniedError, SessionClient, VaslError
from vasl.bot import Message
from vasl.utils import extract_items, normalize_digits
from vasl.moderation import is_admin_role

from info_commands import InfoCommands, _as_dict, _reply_sender, _user_id, _user_name

MOD_COMMAND_NAMES = {
    "kick", "اخراج",
    "ban", "بن",
    "unban", "رفع_بن", "انبن",
    "banned", "بنها",
    "mute", "سکوت", "میوت",
    "unmute", "رفع_سکوت", "انمیوت",
    "restrict", "محدود",
    "unrestrict", "رفع_محدودیت",
    "restricted", "محدودها",
    "promote", "ادمین",
    "demote", "عزل",
    "title", "لقب",
    "lock", "قفل",
    "unlock", "باز",
    "pin", "پین",
    "unpin", "انپین",
    "unpinall", "پاکپین",
    "purge", "پاکسازی",
    "clear", "cls", "کلیر", "پاک_کردن", "حذف_پیام",
}


class ModerationCommands:
    """Handles group moderation commands with fail-closed role verification."""

    def __init__(
        self,
        client: SessionClient,
        info: InfoCommands,
        my_id: str,
        owner_ids_fn: Callable[[], Set[str]],
        is_owner_fn: Callable[[Message], bool],
        send_fn: Callable[..., Any],
        is_bot_admin_fn: Optional[Callable[[Message], bool]] = None,
        *,
        prefix: str = "$",
        max_clear_count: int = 100,
        recent_ids_fn: Optional[Callable[[str], List[Tuple[str, str]]]] = None,
        forget_ids_fn: Optional[Callable[[str, Set[str]], None]] = None,
        logger: Callable[..., None] = print,
    ) -> None:
        self.client = client
        self.info = info
        self.my_id = my_id
        self.owner_ids_fn = owner_ids_fn
        self.is_owner_fn = is_owner_fn
        self.is_bot_admin_fn = is_bot_admin_fn
        self.send_fn = send_fn
        self.prefix = prefix
        self.max_clear_count = max(1, int(max_clear_count))
        self.recent_ids_fn = recent_ids_fn
        self.forget_ids_fn = forget_ids_fn
        self.log = logger

        self._role_cache: Dict[Tuple[str, str], Tuple[Optional[str], float]] = {}
        self._role_lock = threading.Lock()
        self.role_cache_ttl = 45.0

    def _sender_is_allowed(self, msg: Message) -> bool:
        if self.is_owner_fn(msg):
            return True
        if self.is_bot_admin_fn is not None and self.is_bot_admin_fn(msg):
            return True
        if msg.sender_id == self.my_id:
            return True
        key = (msg.room_id, msg.sender_id)
        now = time.monotonic()
        with self._role_lock:
            cached = self._role_cache.get(key)
        if cached is not None and (now - cached[1]) < self.role_cache_ttl:
            return is_admin_role(cached[0])
        try:
            role = self.client.room_role(msg.room_id, msg.sender_id, query=msg.sender_name)
        except Exception as exc:
            self.log(f"[mod] room_role lookup failed for {msg.sender_id} in {msg.room_id}: {exc}")
            return False
        with self._role_lock:
            self._role_cache[key] = (role, now)
            if len(self._role_cache) > 512:
                self._role_cache.clear()
        return is_admin_role(role)

    def _is_protected(self, target_id: str) -> bool:
        if not target_id:
            return False
        return target_id == self.my_id or target_id in self.owner_ids_fn()

    def _resolve_target(
        self, msg: Message, args: List[str]
    ) -> Tuple[str, str, List[str]]:
        reply_uid, reply_name = _reply_sender(msg)
        if reply_uid:
            return reply_uid, (reply_name or reply_uid), list(args)

        if not args:
            return "", "", []

        token = args[0].strip().lstrip("@")
        rest = list(args[1:])

        if token.isdigit():
            found = self.info.lookup_user(token)
            name = _user_name(found) if found else token
            return token, (name if name != "نامشخص" else token), rest

        try:
            members = self.client.search_room_members(msg.room_id, token)
            for member in members:
                if _user_name(member).lower() == token.lower():
                    uid = _user_id(member)
                    if uid:
                        return uid, _user_name(member), rest
            if members:
                uid = _user_id(members[0])
                if uid:
                    return uid, _user_name(members[0]), rest
        except Exception:
            pass

        found = self.info.lookup_user(token)
        if found:
            uid = _user_id(found)
            if uid:
                return uid, _user_name(found), rest

        return "", "", rest

    def _reply(self, room_id: str, text: str, ttl: Optional[float] = 18.0) -> None:
        self.send_fn(room_id, text, ttl=ttl)

    def _format_error(self, exc: Exception) -> str:
        if isinstance(exc, PermissionDeniedError):
            return "❌ ربات در این گروه دسترسی ادمین کافی برای انجام این کار ندارد."
        if isinstance(exc, ValueError):
            return f"⚠️ ورودی نامعتبر است: {exc}"
        if isinstance(exc, VaslError):
            return f"❌ خطای سرور وصل: {exc}"
        return f"❌ خطا در اجرای دستور: {exc}"

    def _fetch_room_messages_for_clear(self, room_id: str, needed: int) -> Dict[str, str]:
        """Collect up to `needed` newest message IDs from memory + Vasl history (paginated)."""
        candidates: Dict[str, str] = {}
        if self.recent_ids_fn is not None:
            for ts, mid in self.recent_ids_fn(room_id):
                if mid:
                    candidates[mid] = ts

        def _ingest(items: Any) -> Optional[str]:
            oldest_id: Optional[str] = None
            oldest_key: Optional[Tuple[str, str]] = None
            for raw_m in items or []:
                if not isinstance(raw_m, dict):
                    continue
                parsed = Message.from_socket(raw_m)
                mid = parsed.message_id or ""
                if not mid:
                    continue
                ts = str(parsed.created_at or "")
                if mid not in candidates or (ts and not candidates[mid]):
                    candidates[mid] = ts
                k = (ts, mid)
                if oldest_key is None or k < oldest_key:
                    oldest_key = k
                    oldest_id = mid
            return oldest_id

        # 1. Primary endpoint: /chat/rooms/:id/messages-init
        oldest_id: Optional[str] = None
        try:
            first_page = self.client.room_messages(room_id, limit=min(100, needed + 10))
            oldest_id = _ingest(first_page)
        except Exception:
            try:
                first_page = self.client.room_messages(room_id)
                oldest_id = _ingest(first_page)
            except Exception as exc:
                self.log(f"[clear] room_messages failed in {room_id}: {exc}")

        # 2. If we still need more messages (e.g. $clear 50 or $clear 100), paginate backwards
        pages_left = 4
        while len(candidates) < needed + 2 and oldest_id and pages_left > 0:
            pages_left -= 1
            prev_count = len(candidates)
            page_items: List[Any] = []
            try:
                raw_resp = self.client.transport.get(
                    f"/chat/messages/{room_id}",
                    params={"before": oldest_id, "limit": 50},
                )
                page_items = extract_items(raw_resp, "messages", "items")
            except Exception:
                try:
                    page_items = self.client.room_messages(room_id, before=oldest_id, limit=50)
                except Exception:
                    break
            if not page_items:
                break
            new_oldest = _ingest(page_items)
            if not new_oldest or new_oldest == oldest_id or len(candidates) == prev_count:
                break
            oldest_id = new_oldest

        return candidates

    def _handle_clear(self, msg: Message, args: List[str]) -> None:
        p = self.prefix
        room_id = msg.room_id
        if not args:
            self._reply(room_id, f"❓ تعداد پیام‌ها را مشخص کن! مثال:\n{p}clear 50", ttl=10.0)
            return

        try:
            count = int(normalize_digits(args[0]))
        except ValueError:
            self._reply(room_id, f"⚠️ لطفاً یک عدد معتبر وارد کن! مثال:\n{p}clear 50", ttl=10.0)
            return

        if count < 1:
            self._reply(room_id, "⚠️ عدد باید حداقل ۱ باشد.", ttl=8.0)
            return

        count = min(count, self.max_clear_count)
        cmd_msg_id = msg.message_id or ""

        candidates = self._fetch_room_messages_for_clear(room_id, count + 2)
        candidates.pop(cmd_msg_id, None)

        ordered_ids = sorted(
            candidates.keys(),
            key=lambda mid: (candidates[mid], mid),
            reverse=True,
        )
        targets = ordered_ids[:count]

        if not targets:
            self._reply(room_id, "ℹ️ پیامی برای پاک کردن پیدا نشد.", ttl=6.0)
            return

        # Include the $clear command itself in deletion so the group stays spotless
        delete_ids = ([cmd_msg_id] if cmd_msg_id else []) + targets
        deleted_ok = 0
        perm_denied = False

        # Fast path: Vasl batch delete (1 API call per 50 messages!)
        chunk_size = 50
        for start in range(0, len(delete_ids), chunk_size):
            chunk = delete_ids[start : start + chunk_size]
            try:
                self.client.batch_delete_messages(room_id, chunk)
                deleted_ok += sum(1 for mid in chunk if mid != cmd_msg_id)
                if start + chunk_size < len(delete_ids):
                    time.sleep(0.35)
            except PermissionDeniedError:
                perm_denied = True
                break
            except Exception as batch_exc:
                self.log(f"[clear] batch_delete failed in {room_id}, falling back per-message: {batch_exc}")
                for mid in chunk:
                    try:
                        self.client.delete_message(mid)
                        if mid != cmd_msg_id:
                            deleted_ok += 1
                    except PermissionDeniedError:
                        perm_denied = True
                        break
                    except Exception:
                        pass
                    time.sleep(0.18)
                if perm_denied:
                    break

        if self.forget_ids_fn is not None:
            self.forget_ids_fn(room_id, set(delete_ids))

        if perm_denied and deleted_ok == 0:
            self._reply(
                room_id,
                "❌ ربات در این گروه دسترسی ادمین برای حذف پیام اعضای دیگر را ندارد.",
                ttl=10.0,
            )
            return

        self.log(f"[mod] clear {deleted_ok}/{len(targets)} message(s) in {room_id} by {msg.sender_id}")
        self._reply(room_id, f"🧹 تعداد {deleted_ok} پیام اخیر گروه پاک شد.", ttl=5.0)

    def handle(self, cmd: str, args: List[str], msg: Message) -> None:
        p = self.prefix
        room_id = msg.room_id
        if not self._sender_is_allowed(msg):
            self._reply(room_id, "⛔ این دستور فقط مخصوص ادمین‌های گروه و صاحب ربات است.", ttl=8.0)
            return

        try:
            if cmd in {"clear", "cls", "کلیر", "پاک_کردن", "حذف_پیام"}:
                self._handle_clear(msg, args)
                return

            elif cmd in {"kick", "اخراج"}:
                uid, name, _ = self._resolve_target(msg, args)
                if not uid:
                    self._reply(room_id, f"❓ روی پیام کاربر ریپلای کن یا نامش را بنویس. مثال:\n{p}kick username")
                    return
                if self._is_protected(uid):
                    self._reply(room_id, "🛡️ امکان اخراج صاحب ربات یا خود ربات وجود ندارد.")
                    return
                self.client.kick_user(room_id, uid)
                self.log(f"[mod] kick {uid} ({name}) in {room_id} by {msg.sender_id}")
                self._reply(room_id, f"👢 کاربر «{name}» از گروه اخراج شد.")

            elif cmd in {"ban", "بن"}:
                uid, name, rest = self._resolve_target(msg, args)
                if not uid:
                    self._reply(room_id, f"❓ روی پیام کاربر ریپلای کن یا نامش را بنویس. مثال:\n{p}ban username اسپم")
                    return
                if self._is_protected(uid):
                    self._reply(room_id, "🛡️ امکان بن کردن صاحب ربات یا خود ربات وجود ندارد.")
                    return
                reason = " ".join(rest).strip()
                self.client.ban_user(room_id, uid, reason=reason)
                self.log(f"[mod] ban {uid} ({name}) in {room_id} reason={reason!r} by {msg.sender_id}")
                extra = f"\n📝 دلیل: {reason}" if reason else ""
                self._reply(room_id, f"🔨 کاربر «{name}» از گروه بن شد.{extra}")

            elif cmd in {"unban", "رفع_بن", "انبن"}:
                uid, name, _ = self._resolve_target(msg, args)
                if not uid:
                    self._reply(room_id, f"❓ نام یا شناسه کاربر را بنویس. مثال:\n{p}unban username")
                    return
                self.client.unban_user(room_id, uid)
                self.log(f"[mod] unban {uid} ({name}) in {room_id} by {msg.sender_id}")
                self._reply(room_id, f"✅ بن کاربر «{name}» برداشته شد.")

            elif cmd in {"banned", "بنها"}:
                items = self.client.banned_users(room_id)
                if not items:
                    self._reply(room_id, "✅ هیچ کاربری در لیست بن این گروه نیست.")
                    return
                lines = [f"🚫 کاربران بن‌شده ({len(items)} نفر):", ""]
                for idx, entry in enumerate(items[:25], 1):
                    lines.append(f"{idx}. {_user_name(entry)} ({_user_id(entry)})")
                self._reply(room_id, "\n".join(lines), ttl=30.0)

            elif cmd in {"mute", "سکوت", "میوت"}:
                uid, name, rest = self._resolve_target(msg, args)
                if not uid:
                    self._reply(room_id, f"❓ روی پیام کاربر ریپلای کن یا نامش را بنویس. مثال:\n{p}mute username 10m")
                    return
                if self._is_protected(uid):
                    self._reply(room_id, "🛡️ امکان سکوت کردن صاحب ربات یا خود ربات وجود ندارد.")
                    return
                duration = " ".join(rest).strip() or None
                self.client.mute_user(room_id, uid, duration=duration)
                self.log(f"[mod] mute {uid} ({name}) duration={duration!r} in {room_id} by {msg.sender_id}")
                dur_label = duration if duration else "دائمی"
                self._reply(room_id, f"🔇 کاربر «{name}» سکوت شد.\n⏱️ مدت: {dur_label}")

            elif cmd in {"unmute", "رفع_سکوت", "انمیوت"}:
                uid, name, _ = self._resolve_target(msg, args)
                if not uid:
                    self._reply(room_id, f"❓ روی پیام کاربر ریپلای کن یا نامش را بنویس. مثال:\n{p}unmute username")
                    return
                self.client.unmute_user(room_id, uid)
                self.log(f"[mod] unmute {uid} ({name}) in {room_id} by {msg.sender_id}")
                self._reply(room_id, f"🔊 سکوت کاربر «{name}» برداشته شد.")

            elif cmd in {"restrict", "محدود"}:
                uid, name, rest = self._resolve_target(msg, args)
                if not uid or not rest:
                    self._reply(
                        room_id,
                        f"❓ مثال استفاده:\n{p}restrict username images,video 30m\n"
                        "(کلیدها: text, images, video, gif, file, audio, sticker, vasl, all)",
                    )
                    return
                if self._is_protected(uid):
                    self._reply(room_id, "🛡️ امکان محدود کردن صاحب ربات یا خود ربات وجود ندارد.")
                    return
                restrictions = rest[0]
                duration = " ".join(rest[1:]).strip() or None
                self.client.restrict_user(room_id, uid, restrictions, duration=duration)
                self.log(f"[mod] restrict {uid} ({restrictions}, {duration}) in {room_id} by {msg.sender_id}")
                dur_label = duration if duration else "دائمی"
                self._reply(
                    room_id,
                    f"🚫 محدودیت روی «{name}» اعمال شد.\n📌 موارد: {restrictions} | ⏱️ مدت: {dur_label}",
                )

            elif cmd in {"unrestrict", "رفع_محدودیت"}:
                uid, name, _ = self._resolve_target(msg, args)
                if not uid:
                    self._reply(room_id, "❓ روی پیام کاربر ریپلای کن یا نامش را بنویس.")
                    return
                self.client.unrestrict_user(room_id, uid)
                self.log(f"[mod] unrestrict {uid} ({name}) in {room_id} by {msg.sender_id}")
                self._reply(room_id, f"✅ همه محدودیت‌های کاربر «{name}» برداشته شد.")

            elif cmd in {"restricted", "محدودها"}:
                items = self.client.restricted_users(room_id)
                if not items:
                    self._reply(room_id, "✅ هیچ کاربر محدود یا سکوت‌شده‌ای در این گروه نیست.")
                    return
                lines = [f"🔇 کاربران محدود/سکوت‌شده ({len(items)} نفر):", ""]
                for idx, entry in enumerate(items[:25], 1):
                    lines.append(f"{idx}. {_user_name(entry)} ({_user_id(entry)})")
                self._reply(room_id, "\n".join(lines), ttl=30.0)

            elif cmd in {"promote", "ادمین"}:
                uid, name, _ = self._resolve_target(msg, args)
                if not uid:
                    self._reply(room_id, "❓ روی پیام کاربر ریپلای کن یا نامش را بنویس.")
                    return
                self.client.promote_admin(room_id, uid)
                self.log(f"[mod] promote {uid} ({name}) in {room_id} by {msg.sender_id}")
                self._reply(room_id, f"🛡️ کاربر «{name}» به ادمین گروه ارتقا یافت.")

            elif cmd in {"demote", "عزل"}:
                uid, name, _ = self._resolve_target(msg, args)
                if not uid:
                    self._reply(room_id, "❓ روی پیام کاربر ریپلای کن یا نامش را بنویس.")
                    return
                if self._is_protected(uid):
                    self._reply(room_id, "🛡️ امکان عزل صاحب ربات یا خود ربات وجود ندارد.")
                    return
                self.client.demote_admin(room_id, uid)
                self.log(f"[mod] demote {uid} ({name}) in {room_id} by {msg.sender_id}")
                self._reply(room_id, f"⬇️ دسترسی ادمین کاربر «{name}» گرفته شد.")

            elif cmd in {"title", "لقب"}:
                uid, name, rest = self._resolve_target(msg, args)
                if not uid:
                    self._reply(room_id, f"❓ روی پیام کاربر ریپلای کن و لقب را بنویس. مثال:\n{p}title استاد")
                    return
                new_title = " ".join(rest).strip()
                self.client.set_member_title(room_id, uid, new_title)
                self.log(f"[mod] title {uid} -> {new_title!r} in {room_id} by {msg.sender_id}")
                if new_title:
                    self._reply(room_id, f"🏷️ لقب «{name}» به «{new_title}» تغییر یافت.")
                else:
                    self._reply(room_id, f"🏷️ لقب کاربر «{name}» پاک شد.")

            elif cmd in {"lock", "قفل"}:
                self.client.set_room_read_only(room_id, True)
                self.log(f"[mod] lock room {room_id} by {msg.sender_id}")
                self._reply(room_id, "🔒 گروه قفل شد (فقط ادمین‌ها می‌توانند پیام بفرستند).")

            elif cmd in {"unlock", "باز"}:
                self.client.set_room_read_only(room_id, False)
                self.log(f"[mod] unlock room {room_id} by {msg.sender_id}")
                self._reply(room_id, "🔓 قفل گروه باز شد (همه اعضا می‌توانند پیام بفرستند).")

            elif cmd in {"pin", "پین"}:
                reply = _as_dict(msg.reply_to)
                target_mid = str(reply.get("_id") or reply.get("id") or reply.get("messageId") or "")
                if not target_mid:
                    self._reply(room_id, f"❓ برای پین کردن، روی پیام مورد نظر ریپلای کن و {p}pin بفرست.")
                    return
                self.client.pin_message(room_id, target_mid)
                self.log(f"[mod] pin {target_mid} in {room_id} by {msg.sender_id}")
                self._reply(room_id, "📌 پیام پین شد.")

            elif cmd in {"unpin", "انپین"}:
                reply = _as_dict(msg.reply_to)
                target_mid = str(reply.get("_id") or reply.get("id") or reply.get("messageId") or "") or None
                self.client.unpin_message(room_id, target_mid)
                self.log(f"[mod] unpin {target_mid or 'latest'} in {room_id} by {msg.sender_id}")
                self._reply(room_id, "📍 پیام از پین برداشته شد.")

            elif cmd in {"unpinall", "پاکپین"}:
                self.client.unpin_all_messages(room_id)
                self.log(f"[mod] unpinall in {room_id} by {msg.sender_id}")
                self._reply(room_id, "📍 همه پیام‌های پین‌شده برداشته شدند.")

            elif cmd in {"purge", "پاکسازی"}:
                uid, name, rest = self._resolve_target(msg, args)
                if not uid:
                    self._reply(room_id, f"❓ روی پیام کاربر ریپلای کن یا نامش را بنویس. مثال:\n{p}purge username")
                    return
                if self._is_protected(uid):
                    self._reply(room_id, "🛡️ امکان پاکسازی پیام‌های صاحب ربات یا خود ربات وجود ندارد.")
                    return
                also_ban = any(r.lower() in {"ban", "بن", "--ban"} for r in rest)
                self.client.purge_member_messages(room_id, uid, ban=also_ban)
                self.log(f"[mod] purge {uid} (ban={also_ban}) in {room_id} by {msg.sender_id}")
                suffix = " و بن شد" if also_ban else ""
                self._reply(room_id, f"🧹 تمام پیام‌های «{name}» پاکسازی{suffix}.")

        except Exception as exc:
            self.log(f"[mod] {cmd} failed in {room_id}: {exc}")
            self._reply(room_id, self._format_error(exc), ttl=12.0)
