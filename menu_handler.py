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
            "📖 راهنمای ربات\n\n"
            "لطفاً بخش مورد نظر را انتخاب کنید:\n"
            "1️⃣ اطلاعات و ابزار — ۱۱ دستور\n"
            "2️⃣ بازی و سرگرمی — ۲۰ دستور\n"
            "3️⃣ مدیریت گروه (ادمین) — ۲۲ دستور\n"
            "0️⃣ بستن\n\n"
            "شماره را بفرست، منوی قبلی حذف می‌شود."
        ),
        "info": (
            "ℹ️ اطلاعات و ابزار\n\n"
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
            f"{p}xo | دوز (هوش مصنوعی)\n"
            f"{p}connect4 | چهار در یک ردیف (هوش مصنوعی)\n"
            f"{p}memory | کارت حافظه (هوش مصنوعی)\n"
            f"{p}rps | سنگ کاغذ قیچی\n"
            f"{p}chess [e/m/h/g] | شطرنج Stockfish (یا {p}p / {p}p e / {p}p m / {p}p h / {p}p g)\n"
            f"{p}dice [تعداد وجه] | تاس\n"
            f"{p}flip | سکه\n"
            f"{p}8ball <سوال> | پیشگو\n"
            f"{p}fal | فال حافظ\n"
            f"{p}quiz | مسابقه سرعتی و معما (و {p}quiztop)\n"
            f"{p}chessstats | آمار برد و باخت مقابل Stockfish\n"
            f"{p}suggestme [نام/سبک] | پیشنهاد آهنگ رندوم از موزیک وصل\n"
            f"{p}shazam | تشخیص آهنگ (ریپلای روی ویس)\n"
            f"{p}lyrics <نام> | متن آهنگ\n"
            f"{p}remind <زمان> <متن> | یادآور و تایمر (مثلاً {p}remind 10m آب)\n"
            f"{p}aura | هاله و وایب روزانه (و {p}auratop)\n"
            f"{p}voices | لیست ویس‌های خودکار (و {p}voice on/off)\n\n"
            "9️⃣ بازگشت   0️⃣ بستن"
        ),
        "mod": (
            "🛡️ مدیریت گروه (مخصوص ادمین‌ها و صاحب ربات)\n\n"
            f"{p}kick [کاربر/ریپلای] | اخراج از گروه\n"
            f"{p}ban [کاربر/ریپلای] [دلیل] | بن دائمی\n"
            f"{p}unban [کاربر/ریپلای] | رفع بن\n"
            f"{p}banned | لیست بن‌شده‌ها\n"
            f"{p}mute [کاربر/ریپلای] [مدت مثل 10m / 1h / 2d] | سکوت\n"
            f"{p}unmute [کاربر/ریپلای] | رفع سکوت\n"
            f"{p}restrict [کاربر/ریپلای] <text,images,...> [مدت] | محدودیت\n"
            f"{p}unrestrict [کاربر/ریپلای] | رفع محدودیت\n"
            f"{p}restricted | لیست محدودشده‌ها\n"
            f"{p}promote / {p}demote [کاربر/ریپلای] | ارتقا / عزل ادمین\n"
            f"{p}title [کاربر/ریپلای] <لقب> | تنظیم لقب\n"
            f"{p}lock / {p}unlock | قفل / باز کردن گروه\n"
            f"{p}pin / {p}unpin / {p}unpinall | پین / آنپین پیام\n"
            f"{p}clear <تعداد> | پاک کردن آخرین پیام‌های گروه (مثلاً {p}clear 50)\n"
            f"{p}purge [کاربر/ریپلای] | پاکسازی پیام‌های عضو\n"
            f"{p}antispam on/off | ضداسپم رگباری (حذف + ۵د سکوت)\n"
            f"{p}antilink on/off | ضدلینک تبلیغاتی (حذف + ۵د سکوت)\n"
            f"{p}welcome on/off | خوش‌آمدگویی خودکار (۳۰ث)\n"
            f"{p}autoreact on/off | ری‌اکشن خودکار ایموجی\n\n"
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
            if popped:
                self._delete_safely(popped.message_id)
            return True

        if choice == "9":
            if state.page != "main":
                self._show_page(room_id, sender_id, "main")
                return True
            return False

        if choice == "1" and state.page == "main":
            self._show_page(room_id, sender_id, "info")
            return True

        if choice == "2" and state.page == "main":
            self._show_page(room_id, sender_id, "games")
            return True

        if choice == "3" and state.page == "main":
            self._show_page(room_id, sender_id, "mod")
            return True

        return False
