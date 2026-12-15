"""Configuration loader and difficulty presets for Vasl All-in-One Bot."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Set

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")


@dataclass(frozen=True)
class ChessLevel:
    code: str
    name_en: str
    name_fa: str
    skill_level: int
    move_time: float
    depth: int | None = None


CHESS_LEVELS: Dict[str, ChessLevel] = {
    "e": ChessLevel(
        code="e",
        name_en="Easy",
        name_fa="آسان (Easy)",
        skill_level=3,
        move_time=0.5,
        depth=6,
    ),
    "m": ChessLevel(
        code="m",
        name_en="Medium",
        name_fa="متوسط (Medium)",
        skill_level=10,
        move_time=1.2,
        depth=12,
    ),
    "h": ChessLevel(
        code="h",
        name_en="Hard",
        name_fa="سخت (Hard)",
        skill_level=16,
        move_time=2.0,
        depth=None,
    ),
    "g": ChessLevel(
        code="g",
        name_en="Grandmaster",
        name_fa="استادبزرگ (Grandmaster)",
        skill_level=20,
        move_time=3.0,
        depth=None,
    ),
}

LEVEL_ALIASES: Dict[str, str] = {
    "e": "e",
    "easy": "e",
    "noob": "e",
    "آسان": "e",
    "اسان": "e",
    "m": "m",
    "med": "m",
    "medium": "m",
    "normal": "m",
    "متوسط": "m",
    "h": "h",
    "hard": "h",
    "pro": "h",
    "سخت": "h",
    "g": "g",
    "gm": "g",
    "grandmaster": "g",
    "max": "g",
    "best": "g",
    "استادبزرگ": "g",
}


def resolve_chess_level(raw: str | None, default_code: str = "m") -> ChessLevel:
    key = (raw or "").strip().lower()
    code = LEVEL_ALIASES.get(key, default_code if default_code in CHESS_LEVELS else "m")
    return CHESS_LEVELS[code]


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on", "y"}


def _env_int(name: str, default: int, minimum: int = 0) -> int:
    try:
        return max(minimum, int(os.getenv(name, str(default)).strip()))
    except (TypeError, ValueError):
        return default


def _env_float(name: str, default: float, minimum: float = 0.0) -> float:
    try:
        return max(minimum, float(os.getenv(name, str(default)).strip()))
    except (TypeError, ValueError):
        return default


def _parse_rooms() -> List[str]:
    raw = os.getenv("VASL_ROOMS", "").strip()
    if not raw or raw.lower() == "auto":
        return []
    return [r.strip() for r in raw.split(",") if r.strip()]


def _parse_csv_set(name: str, default: str = "", *, lowercase: bool = False) -> Set[str]:
    raw = os.getenv(name)
    if raw is None:
        raw = default
    items = set()
    for part in raw.split(","):
        cleaned = part.strip().lstrip("@")
        if cleaned:
            items.add(cleaned.lower() if lowercase else cleaned)
    return items


@dataclass
class BotConfig:
    # Command prefix (default "$")
    prefix: str

    # Bot account credentials (e.g., icleft)
    token: str
    display_name: str
    password: str

    # Owner identity (e.g., iqleft -> ID 9575281)
    owner_ids: Set[str]
    owner_usernames: Set[str]
    bot_admins: Set[str]

    # Rooms & Log Channel
    rooms: List[str]  # Empty => auto-discover all groups & PVs
    log_channel: str
    log_channel_enabled: bool
    log_flush_seconds: float

    # Stockfish Chess Engine (Low-resource shared engine)
    stockfish_path: str
    engine_threads: int
    engine_hash_mb: int
    engine_idle_seconds: float
    engine_low_priority: bool
    gm_move_time: float
    manual_invite_level: str
    max_concurrent_chess: int

    # Behavior & Timers
    poll_seconds: float
    send_gap: float
    invite_timeout_seconds: float
    room_refresh_seconds: float
    menu_ttl_seconds: float
    game_notice_ttl_seconds: float
    max_delete_count: int
    max_clear_count: int
    allow_play_accept: bool
    allow_self_commands: bool
    enable_moderation: bool
    voice_triggers_enabled: bool
    voice_cooldown_seconds: float
    voice_reply_to_sender: bool
    voices_dir: str
    debug_games: bool

    @classmethod
    def load(cls) -> "BotConfig":
        gm_time = _env_float("GM_MOVE_TIME_SECONDS", 3.0, minimum=0.5)
        CHESS_LEVELS["g"] = ChessLevel(
            code="g",
            name_en="Grandmaster",
            name_fa="استادبزرگ (Grandmaster)",
            skill_level=20,
            move_time=gm_time,
            depth=None,
        )

        linux_sf = next(
            (p for p in ("/usr/games/stockfish", "/usr/bin/stockfish") if Path(p).is_file()),
            None,
        )
        default_sf = linux_sf or str(ROOT / "stockfish" / "stockfish.exe")
        sf_env = os.getenv("STOCKFISH_PATH", default_sf).strip()
        sf_path = str((ROOT / sf_env).resolve()) if not Path(sf_env).is_absolute() else sf_env

        prefix = os.getenv("BOT_PREFIX", "$").strip() or "$"

        return cls(
            prefix=prefix,
            token=os.getenv("VASL_TOKEN", "").strip(),
            display_name=os.getenv("VASL_USER", "").strip(),
            password=os.getenv("VASL_PASS", "").strip(),
            owner_ids=_parse_csv_set("OWNER_USER_IDS", default="9575281"),
            owner_usernames=_parse_csv_set("OWNER_USERNAMES", default="iqleft", lowercase=True),
            bot_admins=_parse_csv_set("BOT_ADMINS", default=""),
            rooms=_parse_rooms(),
            log_channel=os.getenv("LOG_CHANNEL", "").strip(),
            log_channel_enabled=_env_bool("LOG_CHANNEL_ENABLED", True),
            log_flush_seconds=_env_float("LOG_FLUSH_SECONDS", 4.0, minimum=2.0),
            stockfish_path=sf_path,
            engine_threads=_env_int("ENGINE_THREADS", 2, minimum=1),
            engine_hash_mb=_env_int("ENGINE_HASH_MB", 128, minimum=16),
            engine_idle_seconds=_env_float("ENGINE_IDLE_SECONDS", 60.0, minimum=10.0),
            engine_low_priority=_env_bool("ENGINE_LOW_PRIORITY", True),
            gm_move_time=gm_time,
            manual_invite_level=os.getenv("MANUAL_INVITE_LEVEL", "g").strip().lower() or "g",
            max_concurrent_chess=_env_int("MAX_CONCURRENT_CHESS_GAMES", 3, minimum=3),
            poll_seconds=_env_float("POLL_SECONDS", 1.2, minimum=0.6),
            send_gap=_env_float("SEND_GAP_SECONDS", 1.5, minimum=0.3),
            invite_timeout_seconds=_env_float("INVITE_TIMEOUT_SECONDS", 210.0, minimum=30.0),
            room_refresh_seconds=_env_float("ROOM_REFRESH_SECONDS", 45.0, minimum=15.0),
            menu_ttl_seconds=_env_float("MENU_TTL_SECONDS", 240.0, minimum=30.0),
            game_notice_ttl_seconds=_env_float("GAME_NOTICE_TTL_SECONDS", 20.0, minimum=0.0),
            max_delete_count=_env_int("MAX_DELETE_COUNT", 50, minimum=1),
            max_clear_count=_env_int("MAX_CLEAR_COUNT", 100, minimum=1),
            allow_play_accept=_env_bool("ALLOW_PLAY_ACCEPT", True),
            allow_self_commands=_env_bool("ALLOW_SELF_COMMANDS", False),
            enable_moderation=_env_bool("ENABLE_MODERATION", True),
            voice_triggers_enabled=_env_bool("VOICE_TRIGGERS_ENABLED", True),
            voice_cooldown_seconds=_env_float("VOICE_COOLDOWN_SECONDS", 10.0, minimum=1.0),
            voice_reply_to_sender=_env_bool("VOICE_REPLY_TO_SENDER", True),
            voices_dir=str((ROOT / (os.getenv("VOICES_DIR", "voices").strip() or "voices")).resolve()),
            debug_games=_env_bool("DEBUG_GAMES", False),
        )
