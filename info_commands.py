"""Information commands ($ping, $info, $me, $members, $online, $profile, $top, $whois, $link)."""
from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

from vasl import SessionClient
from vasl.bot import Message
from vasl.utils import extract_items

ROLE_FA = {
    "owner": "👑 مالک",
    "admin": "🛡️ ادمین",
    "member": "👤 عضو",
}

ROOM_TYPE_FA = {
    "group": "گروه",
    "channel": "کانال",
    "private": "پیام خصوصی (PV)",
    "dm": "پیام خصوصی (PV)",
}


def _as_dict(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _user_name(obj: Any) -> str:
    d = _as_dict(obj)
    nested = _as_dict(d.get("user"))
    for src in (d, nested):
        for key in ("displayName", "chatDisplayName", "username", "name"):
            val = src.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
    return "نامشخص"


def _user_id(obj: Any) -> str:
    d = _as_dict(obj)
    nested = _as_dict(d.get("user"))
    for src in (d, nested):
        for key in ("userId", "_id", "id"):
            val = src.get(key)
            if val:
                return str(val)
    return ""


def _pick_int(d: Dict[str, Any], *keys: str) -> Optional[int]:
    for key in keys:
        val = d.get(key)
        if isinstance(val, bool):
            continue
        if isinstance(val, (int, float)):
            return int(val)
        if isinstance(val, list):
            return len(val)
    return None


def _reply_sender(msg: Message) -> tuple[str, str]:
    """Return (user_id, display_name) of the replied-to message if present."""
    reply = _as_dict(msg.reply_to)
    if not reply:
        return "", ""
    sender = _as_dict(reply.get("sender"))
    uid = str(
        reply.get("userId")
        or reply.get("senderId")
        or sender.get("userId")
        or sender.get("_id")
        or sender.get("id")
        or ""
    )
    name = str(
        sender.get("displayName")
        or reply.get("displayName")
        or reply.get("senderName")
        or ""
    )
    return uid, name


def _format_user_card(
    profile: Dict[str, Any],
    *,
    title: str = "👤 اطلاعات کاربر",
    role: Optional[str] = None,
    fallback_id: str = "",
    fallback_name: str = "",
) -> str:
    inner = _as_dict(profile.get("user")) or profile
    name = _user_name(inner)
    if name == "نامشخص" and fallback_name:
        name = fallback_name
    uid = _user_id(inner) or fallback_id or "نامشخص"
    bio = str(inner.get("bio") or "").strip()
    emoji = str(inner.get("profileEmoji") or "").strip()
    vaslers = _pick_int(inner, "vaslersCount", "followersCount", "vaslers")
    vasling = _pick_int(inner, "vaslingCount", "followingCount", "vasling")
    vasls = _pick_int(inner, "vaslsCount", "postsCount", "filesCount")
    score = _pick_int(inner, "score", "vpoints", "points")

    header = f"{title} {emoji}".strip()
    lines = [header, ""]
    lines.append(f"🏷️ نام: {name}")
    lines.append(f"🆔 شناسه: {uid}")
    if role:
        lines.append(f"🎖️ نقش در این روم: {ROLE_FA.get(role.lower(), role)}")
    if vaslers is not None or vasling is not None:
        lines.append(
            f"👥 دنبال‌کننده‌ها: {vaslers if vaslers is not None else '-'} | "
            f"دنبال‌شونده‌ها: {vasling if vasling is not None else '-'}"
        )
    if vasls is not None:
        lines.append(f"📝 تعداد وصل‌ها: {vasls}")
    if score is not None:
        lines.append(f"⭐ امتیاز: {score}")
    if bio:
        short_bio = bio if len(bio) <= 180 else bio[:177] + "..."
        lines.append(f"📄 بیو: {short_bio}")
    return "\n".join(lines)


class InfoCommands:
    """Implements the info commands shown in the Vasl bot menu."""

    def __init__(self, client: SessionClient, *, prefix: str = "$", logger=print) -> None:
        self.client = client
        self.prefix = prefix
        self.log = logger

    def ping(self) -> str:
        t0 = time.perf_counter()
        try:
            self.client.auth_session()
            ms = int((time.perf_counter() - t0) * 1000)
            return f"🏓 Pong! ({ms}ms)"
        except Exception:
            return "🏓 Pong!"

    def _resolve_member_count(self, room_id: str, room: Dict[str, Any]) -> Optional[int]:
        """Extract the TRUE total member count (never fooled by a 10-item member page!)."""
        count_keys = (
            "totalMembers",
            "memberCount",
            "membersCount",
            "membersTotal",
            "subscribersCount",
            "subscriberCount",
            "participantsCount",
            "usersCount",
            "total",
        )

        def _scan_numeric(obj: Any) -> Optional[int]:
            d = _as_dict(obj)
            for key in count_keys:
                val = d.get(key)
                if isinstance(val, bool):
                    continue
                if isinstance(val, (int, float)) and int(val) > 0:
                    return int(val)
            for nested_key in ("stats", "pagination", "membersPagination", "meta", "room"):
                sub = d.get(nested_key)
                if isinstance(sub, dict):
                    for key in count_keys:
                        val = sub.get(key)
                        if not isinstance(val, bool) and isinstance(val, (int, float)) and int(val) > 0:
                            return int(val)
            return None

        # 1. Check explicit numeric count in /info payload
        found = _scan_numeric(room)
        if found is not None:
            return found

        # 2. Check /init payload (often carries totalMembers / pagination.total)
        try:
            init_payload = _as_dict(self.client.room_init(room_id, members_limit=1))
            found = _scan_numeric(init_payload)
            if found is not None:
                return found
        except Exception:
            pass

        # 3. Check /summary payload
        try:
            summary_payload = _as_dict(self.client.room_summary(room_id))
            found = _scan_numeric(summary_payload)
            if found is not None:
                return found
        except Exception:
            pass

        # 4. Check my_rooms() listing for this room_id
        try:
            for item in self.client.my_rooms():
                if isinstance(item, dict):
                    rid = str(item.get("roomId") or item.get("id") or item.get("_id") or "")
                    if rid == room_id:
                        found = _scan_numeric(item)
                        if found is not None:
                            return found
                        break
        except Exception:
            pass

        # 5. Last resort: length of members list if present
        raw_members = room.get("members")
        if isinstance(raw_members, list) and raw_members:
            return len(raw_members)
        return None

    def info(self, room_id: str) -> str:
        try:
            room = _as_dict(self.client.room(room_id))
        except Exception as exc:
            return f"❌ دریافت اطلاعات روم ناموفق بود: {exc}"

        name = str(room.get("name") or room.get("title") or "بدون نام")
        rtype_raw = str(room.get("roomType") or room.get("type") or "group").lower()
        rtype = ROOM_TYPE_FA.get(rtype_raw, rtype_raw)
        members_count = self._resolve_member_count(room_id, room)
        online_count = _pick_int(room, "onlineCount", "activeCount", "onlineMembersCount")
        custom_id = str(room.get("customId") or room.get("slug") or "").strip()
        desc = str(room.get("description") or "").strip()
        read_only = bool(room.get("readOnly"))

        lines = [f"ℹ️ اطلاعات {rtype}", ""]
        lines.append(f"📌 نام: {name}")
        lines.append(f"🆔 شناسه: {room_id}")
        if custom_id:
            lines.append(f"🔖 آیدی اختصاصی: @{custom_id}")
        if members_count is not None:
            lines.append(f"👥 تعداد اعضا: {members_count}")
        if online_count is not None:
            lines.append(f"🟢 آنلاین: {online_count}")
        lines.append(f"🔒 حالت فقط-ادمین: {'فعال' if read_only else 'غیرفعال'}")
        if desc:
            short_desc = desc if len(desc) <= 180 else desc[:177] + "..."
            lines.append(f"📝 توضیحات: {short_desc}")
        return "\n".join(lines)

    def me(self, msg: Message) -> str:
        profile: Dict[str, Any] = {}
        try:
            if msg.sender_id:
                profile = _as_dict(self.client.user_profile(msg.sender_id))
        except Exception:
            profile = {}
        role: Optional[str] = None
        try:
            role = self.client.room_role(msg.room_id, msg.sender_id, query=msg.sender_name)
        except Exception:
            role = None
        return _format_user_card(
            profile,
            title="🪪 اطلاعات شما",
            role=role,
            fallback_id=msg.sender_id,
            fallback_name=msg.sender_name or "نامشخص",
        )

    def members(self, room_id: str) -> str:
        try:
            items = self.client.search_room_members(room_id, "")
        except Exception as exc:
            return f"❌ دریافت لیست اعضا ناموفق بود: {exc}"

        if not items:
            return "👥 لیستی از اعضا دریافت نشد."

        lines = [f"👥 اعضای روم ({len(items)} نفر نمایش‌داده‌شده):", ""]
        for idx, member in enumerate(items[:25], 1):
            d = _as_dict(member)
            name = _user_name(d)
            role = str(d.get("role") or d.get("roomRole") or "member").lower()
            badge = "👑" if role == "owner" else ("🛡️" if role == "admin" else "👤")
            lines.append(f"{idx}. {badge} {name}")
        if len(items) > 25:
            lines.append(f"\n… و {len(items) - 25} عضو دیگر")
        return "\n".join(lines)

    def online(self, room_id: str) -> str:
        users: List[Any] = []
        source_label = "آنلاین‌های این روم"
        try:
            raw = self.client.active_members(room_id)
            users = extract_items(raw, "members", "users", "activeMembers", "online")
        except Exception:
            users = []

        if not users:
            try:
                raw = self.client.general_online_users()
                users = extract_items(raw, "users", "members", "online")
                source_label = "کاربران آنلاین وصل"
            except Exception as exc:
                return f"❌ دریافت لیست آنلاین‌ها ناموفق بود: {exc}"

        if not users:
            return "🟢 در حال حاضر کاربر آنلاینی گزارش نشد."

        lines = [f"🟢 {source_label} ({len(users)} نفر):", ""]
        for idx, user in enumerate(users[:25], 1):
            lines.append(f"{idx}. 🟢 {_user_name(user)}")
        if len(users) > 25:
            lines.append(f"\n… و {len(users) - 25} نفر دیگر")
        return "\n".join(lines)

    def lookup_user(self, query: str) -> Optional[Dict[str, Any]]:
        clean = query.strip().lstrip("@")
        if not clean:
            return None

        try:
            found = self.client.user_by_mention(clean)
            if isinstance(found, dict) and (_user_id(found) or found.get("displayName")):
                uid = _user_id(found)
                if uid:
                    try:
                        full = _as_dict(self.client.user_profile(uid))
                        if full:
                            return {**found, **full}
                    except Exception:
                        pass
                return found
        except Exception:
            pass

        try:
            raw = self.client.search_chat_users(clean)
            items = extract_items(raw, "users")
            if items:
                pick = next(
                    (
                        item
                        for item in items
                        if _user_name(item).lower() == clean.lower()
                    ),
                    items[0],
                )
                uid = _user_id(pick)
                if uid:
                    try:
                        full = _as_dict(self.client.user_profile(uid))
                        if full:
                            return {**pick, **full}
                    except Exception:
                        pass
                return _as_dict(pick)
        except Exception:
            pass

        try:
            direct = _as_dict(self.client.user_profile(clean))
            if direct and (_user_id(direct) or direct.get("displayName") or direct.get("user")):
                return direct
        except Exception:
            pass

        return None

    def profile(self, msg: Message, args: List[str]) -> str:
        query = " ".join(args).strip()
        if query:
            found = self.lookup_user(query)
            if not found:
                return "❌ کاربر پیدا نشد"
            uid = _user_id(found)
            role = None
            if uid:
                try:
                    role = self.client.room_role(msg.room_id, uid, query=_user_name(found))
                except Exception:
                    role = None
            return _format_user_card(found, title="👤 پروفایل کاربر", role=role)

        reply_uid, reply_name = _reply_sender(msg)
        target_id = reply_uid or msg.sender_id
        target_name = reply_name or msg.sender_name or ""
        found = self.lookup_user(target_id) or {}
        role = None
        if target_id:
            try:
                role = self.client.room_role(msg.room_id, target_id, query=target_name)
            except Exception:
                role = None
        return _format_user_card(
            found,
            title="👤 پروفایل کاربر",
            role=role,
            fallback_id=target_id,
            fallback_name=target_name,
        )

    def whois(self, msg: Message, args: List[str]) -> str:
        query = " ".join(args).strip()
        if not query:
            reply_uid, reply_name = _reply_sender(msg)
            if reply_uid:
                return self.profile(msg, [])
            return f"❓ نام کاربر را بنویس! مثال:\n{self.prefix}whois username"

        found = self.lookup_user(query)
        if not found:
            return "❌ کاربر پیدا نشد"

        uid = _user_id(found)
        role = None
        if uid:
            try:
                role = self.client.room_role(msg.room_id, uid, query=_user_name(found))
            except Exception:
                role = None
        return _format_user_card(found, title="🔍 نتیجه جستجوی کاربر", role=role)

    def top(self) -> str:
        rooms: List[Any] = []
        try:
            raw = self.client.global_top()
            rooms = extract_items(raw, "rooms", "topRooms", "groups")
        except Exception:
            rooms = []

        if not rooms:
            try:
                rooms = self.client.public_rooms()
                rooms.sort(
                    key=lambda r: _pick_int(_as_dict(r), "memberCount", "membersCount", "members") or 0,
                    reverse=True,
                )
            except Exception as exc:
                return f"❌ دریافت لیست برترین روم‌ها ناموفق بود: {exc}"

        if not rooms:
            return "🏆 رومی برای نمایش پیدا نشد."

        lines = ["🏆 برترین روم‌ها", ""]
        for idx, room in enumerate(rooms[:10], 1):
            d = _as_dict(room)
            name = str(d.get("name") or d.get("title") or "بدون نام")
            count = _pick_int(d, "memberCount", "membersCount", "members")
            suffix = f" ({count} عضو)" if count is not None else ""
            lines.append(f"{idx}. {name}{suffix}")
        return "\n".join(lines)

    def link(self, msg: Message, args: List[str]) -> str:
        if args:
            target = args[0].strip().lstrip("@")
            return f"🔗 لینک پروفایل:\nhttps://vasl.social/#!/profile/{target}"
        try:
            room = _as_dict(self.client.room(msg.room_id))
        except Exception:
            room = {}
        custom_id = str(room.get("customId") or room.get("slug") or "").strip()
        invite_url = str(room.get("inviteLink") or room.get("link") or "").strip()
        name = str(room.get("name") or room.get("title") or msg.room_id)
        if invite_url:
            return f"🔗 لینک {name}:\n{invite_url}"
        ref = custom_id or msg.room_id
        return (
            f"🔗 لینک روم «{name}»:\n"
            f"https://vasl.social/#!/chat/{ref}\n"
            f"🆔 شناسه: {msg.room_id}"
        )
