"""Interactive numbered menu system for Vasl All-in-One Bot."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Callable, Dict, Optional, Tuple

from vasl import SessionClient
from vasl.bot import VaslBot
from vasl.utils import normalize_digits


def build_menu_texts(prefix: str = "$") -> Dict[str, str]:
    p = prefix
    return {
        "main": (
            "📖 راهنمای ربات IcyBot v5.0\n\n"
            "لطفاً بخش مورد نظر را انتخاب کنید:\n"
            "1️⃣ اطلاعات، هوش مصنوعی و ابزار — ۱۳ دستور\n"
            "2️⃣ بازی و سرگرمی — ۳۰ دستور\n"
            "3️⃣ مدیریت گروه، اخطار و ادمین‌ها — ۲۹ دستور\n"
            "0️⃣ بستن\n\n"
            "شماره را بفرست، منوی قبلی حذف می‌شود."
        ),
        "info": (
            "ℹ️ اطلاعات، هوش مصنوعی و ابزار\n\n"
            f"{p}ai <سوال/چت> | هوش مصنوعی فارسی متصل به API (Gemini / Groq)\n"
            f"{p}calc <عبارت> | ماشین‌حساب سریع (مثل {p}calc 15% از 2400)\n"
            f"{p}help | راهنما\n"
            f"{p}ping | پینگ\n"
            f"{p}info | اطلاعات گروه\n"
            f"{p}me | اطلاعات من\n"
            f"{p}members | اعضا\n"
            f"{p}online | آنلاین‌ها\n"
            f"{p}profile [نام/ریپلای] | پروفایل\n"
            f"{p}top | برترین‌ها\n"
            f"{p}whois <نام> | اطلاعات کاربر\n"
            f"{p}link | لینک روم\n"
            f"{p}delete <تعداد> | حذف آخرین پیام‌های ربات\n\n"
            "9️⃣ بازگشت   0️⃣ بستن"
        ),
        "games": (
            "🎮 بازی و سرگرمی\n\n"
            f"{p}cm | نمایش لیست بازی‌های فعال\n"
            f"{p}play [سطح] | پیوستن به بازی (ریپلای روی دعوت بازی)\n"
            f"{p}chess [e/m/h/g] | شطرنج Stockfish (یا {p}p e / m / h / g)\n"
            f"{p}xo / {p}connect4 / {p}memory / {p}rps | دوز، ۴تایی، حافظه، سنگ‌کاغذقیچی\n"
            f"{p}8ball <سوال> | پیشگوی هوشمند متصل به هوش مصنوعی API\n"
            f"{p}fal | فال حافظ تصویری\n"
            f"{p}quiz | مسابقه سرعتی و معما (و {p}quiztop)\n"
            f"{p}ship [نفر۱ نفر۲] | عشق‌سنجی درصددار 💘\n"
            f"{p}rate <موضوع> | امتیازدهی از ۱۰ ⭐\n"
            f"{p}roast / {p}compliment [کاربر/ریپلای] | تیکه دوستانه / تعریف خفن\n"
            f"{p}truth / {p}dare / {p}wyr | جرأت، حقیقت و «ترجیح میدی»\n"
            f"{p}choose <گزینه‌ها> | انتخاب قرعه بین چند گزینه\n"
            f"{p}joke / {p}quote | جوک و سخن روز\n"
            f"{p}dice [وجه] / {p}flip | تاس و سکه\n"
            f"{p}voices | لیست ویس‌های خودکار (و {p}voice on/off)\n"
            f"{p}aura | هاله روزانه ({p}auratop) | {p}remind <زمان> <متن> | یادآور\n"
            f"{p}suggestme / {p}shazam / {p}lyrics | موزیک، شزم و متن آهنگ\n"
            f"{p}chessstats | آمار برد و باخت مقابل Stockfish\n\n"
            "9️⃣ بازگشت   0️⃣ بستن"
        ),
        "mod": (
            "🛡️ مدیریت گروه، اخطار و دسترسی‌ها (ادمین و مالک)\n\n"
            f"{p}warn [کاربر/ریپلای] [دلیل] | اخطار (۳ اخطار = ۱۵د سکوت خودکار)\n"
            f"{p}unwarn / {p}warns / {p}clearwarns | مدیریت اخطارها\n"
            f"{p}addbotadmin / {p}delbotadmin / {p}botadmins | ادمین‌های ربات (مالک)\n"
            f"{p}ignore / {p}unignore / {p}ignored | محروم از ربات (مالک)\n"
            f"{p}kick / {p}ban / {p}unban / {p}banned | اخراج و بن\n"
            f"{p}mute / {p}unmute [مدت] | سکوت و رفع سکوت\n"
            f"{p}restrict / {p}unrestrict / {p}restricted | محدودیت محتوا\n"
            f"{p}promote / {p}demote / {p}title | ارتقا، عزل و لقب\n"
            f"{p}lock / {p}unlock | قفل و باز کردن گروه\n"
            f"{p}pin / {p}unpin / {p}unpinall | پین پیام\n"
            f"{p}clear <تعداد> / {p}purge [کاربر] | پاکسازی پیام‌ها\n"
            f"{p}antispam / {p}antilink / {p}welcome / {p}autoreact on/off\n\n"
            "9️⃣ بازگشت   0️⃣ بستن"
        ),
    }


@dataclass
class MenuState:
    page: str
    message_id: Optional[str]
    updated_at: float
    expected_prefix: str


class MenuManager:
    """Tracks open help menus per (room_id, sender_id) and deletes old menu messages."""

    def __init__(
        self,
        client: SessionClient,
        send_fn: Callable[..., object],
        *,
        prefix: str = "$",
        ttl_seconds: float = 240.0,
        logger: Callable[..., None] = print,
    ) -> None:
        self.client = client
        self.send_fn = send_fn
        self.prefix = prefix
        self.menu_texts = build_menu_texts(prefix)
        self.ttl_seconds = ttl_seconds
        self.log = logger
        self._lock = threading.Lock()
        self._states: Dict[Tuple[str, str], MenuState] = {}

    def _prune_locked(self, now: float) -> None:
        expired = [
            key
            for key, state in self._states.items()
            if now - state.updated_at > self.ttl_seconds
        ]
        for key in expired:
            self._states.pop(key, None)

    def note_own_message(self, room_id: str, message_id: str, content: str) -> None:
        """Fallback tracker: if socket ACK lacked message_id, capture it from new-message."""
        if not room_id or not message_id or not content:
            return
        head = content.strip().splitlines()[0] if content.strip() else ""
        if not head:
            return
        with self._lock:
            for (r_id, _), state in self._states.items():
                if r_id == room_id and not state.message_id and head.startswith(state.expected_prefix):
                    state.message_id = message_id
                    break

    def _delete_safely(self, message_id: Optional[str]) -> None:
        if not message_id:
            return
        try:
            self.client.delete_message(message_id)
        except Exception as exc:
            self.log(f"[menu] could not delete previous menu {message_id}: {exc}")

    def open_main(self, room_id: str, sender_id: str) -> None:
        self._show_page(room_id, sender_id, "main")

    def _show_page(self, room_id: str, sender_id: str, page: str) -> None:
        key = (room_id, sender_id)
        prev_id: Optional[str] = None
        now = time.monotonic()
        with self._lock:
            self._prune_locked(now)
            prev = self._states.get(key)
            if prev:
                prev_id = prev.message_id

        self._delete_safely(prev_id)

        text = self.menu_texts[page]
        ack = self.send_fn(room_id, text)
        msg_id = VaslBot.message_id_from_ack(ack)
        expected_prefix = text.splitlines()[0]
        with self._lock:
            self._states[key] = MenuState(
                page=page,
                message_id=msg_id,
                updated_at=time.monotonic(),
                expected_prefix=expected_prefix,
            )

    def handle_number_input(self, room_id: str, sender_id: str, raw_text: str) -> bool:
        """Return True if the message was consumed as a menu navigation choice."""
        choice = normalize_digits(raw_text).strip()
        if choice not in {"0", "1", "2", "3", "9"}:
            return False

        key = (room_id, sender_id)
        now = time.monotonic()
        with self._lock:
            self._prune_locked(now)
            state = self._states.get(key)

        if state is None:
            return False

        if choice == "0":
            with self._lock:
                popped = self._states.pop(key, None)
            if popped and popped.message_id:
                threading.Thread(
                    target=self._delete_safely,
                    args=(popped.message_id,),
                    daemon=True,
                ).start()
            return True

        target_page: Optional[str] = None
        if choice == "9" and state.page != "main":
            target_page = "main"
        elif choice == "1" and state.page == "main":
            target_page = "info"
        elif choice == "2" and state.page == "main":
            target_page = "games"
        elif choice == "3" and state.page == "main":
            target_page = "mod"

        if target_page is not None:
            threading.Thread(
                target=self._show_page,
                args=(room_id, sender_id, target_page),
                daemon=True,
            ).start()
            return True

        return False
