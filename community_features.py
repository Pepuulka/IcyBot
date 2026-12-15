"""Lightweight community & automation features for Vasl All-in-One Bot v2.5.

Includes:
- BotDataStore: atomic, tiny JSON persistence (data/bot_data.json)
- QuizManager: fast-answer trivia & riddles ($quiz, $quiztop)
- AutoReactManager: silent emoji reactions via client.react() ($autoreact on/off)
- ChessStatsManager: win/loss/draw tracking vs Stockfish by level ($chessstats / $cs)
- WelcomeManager: auto-welcome new members with 30s auto-delete ($welcome on/off)
- AntiSpamManager: burst flood + promotional link protection with 5m mute ($antispam, $antilink)
"""
from __future__ import annotations

import json
import random
import re
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Deque, Dict, List, Optional, Set, Tuple

from vasl import SessionClient
from vasl.bot import Message
from vasl.utils import normalize_digits

QUIZ_COMMANDS = {"quiz", "کوییز", "مسابقه", "معما"}
QUIZ_TOP_COMMANDS = {"quiztop", "برترین_کوییز", "امتیاز_کوییز"}
CHESS_STATS_COMMANDS = {"chessstats", "cs", "آمار_شطرنج", "آمارشطرنج"}
AUTOREACT_COMMANDS = {"autoreact", "ری‌اکشن", "ریاکشن"}
WELCOME_COMMANDS = {"welcome", "خوشامد", "خوش‌آمد"}
ANTISPAM_COMMANDS = {"antispam", "ضداسپم"}
ANTILINK_COMMANDS = {"antilink", "ضدلینک"}
MUSIC_SUGGEST_COMMANDS = {"suggestme", "suggest", "موزیک", "آهنگ", "پیشنهاد_آهنگ"}
SHAZAM_COMMANDS = {"shazam", "شزم", "تشخیص_آهنگ"}
LYRICS_COMMANDS = {"lyrics", "لیریکس", "متن_آهنگ", "متن"}
REMIND_COMMANDS = {"remind", "reminder", "timer", "یادآور", "تایمر"}
AURA_COMMANDS = {"aura", "vibe", "هاله", "وایب"}
AURA_TOP_COMMANDS = {"auratop", "برترین_هاله"}

_ARABIC_NORM = str.maketrans({
    "ي": "ی",
    "ى": "ی",
    "ك": "ک",
    "ة": "ه",
    "ۀ": "ه",
    "أ": "ا",
    "إ": "ا",
    "ؤ": "و",
    "ئ": "ی",
    "\u200c": " ",
    "\u200f": "",
    "\u200e": "",
    "ـ": "",
})


def _norm(text: str) -> str:
    s = normalize_digits(str(text or "")).translate(_ARABIC_NORM)
    return re.sub(r"\s+", " ", s).strip().lower()


# ===========================================================================
# 1. Lightweight Persistent Store (Atomic JSON, < 50 KB)
# ===========================================================================

class BotDataStore:
    """Thread-safe, low-RAM JSON store for quiz scores, chess stats & room toggles."""

    def __init__(self, path: Path, logger: Callable[..., None] = print) -> None:
        self.path = Path(path)
        self.log = logger
        self._lock = threading.Lock()
        self._data: Dict[str, Any] = {
            "quiz_scores": {},
            "chess_stats": {},
            "room_settings": {},
            "ignored_users": {},
            "aura_stats": {},
            "bot_admins": {},
            "warnings": {},
        }
        self._load()

    def _load(self) -> None:
        if not self.path.is_file():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for k in ("quiz_scores", "chess_stats", "room_settings", "ignored_users", "aura_stats", "bot_admins", "warnings"):
                    if isinstance(raw.get(k), dict):
                        self._data[k] = raw[k]
        except Exception as exc:
            self.log(f"[data] Failed to load {self.path}: {exc}")

    def _save_locked(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".json.tmp")
            tmp.write_text(
                json.dumps(self._data, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            tmp.replace(self.path)
        except Exception as exc:
            self.log(f"[data] Failed to save {self.path}: {exc}")

    def get_room_flag(self, room_id: str, key: str, default: bool = False) -> bool:
        with self._lock:
            rs = self._data["room_settings"].get(room_id)
            if isinstance(rs, dict) and key in rs:
                return bool(rs[key])
            return default

    def set_room_flag(self, room_id: str, key: str, value: bool) -> None:
        with self._lock:
            rs = self._data["room_settings"].setdefault(room_id, {})
            rs[key] = bool(value)
            self._save_locked()

    def add_quiz_points(self, user_id: str, display_name: str, points: int) -> Tuple[int, int]:
        with self._lock:
            entry = self._data["quiz_scores"].setdefault(
                user_id, {"name": display_name or user_id, "points": 0, "wins": 0}
            )
            if display_name:
                entry["name"] = display_name
            entry["points"] = int(entry.get("points", 0)) + points
            entry["wins"] = int(entry.get("wins", 0)) + 1
            total_pts = entry["points"]
            total_wins = entry["wins"]
            self._save_locked()
            return total_pts, total_wins

    def top_quiz_players(self, limit: int = 10) -> List[Dict[str, Any]]:
        with self._lock:
            items = [
                {"user_id": uid, **info}
                for uid, info in self._data["quiz_scores"].items()
                if isinstance(info, dict)
            ]
        items.sort(key=lambda x: (int(x.get("points", 0)), int(x.get("wins", 0))), reverse=True)
        return items[:limit]

    def record_chess_result(
        self, user_id: str, display_name: str, level_code: str, outcome: str
    ) -> None:
        """Record human's result vs Stockfish: outcome in {'w', 'l', 'd'}."""
        if not user_id or outcome not in {"w", "l", "d"}:
            return
        lvl = (level_code or "m").lower()
        if lvl not in {"e", "m", "h", "g"}:
            lvl = "m"
        with self._lock:
            entry = self._data["chess_stats"].setdefault(
                user_id,
                {"name": display_name or user_id, "levels": {}},
            )
            if display_name:
                entry["name"] = display_name
            levels = entry.setdefault("levels", {})
            lvl_rec = levels.setdefault(lvl, {"w": 0, "l": 0, "d": 0})
            lvl_rec[outcome] = int(lvl_rec.get(outcome, 0)) + 1
            self._save_locked()

    def get_chess_stats(self, user_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            entry = self._data["chess_stats"].get(user_id)
            return json.loads(json.dumps(entry)) if isinstance(entry, dict) else None

    def all_chess_stats(self) -> Dict[str, Dict[str, Any]]:
        with self._lock:
            return json.loads(json.dumps(self._data["chess_stats"]))

    def is_user_ignored(self, user_id: str) -> bool:
        if not user_id:
            return False
        with self._lock:
            return str(user_id) in self._data.get("ignored_users", {})

    def ignore_user(self, user_id: str, display_name: str = "") -> bool:
        uid = str(user_id or "").strip()
        if not uid:
            return False
        with self._lock:
            store = self._data.setdefault("ignored_users", {})
            already = uid in store
            store[uid] = {
                "name": display_name or (store.get(uid) or {}).get("name") or uid,
                "at": time.strftime("%Y-%m-%d %H:%M"),
            }
            self._save_locked()
            return not already

    def unignore_user(self, user_id: str) -> Optional[str]:
        uid = str(user_id or "").strip()
        if not uid:
            return None
        with self._lock:
            store = self._data.setdefault("ignored_users", {})
            popped = store.pop(uid, None)
            if popped is not None:
                self._save_locked()
                return str(popped.get("name") or uid) if isinstance(popped, dict) else uid
            return None

    def list_ignored_users(self) -> List[Tuple[str, str]]:
        with self._lock:
            store = self._data.get("ignored_users") or {}
            return [
                (uid, str(info.get("name") or uid) if isinstance(info, dict) else uid)
                for uid, info in store.items()
            ]



    # -- Persistent Bot Admins ($addbotadmin / $delbotadmin / $botadmins) --

    def is_bot_admin(self, user_id: str) -> bool:
        if not user_id:
            return False
        with self._lock:
            return str(user_id) in self._data.get("bot_admins", {})

    def add_bot_admin(self, user_id: str, display_name: str = "", added_by: str = "") -> bool:
        uid = str(user_id or "").strip()
        if not uid:
            return False
        with self._lock:
            store = self._data.setdefault("bot_admins", {})
            already = uid in store
            store[uid] = {
                "name": display_name or (store.get(uid) or {}).get("name") or uid,
                "added_by": added_by,
                "at": time.strftime("%Y-%m-%d %H:%M"),
            }
            self._save_locked()
            return not already

    def remove_bot_admin(self, user_id: str) -> Optional[str]:
        uid = str(user_id or "").strip()
        if not uid:
            return None
        with self._lock:
            store = self._data.setdefault("bot_admins", {})
            popped = store.pop(uid, None)
            if popped is not None:
                self._save_locked()
                return str(popped.get("name") or uid) if isinstance(popped, dict) else uid
            return None

    def list_bot_admins(self) -> List[Tuple[str, str]]:
        with self._lock:
            store = self._data.get("bot_admins") or {}
            return [
                (uid, str(info.get("name") or uid) if isinstance(info, dict) else uid)
                for uid, info in store.items()
            ]

    # -- Per-Room Warning System ($warn / $unwarn / $warns / $clearwarns) --

    def add_warning(self, room_id: str, user_id: str, display_name: str, reason: str = "") -> int:
        with self._lock:
            rooms = self._data.setdefault("warnings", {})
            room_map = rooms.setdefault(str(room_id), {})
            entry = room_map.setdefault(
                str(user_id), {"name": display_name or str(user_id), "items": []}
            )
            if display_name:
                entry["name"] = display_name
            entry["items"].append({
                "reason": reason or "بدون دلیل",
                "at": time.strftime("%m-%d %H:%M"),
            })
            count = len(entry["items"])
            self._save_locked()
            return count

    def remove_warning(self, room_id: str, user_id: str) -> int:
        with self._lock:
            rooms = self._data.setdefault("warnings", {})
            room_map = rooms.get(str(room_id))
            if not isinstance(room_map, dict):
                return 0
            entry = room_map.get(str(user_id))
            if not isinstance(entry, dict) or not entry.get("items"):
                return 0
            entry["items"].pop()
            rem = len(entry["items"])
            if rem == 0:
                room_map.pop(str(user_id), None)
            self._save_locked()
            return rem

    def clear_warnings(self, room_id: str, user_id: str) -> None:
        with self._lock:
            rooms = self._data.get("warnings")
            if isinstance(rooms, dict) and str(room_id) in rooms:
                if str(user_id) in rooms[str(room_id)]:
                    rooms[str(room_id)].pop(str(user_id), None)
                    self._save_locked()

    def get_warnings(self, room_id: str, user_id: str) -> List[Dict[str, str]]:
        with self._lock:
            rooms = self._data.get("warnings") or {}
            entry = (rooms.get(str(room_id)) or {}).get(str(user_id))
            if isinstance(entry, dict) and isinstance(entry.get("items"), list):
                return list(entry["items"])
            return []


# ===========================================================================
# 2. Speed Quiz & Riddles ($quiz, $quiztop)
# ===========================================================================

# Format: (question, options_tuple_or_None_for_riddle, correct_index_1_based_or_0, accepted_answers_tuple, points)
_QUIZ_BANK: Tuple[Tuple[str, Optional[Tuple[str, str, str, str]], int, Tuple[str, ...], int], ...] = (
    # --- Multiple-choice General Knowledge (10 pts) ---
    ("پایتخت کشور استرالیا کدام شهر است؟", ("سیدنی", "ملبورن", "کانبرا", "پرت"), 3, ("کانبرا", "canberra"), 10),
    ("بزرگ‌ترین سیاره منظومه شمسی کدام است؟", ("زحل", "مشتری", "نپتون", "مریخ"), 2, ("مشتری", "jupiter"), 10),
    ("نماد شیمیایی عنصر طلا چیست؟", ("Ag", "Fe", "Au", "Gd"), 3, ("au", "طلا"), 10),
    ("کدام کشور بیشترین تعداد جزیره در جهان را دارد؟", ("اندونزی", "ژاپن", "سوئد", "فیلیپین"), 3, ("سوئد", "سوید", "sweden"), 10),
    ("در بازی شطرنج، کدام مهره می‌تواند از روی مهره‌های دیگر بپرد؟", ("فیل", "رخ", "وزیر", "اسب"), 4, ("اسب", "knight"), 10),
    ("سرعت نور در خلأ حدوداً چقدر است؟", ("۳۰۰ هزار کیلومتر در ثانیه", "۱۵۰ هزار کیلومتر در ثانیه", "۳۰ هزار کیلومتر در ثانیه", "۱ میلیون کیلومتر در ثانیه"), 1, ("300 هزار", "۳۰۰ هزار", "300000"), 10),
    ("نویسنده شاهنامه کیست؟", ("سعدی", "حافظ", "فردوسی", "مولوی"), 3, ("فردوسی",), 10),
    ("کدام قاره بیشترین تعداد کشور را دارد؟", ("آسیا", "اروپا", "آفریقا", "آمریکا"), 3, ("آفریقا", "افریقا"), 10),
    ("واحد اندازه‌گیری مقاومت الکتریکی چیست؟", ("ولت", "آمپر", "وات", "اهم"), 4, ("اهم", "ohm"), 10),
    ("طولانی‌ترین رودخانه جهان کدام است؟", ("آمازون", "نیل", "می‌سی‌سی‌پی", "کارون"), 2, ("نیل", "nile"), 10),
    ("کدام سیاره به «سیاره سرخ» معروف است؟", ("زهره", "مریخ", "عطارد", "اورانوس"), 2, ("مریخ", "mars"), 10),
    ("تعداد خانه‌های صفحه شطرنج چندتاست؟", ("۳۶", "۴۹", "۶۴", "۸۱"), 3, ("64", "۶۴"), 10),
    ("زبان برنامه‌نویسی پایتون توسط چه کسی ساخته شد؟", ("گیدو فان روسوم", "لینوس توروالدز", "جیمز گاسلینگ", "دنیس ریچی"), 1, ("گیدو", "گیدو فان روسوم", "guido"), 10),
    ("بلندترین قله ایران کدام است؟", ("سبلان", "دنا", "دماوند", "علم‌کوه"), 3, ("دماوند",), 10),
    ("کدام ویتامین از نور خورشید در بدن ساخته می‌شود؟", ("ویتامین A", "ویتامین C", "ویتامین D", "ویتامین B12"), 3, ("d", "ویتامین d", "دی"), 10),
    ("سخت‌ترین ماده طبیعی روی زمین چیست؟", ("طلا", "تیتانیوم", "الماس", "کوارتز"), 3, ("الماس", "diamond"), 10),
    ("پایتخت کشور کانادا کدام است؟", ("تورنتو", "ونکوور", "مونترال", "اتاوا"), 4, ("اتاوا", "ottawa"), 10),
    ("کدام حیوان سریع‌ترین پستاندار خشکی است؟", ("شیر", "یوزپلنگ", "آهو", "گرگ"), 2, ("یوزپلنگ", "یوز", "cheetah"), 10),
    ("تعداد استخوان‌های بدن انسان بالغ حدوداً چندتاست؟", ("۱۵۶", "۲۰۶", "۲۵۶", "۳۰۶"), 2, ("206", "۲۰۶"), 10),
    ("کدام اقیانوس بزرگ‌ترین اقیانوس جهان است؟", ("اطلس", "هند", "آرام", "منجمد شمالی"), 3, ("آرام", "ارام", "اقیانوس آرام", "pacific"), 10),
    ("اولین کسی که روی ماه قدم گذاشت چه کسی بود؟", ("یوری گاگارین", "نیل آرمسترانگ", "باز آلدرین", "مایکل کالینز"), 2, ("نیل آرمسترانگ", "آرمسترانگ", "armstrong"), 10),
    ("در موسیقی، چند نت اصلی وجود دارد؟", ("۵", "۶", "۷", "۸"), 3, ("7", "۷", "هفت"), 10),
    ("کدام عنصر بیشترین درصد هوای زمین را تشکیل می‌دهد؟", ("اکسیژن", "کربن دی‌اکسید", "نیتروژن", "هیدروژن"), 3, ("نیتروژن", "ازت", "nitrogen"), 10),
    ("مخترع لامپ رشته‌ای کاربردی چه کسی بود؟", ("نیکولا تسلا", "توماس ادیسون", "گراهام بل", "آلبرت انیشتین"), 2, ("ادیسون", "توماس ادیسون"), 10),
    ("کدام کشور میزبان جام جهانی ۲۰۲۲ بود؟", ("روسیه", "برزیل", "قطر", "فرانسه"), 3, ("قطر", "qatar"), 10),
    ("کوچک‌ترین کشور جهان از نظر مساحت کدام است؟", ("موناکو", "واتیکان", "سن مارینو", "لیختن‌اشتاین"), 2, ("واتیکان", "vatican"), 10),
    ("پایتخت کشور ژاپن چیست؟", ("اوساکا", "کیوتو", "توکیو", "یوکوهاما"), 3, ("توکیو", "tokyo"), 10),
    ("کدام عضو بدن وظیفه پمپاژ خون را دارد؟", ("ریه", "کبد", "قلب", "کلیه"), 3, ("قلب", "heart"), 10),
    ("حاصل ۷ ضربدر ۸ به علاوه ۴ چند می‌شود؟", ("۵۶", "۶۰", "۶۲", "۶۴"), 2, ("60", "۶۰"), 10),
    ("در کامپیوتر، مخفف CPU چیست؟", ("واحد پردازش مرکزی", "حافظه اصلی", "کارت گرافیک", "منبع تغذیه"), 1, ("واحد پردازش مرکزی", "پردازنده"), 10),
    # --- Riddles / معما (15 pts) ---
    ("🧩 معما: آن چیست که هرچه بیشتر از آن برداری، بزرگ‌تر می‌شود؟", None, 0, ("چاله", "گودال", "حفره", "سوراخ"), 15),
    ("🧩 معما: آن چیست که شهر دارد ولی خانه ندارد، کوه دارد ولی درخت ندارد، آب دارد ولی ماهی ندارد؟", None, 0, ("نقشه", "نقشه جغرافیا", "map"), 15),
    ("🧩 معما: آن چیست که مال توست اما دیگران بیشتر از خودت از آن استفاده می‌کنند؟", None, 0, ("اسم", "نام", "اسمم", "نامم"), 15),
    ("🧩 معما: آن چیست که پر از سوراخ است ولی باز هم می‌تواند آب را در خود نگه دارد؟", None, 0, ("اسفنج", "ابر"), 15),
    ("🧩 معما: آن چیست که همیشه می‌آید ولی هیچ‌وقت نمی‌رسد؟", None, 0, ("فردا", "tomorrow"), 15),
    ("🧩 معما: آن چیست که یک چشم دارد اما هیچ‌چیز نمی‌بیند؟", None, 0, ("سوزن",), 15),
    ("🧩 معما: آن چیست که گردن دارد ولی سر ندارد؟", None, 0, ("بطری", "شیشه", "پیراهن", "تیشرت"), 15),
    ("🧩 معما: آن چیست که هرچه بیشتر خشک کند، خودش خیس‌تر می‌شود؟", None, 0, ("حوله", "دستمال"), 15),
    ("🧩 معما: آن چیست که کلید دارد ولی هیچ دری را باز نمی‌کند؟", None, 0, ("کیبورد", "صفحه کلید", "پیانو"), 15),
    ("🧩 معما: آن چیست که هم در شب هست و هم در روز، ولی فقط یک بار در دقیقه و دو بار در لحظه؟", None, 0, ("حرف ه", "ه", "نقطه"), 15),
)


@dataclass
class ActiveQuiz:
    room_id: str
    question: str
    options: Optional[Tuple[str, str, str, str]]
    correct_idx: int
    accepted: Set[str]
    display_answer: str
    points: int
    expires_at: float
    timer: Optional[threading.Timer] = None


class QuizManager:
    """Manages fast-answer trivia & riddles per room with 0 persistent RAM bloat."""

    def __init__(
        self,
        store: BotDataStore,
        send_fn: Callable[..., Any],
        *,
        duration_seconds: float = 40.0,
        prefix: str = "$",
        logger: Callable[..., None] = print,
    ) -> None:
        self.store = store
        self.send_fn = send_fn
        self.duration_seconds = max(15.0, float(duration_seconds))
        self.prefix = prefix
        self.log = logger
        self._lock = threading.Lock()
        self._active: Dict[str, ActiveQuiz] = {}
        self._recent_idx: Deque[int] = deque(maxlen=15)

    def has_active_quiz(self, room_id: str) -> bool:
        with self._lock:
            existing = self._active.get(room_id)
            if existing is None:
                return False
            if time.monotonic() >= existing.expires_at:
                self._active.pop(room_id, None)
                return False
            return True

    def start_quiz(self, room_id: str) -> None:
        with self._lock:
            existing = self._active.get(room_id)
            if existing is not None and time.monotonic() < existing.expires_at:
                already_active = True
            else:
                already_active = False
                if existing is not None and existing.timer is not None:
                    existing.timer.cancel()
                pool = [i for i in range(len(_QUIZ_BANK)) if i not in self._recent_idx]
                pick_i = random.choice(pool or list(range(len(_QUIZ_BANK))))
                self._recent_idx.append(pick_i)
                q_text, options, correct_idx, accepted_raw, pts = _QUIZ_BANK[pick_i]

                accepted = {_norm(a) for a in accepted_raw}
                if options and 1 <= correct_idx <= len(options):
                    display_ans = f"{correct_idx}) {options[correct_idx - 1]}"
                    accepted.add(str(correct_idx))
                    accepted.add(_norm(options[correct_idx - 1]))
                else:
                    display_ans = accepted_raw[0]

                quiz = ActiveQuiz(
                    room_id=room_id,
                    question=q_text,
                    options=options,
                    correct_idx=correct_idx,
                    accepted=accepted,
                    display_answer=display_ans,
                    points=pts,
                    expires_at=time.monotonic() + self.duration_seconds,
                )
                timer = threading.Timer(self.duration_seconds, self._on_timeout, args=(room_id, quiz))
                timer.daemon = True
                quiz.timer = timer
                self._active[room_id] = quiz
                timer.start()

        if already_active:
            self.send_fn(
                room_id,
                "⏳ یک مسابقه در این چت در حال اجراست! اول به سوال فعلی جواب بده.",
                ttl=8.0,
            )
            return

        if options:
            opt_lines = "\n".join(f"{i}️⃣ {opt}" for i, opt in enumerate(options, 1))
            body = (
                f"🧠 مسابقه سرعتی! ({pts} امتیاز | ⏱️ {int(self.duration_seconds)} ثانیه)\n\n"
                f"❓ {q_text}\n\n"
                f"{opt_lines}\n\n"
                "⚡ اولین نفری که شماره گزینه (1 تا 4) یا جواب درست رو بفرسته برنده‌ست!"
            )
        else:
            body = (
                f"🧠 مسابقه معما! ({pts} امتیاز | ⏱️ {int(self.duration_seconds)} ثانیه)\n\n"
                f"{q_text}\n\n"
                "⚡ اولین نفری که جواب درست رو بفرسته برنده‌ست!"
            )
        self.send_fn(room_id, body)

    def _on_timeout(self, room_id: str, quiz: ActiveQuiz) -> None:
        with self._lock:
            if self._active.get(room_id) is not quiz:
                return
            self._active.pop(room_id, None)
        self.send_fn(
            room_id,
            f"⏰ وقت مسابقه تموم شد! کسی جواب درست نداد.\n✅ پاسخ صحیح: {quiz.display_answer}",
            ttl=20.0,
        )

    def check_answer(self, msg: Message) -> bool:
        """Check if an incoming chat message solves the room's active quiz."""
        room_id = msg.room_id
        with self._lock:
            quiz = self._active.get(room_id)
            if quiz is None:
                return False
            if time.monotonic() >= quiz.expires_at:
                self._active.pop(room_id, None)
                return False

            norm_ans = _norm(msg.content)
            if norm_ans not in quiz.accepted:
                return False

            # Winner! Pop immediately so only the FIRST person wins
            self._active.pop(room_id, None)
            if quiz.timer is not None:
                quiz.timer.cancel()

        name = msg.sender_name or msg.sender_id or "کاربر"
        total_pts, total_wins = self.store.add_quiz_points(msg.sender_id, name, quiz.points)
        self.log(f"[quiz] Winner in {room_id}: {name} ({msg.sender_id}) +{quiz.points}pts")
        win_text = (
            f"🏆 آفرین «{name}»! جواب درست بود!\n"
            f"✅ پاسخ: {quiz.display_answer}\n"
            f"⭐ +{quiz.points} امتیاز | مجموع امتیازت: {total_pts} ({total_wins} برد)"
        )
        threading.Thread(
            target=self.send_fn,
            args=(room_id, win_text),
            kwargs={"ttl": 25.0},
            daemon=True,
        ).start()
        return True

    def format_leaderboard(self) -> str:
        top = self.store.top_quiz_players(10)
        if not top:
            return f"🏆 هنوز کسی در مسابقات امتیاز نگرفته!\nبرای شروع بنویس: {self.prefix}quiz"
        medals = ("🥇", "🥈", "🥉")
        lines = [f"🏆 برترین‌های مسابقه سرعتی ({self.prefix}quiz):", ""]
        for idx, entry in enumerate(top, 1):
            badge = medals[idx - 1] if idx <= 3 else f"{idx}."
            lines.append(
                f"{badge} {entry.get('name', '?')} — ⭐ {entry.get('points', 0)} امتیاز ({entry.get('wins', 0)} برد)"
            )
        return "\n".join(lines)


# ===========================================================================
# 3. Auto-React Manager (Silent Emoji Reactions via client.react)
# ===========================================================================

_REACT_RULES: Tuple[Tuple[re.Pattern[str], Tuple[str, ...]], ...] = (
    (re.compile(r"(?:^|\s)(?:عالی|عالیه|دمت\s*گرم|باریکلا|ایول|ماشالله|آفرین|بنازم|عشق|مرسی|ممنون|خفن)(?:\s|$)", re.I), ("❤️", "🔥", "👏")),
    (re.compile(r"(?:هههه+|خ+خ+|😂|🤣|جر\s*خوردم|پکیدم)", re.I), ("😂", "🤣")),
    (re.compile(r"(?:^|\s)(?:icleft|ربات|بات)(?:\s|$)", re.I), ("🤖", "👀", "⚡")),
    (re.compile(r"(?:^|\s)(?:کیش|مات|شطرنج|gg)(?:\s|$)", re.I), ("♟️", "🔥")),
    (re.compile(r"(?:^|\s)(?:سلام|درود)(?:\s|$)", re.I), ("👋", "✨")),
)


class AutoReactManager:
    """Reacts silently with emojis on matching messages without cluttering chat."""

    def __init__(
        self,
        client: SessionClient,
        store: BotDataStore,
        *,
        default_enabled: bool = True,
        cooldown_seconds: float = 12.0,
        logger: Callable[..., None] = print,
    ) -> None:
        self.client = client
        self.store = store
        self.default_enabled = default_enabled
        self.cooldown_seconds = max(3.0, float(cooldown_seconds))
        self.log = logger
        self._lock = threading.Lock()
        self._room_cd: Dict[str, float] = {}

    def is_enabled(self, room_id: str) -> bool:
        return self.store.get_room_flag(room_id, "autoreact", default=self.default_enabled)

    def set_enabled(self, room_id: str, enabled: bool) -> str:
        self.store.set_room_flag(room_id, "autoreact", enabled)
        return (
            "✨ ری‌اکشن خودکار در این چت روشن شد."
            if enabled
            else "🔇 ری‌اکشن خودکار در این چت خاموش شد."
        )

    def maybe_react(self, msg: Message) -> bool:
        if not msg.message_id or not msg.content or not self.is_enabled(msg.room_id):
            return False
        norm = _norm(msg.content)
        if not norm:
            return False

        chosen_emoji: Optional[str] = None
        for pattern, emojis in _REACT_RULES:
            if pattern.search(norm):
                chosen_emoji = random.choice(emojis)
                break
        if not chosen_emoji:
            return False

        now = time.monotonic()
        with self._lock:
            if now - self._room_cd.get(msg.room_id, 0.0) < self.cooldown_seconds:
                return False
            self._room_cd[msg.room_id] = now
            if len(self._room_cd) > 200:
                cutoff = now - 120.0
                self._room_cd = {k: v for k, v in self._room_cd.items() if v >= cutoff}

        threading.Thread(
            target=self._do_react,
            args=(msg.message_id, chosen_emoji),
            daemon=True,
        ).start()
        return True

    def _do_react(self, message_id: str, emoji: str) -> None:
        try:
            self.client.react(message_id, emoji)
        except Exception:
            pass


# ===========================================================================
# 4. Chess Stats Manager ($chessstats / $cs)
# ===========================================================================

_LEVEL_LABELS = {
    "e": "آسان (Easy)",
    "m": "متوسط (Medium)",
    "h": "سخت (Hard)",
    "g": "استادبزرگ (GM)",
}


class ChessStatsManager:
    """Formats individual & group-record Stockfish chess stats."""

    def __init__(self, store: BotDataStore, *, prefix: str = "$") -> None:
        self.store = store
        self.prefix = prefix

    def record(self, user_id: str, display_name: str, level_code: str, outcome: str) -> None:
        self.store.record_chess_result(user_id, display_name, level_code, outcome)

    def format_stats(self, target_id: str, target_name: str) -> str:
        rec = self.store.get_chess_stats(target_id)
        all_stats = self.store.all_chess_stats()

        lines = [f"♟️ آمار شطرنج مقابل Stockfish", ""]
        if not rec or not rec.get("levels"):
            lines.append(f"👤 {target_name}: هنوز بازی تمام‌شده‌ای ثبت نشده.")
        else:
            name = rec.get("name") or target_name
            levels = rec.get("levels") or {}
            tot_w = tot_l = tot_d = 0
            lines.append(f"👤 بازیکن: {name}")
            for code in ("e", "m", "h", "g"):
                st = levels.get(code)
                if not st:
                    continue
                w, l, d = int(st.get("w", 0)), int(st.get("l", 0)), int(st.get("d", 0))
                tot_w += w
                tot_l += l
                tot_d += d
                lines.append(f"  • {_LEVEL_LABELS[code]}: ✅ {w} برد | ❌ {l} باخت | 🤝 {d} مساوی")
            lines.append(f"📊 مجموع: ✅ {tot_w} برد | ❌ {tot_l} باخت | 🤝 {tot_d} مساوی")

        # Find record holder (most wins, weighted by difficulty: g=4, h=3, m=2, e=1)
        weights = {"e": 1, "m": 2, "h": 3, "g": 4}
        best_player = None
        best_score = (-1, -1)
        for uid, info in all_stats.items():
            lvls = info.get("levels") or {}
            wins = sum(int((lvls.get(c) or {}).get("w", 0)) for c in ("e", "m", "h", "g"))
            weighted = sum(int((lvls.get(c) or {}).get("w", 0)) * weights[c] for c in ("e", "m", "h", "g"))
            if wins > 0 and (weighted, wins) > best_score:
                best_score = (weighted, wins)
                best_player = (info.get("name") or uid, wins)

        lines.append("")
        if best_player:
            lines.append(f"👑 رکورددار کل: «{best_player[0]}» با {best_player[1]} برد مقابل Stockfish!")
        else:
            lines.append("👑 هنوز هیچ‌کس نتونسته Stockfish رو شکست بده! شاید تو اولین نفر باشی 😉")

        return "\n".join(lines)


# ===========================================================================
# 5. Auto-Welcome Manager (30s Auto-Delete + Optional Welcome Voice)
# ===========================================================================

_JOIN_TEXT_RE = re.compile(
    r"(?:به\s+گروه\s+پیوست|وارد\s+گروه\s+شد|عضو\s+گروه\s+شد|joined\s+the\s+(?:room|group))",
    re.IGNORECASE,
)


class WelcomeManager:
    """Welcomes new members and auto-deletes the welcome message after 30 seconds."""

    def __init__(
        self,
        client: SessionClient,
        store: BotDataStore,
        send_fn: Callable[..., Any],
        voices_dir: Path,
        *,
        default_enabled: bool = False,
        ttl_seconds: float = 30.0,
        logger: Callable[..., None] = print,
    ) -> None:
        self.client = client
        self.store = store
        self.send_fn = send_fn
        self.voices_dir = Path(voices_dir)
        self.default_enabled = default_enabled
        self.ttl_seconds = ttl_seconds
        self.log = logger
        self._lock = threading.Lock()
        self._recent_welcomes: Dict[Tuple[str, str], float] = {}

    def is_enabled(self, room_id: str) -> bool:
        return self.store.get_room_flag(room_id, "welcome", default=self.default_enabled)

    def set_enabled(self, room_id: str, enabled: bool) -> str:
        self.store.set_room_flag(room_id, "welcome", enabled)
        return (
            "👋 خوش‌آمدگویی خودکار در این گروه روشن شد (پیام‌ها بعد از ۳۰ ثانیه خودکار پاک می‌شوند)."
            if enabled
            else "🔇 خوش‌آمدگویی خودکار در این گروه خاموش شد."
        )

    def welcome_member(self, room_id: str, user_id: str, display_name: str, my_id: str) -> bool:
        if not room_id or not self.is_enabled(room_id):
            return False
        if user_id and user_id == my_id:
            return False

        key = (room_id, user_id or display_name or "new")
        now = time.monotonic()
        with self._lock:
            if now - self._recent_welcomes.get(key, 0.0) < 30.0:
                return False
            self._recent_welcomes[key] = now
            if len(self._recent_welcomes) > 200:
                cutoff = now - 120.0
                self._recent_welcomes = {k: v for k, v in self._recent_welcomes.items() if v >= cutoff}

        who = f"«{display_name}»" if display_name else "دوست عزیز"
        self.send_fn(
            room_id,
            f"👋 خوش اومدی {who}! 🌹\n"
            f"امیدواریم اینجا بهت خوش بگذره ✨",
            ttl=self.ttl_seconds,
        )
        # Optional short welcome voice if user placed voices/welcome.mp3
        welcome_audio = self.voices_dir / "welcome.mp3"
        if welcome_audio.is_file():
            threading.Thread(
                target=self._send_welcome_voice,
                args=(room_id, welcome_audio),
                daemon=True,
            ).start()
        self.log(f"[welcome] Welcomed {display_name or user_id} in {room_id}")
        return True

    def _send_welcome_voice(self, room_id: str, path: Path) -> None:
        try:
            self.client.send_voice(str(path), room_id=room_id)
        except Exception:
            pass

    def inspect_system_message(self, msg: Message, my_id: str) -> bool:
        """Detect Vasl system join messages inside new-message."""
        if not self.is_enabled(msg.room_id):
            return False
        mtype = (msg.message_type or "").lower()
        if mtype in {"system", "join", "member-joined"} or _JOIN_TEXT_RE.search(msg.content or ""):
            if mtype == "text" and not _JOIN_TEXT_RE.search(msg.content or ""):
                return False
            # Avoid triggering on normal users quoting "به گروه پیوست" unless system type
            if mtype == "text" and len(msg.content or "") > 80:
                return False
            return self.welcome_member(msg.room_id, msg.sender_id, msg.sender_name or "", my_id)
        return False


# ===========================================================================
# 6. Anti-Spam & Anti-Link Manager ($antispam on/off, $antilink on/off)
# ===========================================================================

_LINK_RE = re.compile(
    r"(?:https?://|www\.|t\.me/|telegram\.me/|instagram\.com/|wa\.me/|discord\.gg/|vasl\.social/c/|@[a-zA-Z0-9_]{4,})",
    re.IGNORECASE,
)


class AntiSpamManager:
    """Ultra-lightweight burst flood & promotional link guard (auto-delete + 5m mute)."""

    def __init__(
        self,
        client: SessionClient,
        store: BotDataStore,
        send_fn: Callable[..., Any],
        is_exempt_fn: Callable[[Message], bool],
        *,
        burst_limit: int = 5,
        burst_window: float = 5.0,
        mute_duration: str = "5m",
        logger: Callable[..., None] = print,
    ) -> None:
        self.client = client
        self.store = store
        self.send_fn = send_fn
        self.is_exempt_fn = is_exempt_fn
        self.burst_limit = max(3, int(burst_limit))
        self.burst_window = max(2.0, float(burst_window))
        self.mute_duration = mute_duration
        self.log = logger

        self._lock = threading.Lock()
        # (room_id, user_id) -> deque[(timestamp, message_id)]
        self._bursts: Dict[Tuple[str, str], Deque[Tuple[float, str]]] = {}
        self._punished_until: Dict[Tuple[str, str], float] = {}

    def set_antispam(self, room_id: str, enabled: bool) -> str:
        self.store.set_room_flag(room_id, "antispam", enabled)
        return (
            f"🛡️ ضداسپم در این گروه روشن شد ({self.burst_limit} پیام در {int(self.burst_window)} ثانیه ← حذف + سکوت {self.mute_duration})."
            if enabled
            else "🔓 ضداسپم در این گروه خاموش شد."
        )

    def set_antilink(self, room_id: str, enabled: bool) -> str:
        self.store.set_room_flag(room_id, "antilink", enabled)
        return (
            f"🛡️ ضدلینک در این گروه روشن شد (ارسال لینک تبلیغاتی ← حذف + سکوت {self.mute_duration})."
            if enabled
            else "🔓 ضدلینک در این گروه خاموش شد."
        )

    def check_message(self, msg: Message) -> bool:
        """Return True if message violated anti-spam or anti-link and was acted upon."""
        room_id = msg.room_id
        user_id = msg.sender_id
        if not room_id or not user_id:
            return False

        spam_on = self.store.get_room_flag(room_id, "antispam", default=False)
        link_on = self.store.get_room_flag(room_id, "antilink", default=False)
        if not spam_on and not link_on:
            return False

        if self.is_exempt_fn(msg):
            return False

        # 1. Anti-Link check
        if link_on and msg.content and _LINK_RE.search(msg.content):
            threading.Thread(
                target=self._punish,
                args=(room_id, user_id, msg.sender_name or user_id, [msg.message_id] if msg.message_id else [], "ارسال لینک غیرمجاز"),
                daemon=True,
            ).start()
            return True

        # 2. Anti-Spam burst check
        if spam_on:
            now = time.monotonic()
            key = (room_id, user_id)
            trigger_ids: Optional[List[str]] = None
            with self._lock:
                if now < self._punished_until.get(key, 0.0):
                    return False
                dq = self._bursts.setdefault(key, deque(maxlen=self.burst_limit + 2))
                dq.append((now, msg.message_id or ""))
                # Keep only entries within burst_window
                while dq and (now - dq[0][0]) > self.burst_window:
                    dq.popleft()
                if len(dq) >= self.burst_limit:
                    trigger_ids = [mid for _, mid in dq if mid]
                    dq.clear()
                    self._punished_until[key] = now + 30.0
                if len(self._bursts) > 400:
                    self._bursts.clear()

            if trigger_ids is not None:
                threading.Thread(
                    target=self._punish,
                    args=(room_id, user_id, msg.sender_name or user_id, trigger_ids, "اسپم رگباری"),
                    daemon=True,
                ).start()
                return True

        return False

    def _punish(
        self,
        room_id: str,
        user_id: str,
        display_name: str,
        message_ids: List[str],
        reason: str,
    ) -> None:
        # Delete offending messages
        if message_ids:
            try:
                self.client.batch_delete_messages(room_id, message_ids)
            except Exception:
                for mid in message_ids:
                    try:
                        self.client.delete_message(mid)
                    except Exception:
                        pass
        # Mute user for 5m
        muted = False
        try:
            self.client.mute_user(room_id, user_id, duration=self.mute_duration)
            muted = True
        except Exception as exc:
            self.log(f"[antispam] mute_user failed for {user_id} in {room_id}: {exc}")

        self.log(f"[antispam] Punished {display_name} ({user_id}) in {room_id} for {reason} (muted={muted})")
        mute_note = f" و به مدت {self.mute_duration} سکوت شد." if muted else "."
        self.send_fn(
            room_id,
            f"🛡️ کاربر «{display_name}» به دلیل {reason} پیام‌هایش حذف{mute_note}",
            ttl=10.0,
        )


# ===========================================================================
# 7. Music Suggestion ($suggestme [query]) — Powered by Vasl Music (MuTunes)
# ===========================================================================

def _extract_url_from_share(resp: Any) -> Optional[str]:
    """Extract a valid http(s) URL from client.share_link() response."""
    if isinstance(resp, str):
        s = resp.strip()
        return s if s.startswith(("http://", "https://")) else None
    if isinstance(resp, dict):
        for container in (resp, resp.get("data") if isinstance(resp.get("data"), dict) else {}):
            for key in ("shareUrl", "share_url", "url", "link", "shortUrl", "short_url"):
                val = container.get(key)
                if isinstance(val, str) and val.strip().startswith(("http://", "https://")):
                    return val.strip()
    return None


class MusicSuggestManager:
    """Picks a random song from Vasl's built-in music catalog (MuTunes / Music Store)."""

    CACHE_TTL = 300.0  # 5-minute lightweight cache (~60 songs max)

    def __init__(
        self,
        client: SessionClient,
        *,
        prefix: str = "$",
        logger: Callable[..., None] = print,
    ) -> None:
        self.client = client
        self.prefix = prefix
        self.log = logger
        self._lock = threading.Lock()
        self._cache: List[Dict[str, Any]] = []
        self._cache_at: float = 0.0
        self._recent_ids: Deque[str] = deque(maxlen=15)

    @staticmethod
    def _extract_songs(raw: Any) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        if isinstance(raw, list):
            for item in raw:
                if isinstance(item, dict):
                    out.append(item)
            return out
        if isinstance(raw, dict):
            for key in ("songs", "tracks", "items", "results", "data"):
                val = raw.get(key)
                if isinstance(val, list):
                    for item in val:
                        if isinstance(item, dict):
                            out.append(item)
                elif isinstance(val, dict):
                    out.extend(MusicSuggestManager._extract_songs(val))
            for key in ("shelves", "charts", "mixes", "sections"):
                val = raw.get(key)
                if isinstance(val, list):
                    for shelf in val:
                        if isinstance(shelf, dict):
                            out.extend(MusicSuggestManager._extract_songs(shelf))
        return out

    def _fetch_pool(self) -> List[Dict[str, Any]]:
        now = time.monotonic()
        with self._lock:
            if self._cache and (now - self._cache_at) < self.CACHE_TTL:
                return list(self._cache)

        songs: List[Dict[str, Any]] = []
        try:
            page = random.randint(1, 4)
            res = self.client.music_search("", sort_by="popular", page=page, limit=20)
            songs.extend(self._extract_songs(res))
        except Exception as exc:
            self.log(f"[music] music_search failed: {exc}")

        if len(songs) < 10:
            try:
                charts = self.client.music_charts(period="week")
                songs.extend(self._extract_songs(charts))
            except Exception:
                pass

        if len(songs) < 5:
            try:
                disc = self.client.music_discover()
                songs.extend(self._extract_songs(disc))
            except Exception:
                pass

        unique: Dict[str, Dict[str, Any]] = {}
        for s in songs:
            sid = str(s.get("_id") or s.get("id") or s.get("fileId") or s.get("name") or "")
            if sid and sid not in unique:
                unique[sid] = s
        deduped = list(unique.values())[:60]

        if deduped:
            with self._lock:
                self._cache = deduped
                self._cache_at = now
        return deduped

    def _resolve_song_link(self, song: Dict[str, Any], song_id: str) -> Optional[str]:
        """Get a real, working Vasl share link or direct playable audio URL."""
        # 1. Official Vasl share link (/files/:id/share-link)
        if song_id:
            try:
                resp = self.client.share_link(song_id)
                url = _extract_url_from_share(resp)
                if url:
                    return url
            except Exception:
                pass

        # 2. Fallback: direct playable CDN/API audio link from vasl-lib
        try:
            play_url = self.client.playable_url(song)
            if isinstance(play_url, str) and play_url.startswith(("http://", "https://")):
                return play_url
        except Exception:
            pass

        return None

    def suggest(self, query: str = "") -> str:
        q = (query or "").strip()
        songs: List[Dict[str, Any]] = []
        if q:
            try:
                res = self.client.music_search(q, sort_by="relevance", page=1, limit=15)
                songs = self._extract_songs(res)
            except Exception as exc:
                self.log(f"[music] search({q!r}) failed: {exc}")
        else:
            songs = self._fetch_pool()

        if not songs:
            if q:
                return f"🎵 آهنگی برای «{q}» در موزیک وصل پیدا نشد. بدون کلمه بزن: {self.prefix}suggestme"
            return "❌ فعلاً نتوانستم آهنگی از موزیک وصل دریافت کنم. کمی بعد دوباره امتحان کن."

        with self._lock:
            fresh = [
                s for s in songs
                if str(s.get("_id") or s.get("id") or s.get("fileId") or s.get("name") or "") not in self._recent_ids
            ]
            pick = random.choice(fresh or songs)
            song_id = str(pick.get("_id") or pick.get("id") or pick.get("fileId") or "").strip()
            pick_key = song_id or str(pick.get("name") or "")
            if pick_key:
                self._recent_ids.append(pick_key)

        meta = pick.get("audioMetadata") if isinstance(pick.get("audioMetadata"), dict) else {}
        raw_title = str(meta.get("title") or pick.get("title") or pick.get("name") or "آهنگ بدون نام").strip()
        artist = str(meta.get("artist") or pick.get("artist") or "").strip()
        album = str(meta.get("album") or pick.get("album") or "").strip()
        genre = str(meta.get("genre") or pick.get("genre") or "").strip()

        # If artist is missing/unknown and title is "Artist - Track", split cleanly!
        title = raw_title
        if (not artist or artist.lower() in {"unknown", "نامشخص", "none"}) and " - " in raw_title:
            parts = raw_title.split(" - ", 1)
            if parts[0].strip() and parts[1].strip():
                artist = parts[0].strip()
                title = parts[1].strip()

        lines = ["🎵 پیشنهاد موزیک برای تو:", ""]
        lines.append(f"🎧 آهنگ: {title}")
        if artist and artist.lower() not in {"unknown", "نامشخص", "none"}:
            lines.append(f"🎤 خواننده: {artist}")
        # Omit redundant album when it's identical to the title
        if album and album.lower() not in {title.lower(), raw_title.lower(), "unknown", "نامشخص"}:
            lines.append(f"💿 آلبوم: {album}")
        if genre and genre.lower() not in {"unknown", "نامشخص"}:
            lines.append(f"🏷️ سبک: {genre}")

        link = self._resolve_song_link(pick, song_id)
        if link:
            lines.append(f"🔗 لینک پخش/اشتراک: {link}")

        return "\n".join(lines)


# ===========================================================================
# 8. Daily Aura & Vibe ($aura, $auratop) — Zero-CPU Teenager Favorite
# ===========================================================================

_AURA_GOOD_VIBES = (
    "🔥 امروز وایبت فضاییه؛ هر کاری کنی می‌گیره!",
    "⚡ انرژی خفن و کاریزمای خالص — بقیه حسودیشون میشه!",
    "👑 هاله پادشاهی فعاله؛ امروز روز توئه!",
    "✨ ستاره‌ها پشت سرتن؛ یه اتفاق خوب تو راهه!",
    "😎 خیلی کول و ریلکس — همه جذب وایبت میشن!",
    "🍀 شانس امروز ۱۰۰٪ باهاته؛ ریسک کنی می‌بری!",
)
_AURA_MID_VIBES = (
    "🙂 وایب متعادل و آروم — بدون حاشیه و استرس.",
    "☕ یه روز عادی با یه چای داغ و موزیک خوب.",
    "🌤️ نیمه‌ابری ولی رو به آفتاب؛ عصرش بهتر میشه.",
    "🎧 مودِ هندزفری تو گوش و بی‌خیال دنیا.",
)
_AURA_BAD_VIBES = (
    "💀 هاله‌ت امروز یکم ریخته؛ سوتی ندی صلوات!",
    "🌧️ امروز خیلی جدی نگیر، فقط زنده بمون تا فردا 😂",
    "🪫 باتری اجتماعیت زیر ۱۰ درصده؛ برو استراحت کن!",
    "🫠 امروز ممکنه یه حرکت کرینج بزنی، حواست باشه 👀",
)


class AuraManager:
    """Daily Aura check (once per calendar day per user) + leaderboard."""

    def __init__(self, store: BotDataStore, *, prefix: str = "$") -> None:
        self.store = store
        self.prefix = prefix

    def check_aura(self, user_id: str, display_name: str) -> str:
        today = time.strftime("%Y-%m-%d")
        name = display_name or user_id or "کاربر"
        with self.store._lock:
            table = self.store._data.setdefault("aura_stats", {})
            rec = table.setdefault(user_id, {"name": name, "total": 0, "last_day": "", "last_delta": 0, "last_vibe": ""})
            rec["name"] = name

            if rec.get("last_day") == today:
                delta = int(rec.get("last_delta", 0))
                total = int(rec.get("total", 0))
                vibe = str(rec.get("last_vibe") or "")
                sign = "+" if delta >= 0 else ""
                return (
                    f"✨ هاله امروز «{name}» (قبلاً چک کردی!)\n\n"
                    f"⚡ تغییر امروز: {sign}{delta} Aura\n"
                    f"🏆 مجموع هاله: {total} Aura\n"
                    f"🎭 وایب امروز: {vibe}"
                )

            # Weighted roll: slightly favors positive aura for fun
            delta = random.choices(
                [
                    random.randint(-300, -50),
                    random.randint(-49, 100),
                    random.randint(101, 350),
                    random.randint(351, 650),
                ],
                weights=(22, 28, 32, 18),
                k=1,
            )[0]
            if delta >= 250:
                vibe = random.choice(_AURA_GOOD_VIBES)
            elif delta >= 0:
                vibe = random.choice(_AURA_MID_VIBES)
            else:
                vibe = random.choice(_AURA_BAD_VIBES)

            rec["total"] = int(rec.get("total", 0)) + delta
            rec["last_day"] = today
            rec["last_delta"] = delta
            rec["last_vibe"] = vibe
            total = rec["total"]
            self.store._save_locked()

        sign = "+" if delta >= 0 else ""
        return (
            f"✨ گزارش هاله امروز «{name}»\n\n"
            f"⚡ امتیاز امروز: {sign}{delta} Aura\n"
            f"🏆 مجموع هاله: {total} Aura\n"
            f"🎭 وایب امروز: {vibe}"
        )

    def format_leaderboard(self) -> str:
        with self.store._lock:
            table = self.store._data.get("aura_stats") or {}
            items = [
                (str(info.get("name") or uid), int(info.get("total", 0)))
                for uid, info in table.items()
                if isinstance(info, dict)
            ]
        if not items:
            return f"✨ هنوز کسی هاله‌ش رو چک نکرده! بزن: {self.prefix}aura"
        items.sort(key=lambda x: x[1], reverse=True)
        medals = ("🥇", "🥈", "🥉")
        lines = [f"✨ برترین هاله‌های گروه ({self.prefix}aura):", ""]
        for idx, (name, total) in enumerate(items[:10], 1):
            badge = medals[idx - 1] if idx <= 3 else f"{idx}."
            lines.append(f"{badge} {name} — ⚡ {total} Aura")
        return "\n".join(lines)


# ===========================================================================
# 9. Lightweight Reminder & Timer ($remind 10m <text>)
# ===========================================================================

_REMIND_UNIT_SEC = {
    "s": 1, "sec": 1, "ث": 1, "ثانیه": 1,
    "m": 60, "min": 60, "د": 60, "دقیقه": 60,
    "h": 3600, "hr": 3600, "س": 3600, "ساعت": 3600,
    "d": 86400, "روز": 86400,
}
_REMIND_TOKEN_RE = re.compile(r"(\d+)\s*(sec|min|hr|s|m|h|d|ثانیه|دقیقه|ساعت|روز|ث|د|س)", re.IGNORECASE)


def parse_reminder_duration(raw: str) -> Optional[int]:
    """Parse durations like '30s', '10m', '1h30m', '2h' into seconds."""
    text = normalize_digits(str(raw or "").strip())
    if not text:
        return None
    matches = _REMIND_TOKEN_RE.findall(text)
    if not matches:
        if text.isdigit():
            return int(text) * 60  # bare number defaults to minutes
        return None
    total = 0
    for num_str, unit in matches:
        total += int(num_str) * _REMIND_UNIT_SEC.get(unit.lower(), 60)
    return total if total > 0 else None


class ReminderManager:
    """Schedules lightweight in-memory timers (< 100 KB RAM, capped at 100 active)."""

    MAX_ACTIVE = 100
    MAX_PER_USER = 5
    MAX_SECONDS = 86400 * 3  # 3 days max

    def __init__(
        self,
        send_fn: Callable[..., Any],
        *,
        prefix: str = "$",
        logger: Callable[..., None] = print,
    ) -> None:
        self.send_fn = send_fn
        self.prefix = prefix
        self.log = logger
        self._lock = threading.Lock()
        self._active_timers: Set[threading.Timer] = set()
        self._user_counts: Dict[str, int] = {}

    def schedule(self, msg: Message, args: List[str]) -> str:
        p = self.prefix
        if len(args) < 1:
            return f"⏰ مثال استفاده:\n{p}remind 10m آب بخور\n{p}remind 1h30m جلسه شروع شد"

        secs = parse_reminder_duration(args[0])
        if secs is None:
            return f"⚠️ زمان معتبر نیست! مثال: `30s`، `10m`، `1h`، `1h30m`\n{p}remind 10m چک کردن کارها"
        if secs < 5:
            return "⚠️ حداقل زمان یادآور ۵ ثانیه است."
        if secs > self.MAX_SECONDS:
            return "⚠️ حداکثر زمان یادآور ۳ روز (72h) است."

        note = " ".join(args[1:]).strip() or "زمانت تموم شد!"
        if len(note) > 200:
            note = note[:197] + "..."

        uid = msg.sender_id or "user"
        uname = msg.sender_name or uid
        room_id = msg.room_id

        with self._lock:
            if len(self._active_timers) >= self.MAX_ACTIVE:
                return "⏳ تعداد یادآورهای فعال ربات به سقف رسیده؛ کمی بعد امتحان کن."
            if self._user_counts.get(uid, 0) >= self.MAX_PER_USER:
                return f"⚠️ حداکثر {self.MAX_PER_USER} یادآور هم‌زمان برای هر نفر مجاز است."

            holder: List[Optional[threading.Timer]] = [None]

            def _fire() -> None:
                with self._lock:
                    if holder[0] is not None:
                        self._active_timers.discard(holder[0])
                    cur = self._user_counts.get(uid, 1) - 1
                    if cur <= 0:
                        self._user_counts.pop(uid, None)
                    else:
                        self._user_counts[uid] = cur
                self.send_fn(room_id, f"⏰ یادآور برای «{uname}»:\n📌 {note}")

            t = threading.Timer(float(secs), _fire)
            t.daemon = True
            holder[0] = t
            self._active_timers.add(t)
            self._user_counts[uid] = self._user_counts.get(uid, 0) + 1
            t.start()

        self.log(f"[remind] Scheduled {secs}s reminder for {uname} in {room_id}")
        return f"⏰ یادآور تنظیم شد! ({args[0]})\n📌 {note}"

    def shutdown(self) -> None:
        with self._lock:
            for t in list(self._active_timers):
                t.cancel()
            self._active_timers.clear()
            self._user_counts.clear()


# ===========================================================================
# 10. Built-in Vasl Shazam ($shazam) & Lyrics ($lyrics <song>)
# ===========================================================================

class ShazamLyricsManager:
    """Server-side song detection ($shazam) and lyrics lookup ($lyrics) via vasl-lib."""

    MAX_AUDIO_BYTES = 3 * 1024 * 1024  # 3 MB cap to protect RAM & bandwidth

    def __init__(
        self,
        client: SessionClient,
        *,
        prefix: str = "$",
        logger: Callable[..., None] = print,
    ) -> None:
        self.client = client
        self.prefix = prefix
        self.log = logger

    def fetch_lyrics(self, query: str) -> str:
        q = (query or "").strip()
        if not q:
            return f"🎵 اسم آهنگ رو جلوی دستور بنویس! مثال:\n{self.prefix}lyrics شادمهر"

        try:
            songs = self.client.music_search(q, sort_by="relevance", page=1, limit=5)
        except Exception as exc:
            return f"❌ جستجوی آهنگ ناموفق بود: {exc}"

        if not songs:
            return f"🎵 آهنگی برای «{q}» پیدا نشد."

        for song in songs[:3]:
            if not isinstance(song, dict):
                continue
            sid = str(song.get("_id") or song.get("id") or song.get("fileId") or "").strip()
            if not sid:
                continue
            meta = song.get("audioMetadata") if isinstance(song.get("audioMetadata"), dict) else {}
            title = str(meta.get("title") or song.get("title") or song.get("name") or q).strip()
            artist = str(meta.get("artist") or song.get("artist") or "").strip()
            try:
                res = self.client.music_lyrics(sid)
            except Exception:
                continue

            lyrics_text = ""
            if isinstance(res, str):
                lyrics_text = res.strip()
            elif isinstance(res, dict):
                for key in ("lyrics", "text", "plainLyrics", "syncedLyrics"):
                    val = res.get(key)
                    if isinstance(val, str) and val.strip():
                        lyrics_text = val.strip()
                        break
            if lyrics_text:
                if len(lyrics_text) > 2600:
                    lyrics_text = lyrics_text[:2590] + "\n…"
                header = f"📜 متن آهنگ «{title}»" + (f" — {artist}" if artist else "")
                return f"{header}\n\n{lyrics_text}"

        return f"📜 متأسفانه متن آهنگی برای «{q}» در آرشیو وصل ثبت نشده."

    def detect_song_from_reply(self, msg: Message) -> str:
        reply = msg.reply_to if isinstance(msg.reply_to, dict) else None
        if not reply:
            return f"🎧 برای تشخیص آهنگ، روی یک ویس یا فایل صوتی کوتاه ریپلای کن و بزن:\n{self.prefix}shazam"

        # Extract audio URL from reply payload (or fallback to room history)
        file_obj = None
        raw_url = ""
        for key in ("file", "audio", "voice", "media"):
            val = reply.get(key)
            if isinstance(val, dict):
                file_obj = val
                break
        if not file_obj:
            for key in ("voiceUrl", "audioUrl", "fileUrl", "url", "filename"):
                val = reply.get(key)
                if isinstance(val, str) and val.strip():
                    raw_url = val.strip()
                    break
        if not file_obj and not raw_url:
            target_mid = str(reply.get("_id") or reply.get("id") or reply.get("messageId") or "")
            if target_mid:
                try:
                    for item in self.client.room_messages(msg.room_id, limit=30):
                        if isinstance(item, dict) and str(item.get("_id") or item.get("id") or "") == target_mid:
                            if isinstance(item.get("file"), dict):
                                file_obj = item["file"]
                            break
                except Exception:
                    pass

        url = self.client.playable_url(file_obj) if file_obj else (self.client.resolve_file_url(raw_url) if raw_url else None)
        if not url:
            return "❌ در پیام ریپلای‌شده فایل صوتی/ویس پیدا نشد."

        try:
            blob = self.client.download(url)
        except Exception as exc:
            return f"❌ دانلود فایل صوتی ناموفق بود: {exc}"

        if not isinstance(blob, (bytes, bytearray)) or len(blob) < 512:
            return "❌ فایل صوتی معتبر نیست."
        if len(blob) > self.MAX_AUDIO_BYTES:
            return "⚠️ حجم این فایل بیش از ۳ مگابایت است! لطفاً روی یک ویس کوتاه‌تر ریپلای کن."

        try:
            job = self.client.song_detect(bytes(blob), filename="clip.wav")
        except Exception as exc:
            return f"❌ خطا در ارسال به سرویس تشخیص آهنگ وصل: {exc}"

        # Parse immediate result or poll job_id up to ~15s
        result = job if isinstance(job, dict) else {}
        job_id = str(result.get("jobId") or result.get("id") or result.get("_id") or "").strip()
        if job_id and not (result.get("title") or result.get("song") or result.get("track") or result.get("result")):
            for _ in range(10):
                time.sleep(1.5)
                try:
                    st = self.client.song_detect_status(job_id)
                except Exception:
                    break
                if isinstance(st, dict):
                    result = st
                    status_str = str(st.get("status") or "").lower()
                    if status_str in {"done", "completed", "finished", "found", "matched", "failed", "not_found", "error"}:
                        break
                    if st.get("title") or st.get("song") or st.get("track") or st.get("result"):
                        break

        track = result.get("song") or result.get("track") or result.get("result") or result
        if isinstance(track, dict):
            meta = track.get("audioMetadata") if isinstance(track.get("audioMetadata"), dict) else {}
            title = str(meta.get("title") or track.get("title") or track.get("name") or "").strip()
            artist = str(meta.get("artist") or track.get("artist") or track.get("subtitle") or "").strip()
            if title:
                out = f"🎧 آهنگ تشخیص داده شد!\n\n🎵 نام آهنگ: {title}"
                if artist:
                    out += f"\n🎤 خواننده: {artist}"
                return out

        return "😔 متأسفانه این آهنگ شناسایی نشد. مطمئن شو صدای آهنگ واضح و بدون نویز باشه."
