"""Game manager for Vasl: Shared Low-RAM Stockfish (3+ concurrent) + AI for XO, Connect4, Memory & RPS + $cm."""
from __future__ import annotations

import json
import os
import random
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set

import chess
import chess.engine
from vasl import SessionClient
from vasl.signing import quote_segment
from vasl.utils import data_of

from config import BotConfig, ChessLevel, resolve_chess_level

SUPPORTED_GAMES = ["xo", "rps", "connect4", "memory", "chess"]

NATIVE_GAMES = {
    "chess": "شطرنج ♟️",
    "xo": "دوز ❌⭕",
    "connect4": "چهار در یک ردیف 🔴🟡",
    "memory": "کارت حافظه 🃏",
    "rps": "سنگ کاغذ قیچی ✊✋✌️",
}

ENDED_STATUSES = {
    "finished",
    "completed",
    "ended",
    "cancelled",
    "canceled",
    "declined",
    "rejected",
    "expired",
    "draw",
    "aborted",
    "resigned",
    "timeout",
    "over",
    "checkmate",
    "stalemate",
    "won",
    "lost",
}

PENDING_STATUSES = {
    "",
    "pending",
    "waiting",
    "invited",
    "open",
    "created",
}


@dataclass
class TrackedGame:
    message_id: str
    game_type: str
    room_id: str
    status: str = "waiting"  # "waiting" | "active"
    level_name: str = ""
    opponent_name: str = ""
    opponent_id: str = ""
    moves_played: int = 0
    started_at: float = field(default_factory=time.monotonic)


# ===========================================================================
# Shared, Low-Resource Stockfish Manager (Single Process + Idle Auto-Quit)
# ===========================================================================

class SharedStockfish:
    """Shares ONE low-priority Stockfish process across all concurrent chess games.

    - Keeps RAM constant (~180-230 MB with Hash=128) even with 3+ simultaneous games.
    - Runs at BELOW_NORMAL CPU priority on Windows (nice +5 on Unix) so the PC never lags.
    - Automatically quits Stockfish after `idle_seconds` of inactivity -> 0 MB RAM when idle.
    - Transparently restarts if the engine terminates or crashes.
    """

    def __init__(
        self,
        config: BotConfig,
        logger: Callable[..., None] = print,
    ) -> None:
        self.config = config
        self.log = logger

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._engine: Optional[chess.engine.SimpleEngine] = None
        self._current_skill: Optional[int] = None
        self._busy = False
        self._last_used_at: float = 0.0

        self._reaper = threading.Thread(
            target=self._idle_reaper_loop,
            name="stockfish-idle-reaper",
            daemon=True,
        )
        self._reaper.start()

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._engine is not None

    def _spawn_kwargs(self) -> Dict[str, Any]:
        if not self.config.engine_low_priority:
            return {}
        if sys.platform == "win32":
            flags = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0x00004000)
            flags |= getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
            return {"creationflags": flags}
        if os.name == "posix":
            def _lower_nice() -> None:
                try:
                    os.nice(5)
                except OSError:
                    pass
            return {"preexec_fn": _lower_nice}
        return {}

    def _ensure_engine_locked(self) -> chess.engine.SimpleEngine:
        if self._engine is not None:
            return self._engine

        kwargs = self._spawn_kwargs()
        try:
            engine = chess.engine.SimpleEngine.popen_uci(self.config.stockfish_path, **kwargs)
        except TypeError:
            engine = chess.engine.SimpleEngine.popen_uci(self.config.stockfish_path)

        cfg: Dict[str, Any] = {}
        options = getattr(engine, "options", {}) or {}
        if "Threads" in options:
            cfg["Threads"] = self.config.engine_threads
        if "Hash" in options:
            cfg["Hash"] = self.config.engine_hash_mb
        if cfg:
            engine.configure(cfg)

        self._engine = engine
        self._current_skill = None
        self._last_used_at = time.monotonic()
        prio_tag = "BelowNormal" if self.config.engine_low_priority else "Normal"
        self.log(
            f"[chess] Shared Stockfish started "
            f"(Threads={self.config.engine_threads}, Hash={self.config.engine_hash_mb}MB, Priority={prio_tag})"
        )
        return engine

    def _quit_engine_locked(self, reason: str) -> None:
        eng = self._engine
        self._engine = None
        self._current_skill = None
        if eng is not None:
            try:
                eng.quit()
            except Exception:
                pass
            self.log(f"[chess] Shared Stockfish stopped ({reason}) — RAM freed.")

    def _idle_reaper_loop(self) -> None:
        check_interval = min(10.0, max(2.0, self.config.engine_idle_seconds / 4.0))
        while not self._stop_event.wait(check_interval):
            with self._lock:
                if (
                    self._engine is not None
                    and not self._busy
                    and (time.monotonic() - self._last_used_at) >= self.config.engine_idle_seconds
                ):
                    self._quit_engine_locked(
                        f"idle >= {int(self.config.engine_idle_seconds)}s"
                    )

    def play_move(
        self,
        board: chess.Board,
        level: ChessLevel,
        game_token: object,
    ) -> Optional[chess.Move]:
        """Compute one move on the shared Stockfish instance (serialized safely)."""
        if self._stop_event.is_set():
            return None

        limit = (
            chess.engine.Limit(time=level.move_time, depth=level.depth)
            if level.depth
            else chess.engine.Limit(time=level.move_time)
        )

        with self._lock:
            if self._stop_event.is_set():
                return None
            self._busy = True
            try:
                engine = self._ensure_engine_locked()
                options = getattr(engine, "options", {}) or {}
                if "Skill Level" in options and self._current_skill != level.skill_level:
                    engine.configure({"Skill Level": level.skill_level})
                    self._current_skill = level.skill_level

                try:
                    result = engine.play(board, limit, game=game_token)
                except TypeError:
                    result = engine.play(board, limit)
                self._last_used_at = time.monotonic()
                return result.move
            except Exception:
                # Engine may have crashed/terminated; reset so next call respawns cleanly
                self._quit_engine_locked("error/reset")
                raise
            finally:
                self._busy = False
                self._last_used_at = time.monotonic()

    def shutdown(self) -> None:
        self._stop_event.set()
        with self._lock:
            self._quit_engine_locked("shutdown")


# ===========================================================================
# Payload helpers
# ===========================================================================

def as_dict(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def unwrap_message(payload: Any) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        return {}
    candidates = [payload]
    for key in ("data", "message", "item", "payload"):
        value = payload.get(key)
        if isinstance(value, dict):
            candidates.append(value)
    for item in candidates:
        if item.get("messageType") == "game" or isinstance(item.get("game"), dict):
            return item
    return payload


def extract_message_id(obj: Any) -> str:
    if not isinstance(obj, dict):
        return ""
    for container in (obj, as_dict(obj.get("data")), as_dict(obj.get("message"))):
        for key in ("_id", "id", "messageId"):
            value = container.get(key)
            if value:
                return str(value)
    return ""


def extract_game(response: Any) -> Dict[str, Any]:
    current = response
    for _ in range(5):
        if not isinstance(current, dict):
            return {}
        if isinstance(current.get("game"), dict):
            return current["game"]
        if any(k in current for k in ("status", "turnUserId", "state", "challenger", "gameType")):
            return current
        next_value = current.get("data")
        if not isinstance(next_value, dict):
            break
        current = next_value
    return as_dict(current)


def extract_fen(game: Dict[str, Any]) -> str:
    state = as_dict(game.get("state"))
    for obj in (state, game):
        fen = obj.get("fen")
        if isinstance(fen, str) and fen.strip():
            return fen.strip()
    return ""


def is_game_ended(game: Dict[str, Any]) -> bool:
    status = str(game.get("status", "")).strip().lower()
    if status in ENDED_STATUSES:
        return True
    if status != "active" and status not in PENDING_STATUSES:
        if game.get("winner") or game.get("winnerUserId") or game.get("endedAt") or game.get("result"):
            return True
    if status != "active" and (game.get("endedAt") or game.get("finishedAt")):
        return True
    return False


def _fmt_elapsed(seconds: float) -> str:
    secs = max(0, int(seconds))
    mins, rem = divmod(secs, 60)
    if mins >= 60:
        hrs, mins = divmod(mins, 60)
        return f"{hrs}س {mins}د"
    if mins > 0:
        return f"{mins}د {rem}ث"
    return f"{rem}ث"


def _other_player_info(game: Dict[str, Any], my_id: str) -> tuple[str, str]:
    """Return (opponent_id, opponent_display_name) for the player who is NOT my_id."""
    for role_key in ("opponent", "challenger"):
        p = as_dict(game.get(role_key))
        uid = str(p.get("userId") or p.get("id") or "")
        if uid and uid != my_id:
            name = str(p.get("displayName") or p.get("name") or uid)
            return uid, name
    return "", ""


from game_ai import (
    MemoryTracker,
    RpsAI,
    pick_connect4_col,
    pick_memory_flip,
    pick_rps_choice,
    pick_xo_cell,
)


# ===========================================================================
# GameManager
# ===========================================================================

class GameManager:
    """Manages shared Stockfish chess games (3+ concurrent) and AI play for native Vasl games."""

    def __init__(
        self,
        client: SessionClient,
        my_id: str,
        config: BotConfig,
        send_fn: Callable[..., Any],
        room_name_fn: Optional[Callable[[str], str]] = None,
        on_chess_end_fn: Optional[Callable[[str, str, str, str], None]] = None,
        logger: Callable[..., None] = print,
    ) -> None:
        self.client = client
        self.my_id = my_id
        self.config = config
        self.send_fn = send_fn
        self.room_name_fn = room_name_fn or (lambda rid: rid)
        self.on_chess_end_fn = on_chess_end_fn
        self.log = logger

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._shared_engine = SharedStockfish(config, logger=logger)
        self._watching_chess: Dict[str, ChessLevel] = {}
        self._active_chess: Set[str] = set()
        self._running_other: Set[str] = set()
        self._seen_invites: Set[str] = set()
        self._pending_levels: Dict[str, ChessLevel] = {}
        self._tracked: Dict[str, TrackedGame] = {}

    @property
    def active_chess_count(self) -> int:
        with self._lock:
            return len(self._active_chess)

    def has_stockfish(self) -> bool:
        return Path(self.config.stockfish_path).is_file()

    def shutdown_all(self) -> None:
        self._stop_event.set()
        self._shared_engine.shutdown()

    # -- $cm (Current Matches / Active Games Status) -----------------------

    def format_active_games(self) -> str:
        """Build a clean Persian summary of all active & pending games for $cm."""
        now = time.monotonic()
        with self._lock:
            chess_active_count = len(self._active_chess)
            max_chess = self.config.max_concurrent_chess
            snapshot = [
                TrackedGame(
                    message_id=g.message_id,
                    game_type=g.game_type,
                    room_id=g.room_id,
                    status=g.status,
                    level_name=g.level_name,
                    opponent_name=g.opponent_name,
                    opponent_id=g.opponent_id,
                    moves_played=g.moves_played,
                    started_at=g.started_at,
                )
                for g in self._tracked.values()
            ]

        engine_state = (
            f"🟢 روشن (مشترک | Hash {self.config.engine_hash_mb}MB)"
            if self._shared_engine.is_running
            else "💤 خواب (۰ MB رم — آماده استارت خودکار)"
        )
        active_games = [g for g in snapshot if g.status == "active"]
        waiting_games = [g for g in snapshot if g.status != "active"]

        lines = [
            "🎮 وضعیت بازی‌های فعال ربات",
            f"♟️ ظرفیت شطرنج هم‌زمان: {chess_active_count} / {max_chess}",
            f"⚙️ موتور Stockfish: {engine_state}",
            "",
        ]

        if not active_games and not waiting_games:
            lines.append("😴 در حال حاضر هیچ بازی فعالی در جریان نیست.")
            lines.append(f"برای شروع: {self.config.prefix}p g یا {self.config.prefix}chess")
            return "\n".join(lines)

        if active_games:
            lines.append(f"🟢 در حال بازی ({len(active_games)}):")
            for idx, g in enumerate(active_games, 1):
                label = NATIVE_GAMES.get(g.game_type, g.game_type)
                rname = self.room_name_fn(g.room_id)
                opp = g.opponent_name or g.opponent_id or "حریف"
                lvl = f" | سطح: {g.level_name}" if g.level_name else ""
                elapsed = _fmt_elapsed(now - g.started_at)
                lines.append(
                    f"{idx}. {label} مقابل «{opp}»{lvl}\n"
                    f"   📍 {rname} | 🔁 {g.moves_played} حرکت | ⏱️ {elapsed}"
                )

        if waiting_games:
            if active_games:
                lines.append("")
            lines.append(f"⏳ در انتظار قبول حریف ({len(waiting_games)}):")
            for idx, g in enumerate(waiting_games, 1):
                label = NATIVE_GAMES.get(g.game_type, g.game_type)
                rname = self.room_name_fn(g.room_id)
                lvl = f" | سطح: {g.level_name}" if g.level_name else ""
                elapsed = _fmt_elapsed(now - g.started_at)
                lines.append(f"{idx}. {label}{lvl} — 📍 {rname} (⏱️ {elapsed})")

        return "\n".join(lines)

    def _send_notice(self, room_id: str, text: str, ttl: Optional[float] = None) -> Any:
        effective_ttl = self.config.game_notice_ttl_seconds if ttl is None else ttl
        return self.send_fn(room_id, text, ttl=effective_ttl if effective_ttl > 0 else None)

    def _accept_game_with_supports(self, message_id: str, game_type: str = "") -> Any:
        supports = list(SUPPORTED_GAMES)
        if game_type and game_type not in supports:
            supports.append(game_type)
        path = f"/chat/games/{quote_segment(message_id)}/accept"
        return data_of(
            self.client.transport.post(path, json_body={"supports": supports})
        )

    # -- Public commands ---------------------------------------------------

    def create_chess_invite(self, room_id: str, level_arg: Optional[str] = None) -> None:
        if not self.has_stockfish():
            self._send_notice(
                room_id,
                "❌ فایل موتور Stockfish روی سرور پیدا نشد. لطفاً ابتدا install_stockfish.bat را اجرا کنید.",
            )
            return

        with self._lock:
            if len(self._active_chess) >= self.config.max_concurrent_chess:
                self._send_notice(
                    room_id,
                    f"⏳ ظرفیت بازی‌های شطرنج هم‌زمان پر است ({len(self._active_chess)}/{self.config.max_concurrent_chess}).\n"
                    f"برای دیدن بازی‌های فعال {self.config.prefix}cm را بزنید و پس از پایان یکی از بازی‌ها دوباره امتحان کنید.",
                )
                return

        level = resolve_chess_level(level_arg, default_code="m")
        try:
            resp = self.client.invite_game(room_id, "chess")
        except Exception as exc:
            self.log(f"[chess] invite_game failed in {room_id}: {exc}")
            self._send_notice(room_id, f"❌ ارسال دعوت شطرنج ناموفق بود: {exc}")
            return

        msg_id = extract_message_id(resp)
        self._send_notice(
            room_id,
            f"♟️ دعوت شطرنج ارسال شد!\n"
            f"🤖 حریف شما موتور Stockfish است\n"
            f"⚡ سطح قدرت: {level.name_fa} | زمان فکر: ~{level.move_time:g} ثانیه",
        )

        if msg_id:
            with self._lock:
                self._seen_invites.add(msg_id)
                self._pending_levels[msg_id] = level
            self._start_chess_worker(msg_id, level, room_id)
        else:
            with self._lock:
                self._pending_levels[f"room:{room_id}"] = level

    def create_other_game_invite(self, room_id: str, game_type: str) -> None:
        label = NATIVE_GAMES.get(game_type, game_type)
        try:
            resp = self.client.invite_game(room_id, game_type)
        except Exception as exc:
            self.log(f"[game] invite_game({game_type}) failed in {room_id}: {exc}")
            self._send_notice(room_id, f"❌ ارسال دعوت {label} ناموفق بود: {exc}")
            return

        msg_id = extract_message_id(resp)
        if msg_id:
            with self._lock:
                self._seen_invites.add(msg_id)
            self._start_other_game_worker(msg_id, game_type, room_id)

    def accept_replied_game(
        self,
        room_id: str,
        reply_to: Optional[Dict[str, Any]],
        level_arg: Optional[str] = None,
    ) -> None:
        p = self.config.prefix
        if not self.config.allow_play_accept:
            self._send_notice(room_id, f"⚠️ قابلیت پیوستن با {p}play در تنظیمات ربات غیرفعال است.")
            return

        reply = as_dict(reply_to)
        target_id = extract_message_id(reply)
        if not target_id:
            self._send_notice(room_id, "⚠️ روی پیام بازی‌ای که ساختی ریپلای کن تا ربات بیاد روی اون")
            return

        try:
            raw = self.client.game(target_id)
            game = extract_game(raw)
        except Exception:
            self._send_notice(room_id, "⚠️ پیام ریپلای‌شده یک بازی معتبر نیست. روی پیام دعوت بازی ریپلای کن.")
            return

        game_type = str(game.get("gameType") or "").lower()
        status = str(game.get("status") or "").strip().lower()
        challenger = as_dict(game.get("challenger"))
        opponent = as_dict(game.get("opponent"))
        challenger_id = str(challenger.get("userId") or challenger.get("id") or "")
        opponent_id = str(opponent.get("userId") or opponent.get("id") or "")

        if not game_type:
            self._send_notice(room_id, "⚠️ این پیام یک دعوت بازی معتبر نیست.")
            return
        if is_game_ended(game):
            self._send_notice(room_id, "⚠️ این بازی قبلاً تمام شده است.")
            return

        level = resolve_chess_level(level_arg, default_code="m")
        label = NATIVE_GAMES.get(game_type, game_type)

        if status == "active":
            if self.my_id not in {challenger_id, opponent_id}:
                self._send_notice(room_id, "⚠️ این بازی قبلاً توسط شخص دیگری قبول شده و در حال اجراست.")
                return
            if game_type == "chess":
                if not self.has_stockfish():
                    self._send_notice(room_id, "❌ فایل موتور Stockfish پیدا نشد.")
                    return
                with self._lock:
                    if (
                        len(self._active_chess) >= self.config.max_concurrent_chess
                        and target_id not in self._active_chess
                    ):
                        self._send_notice(
                            room_id,
                            f"⏳ ظرفیت بازی‌های شطرنج پر است ({len(self._active_chess)}/{self.config.max_concurrent_chess}). کمی بعد امتحان کنید.",
                        )
                        return
                    self._seen_invites.add(target_id)
                self._send_notice(
                    room_id,
                    f"♟️ کنترل بازی فعال شطرنج به Stockfish ({level.name_fa}) سپرده شد!",
                )
                self._start_chess_worker(target_id, level, room_id)
            else:
                with self._lock:
                    self._seen_invites.add(target_id)
                self._send_notice(room_id, f"🎮 کنترل بازی فعال {label} به ربات سپرده شد!")
                self._start_other_game_worker(target_id, game_type, room_id)
            return

        if challenger_id == self.my_id:
            if game_type == "chess":
                with self._lock:
                    self._seen_invites.add(target_id)
                self._start_chess_worker(target_id, level, room_id)
                self._send_notice(
                    room_id,
                    "♟️ این دعوت شطرنج را خود ربات ساخته! منتظرم حریف دکمه «قبول» را بزند تا با Stockfish بازی کنم.",
                )
            else:
                self._send_notice(
                    room_id,
                    "⚠️ این دعوت بازی را خود ربات ساخته؛ باید شخص دیگری آن را قبول کند.",
                )
            return

        if game_type == "chess":
            if not self.has_stockfish():
                self._send_notice(room_id, "❌ فایل موتور Stockfish پیدا نشد.")
                return
            with self._lock:
                if (
                    len(self._active_chess) >= self.config.max_concurrent_chess
                    and target_id not in self._active_chess
                ):
                    self._send_notice(
                        room_id,
                        f"⏳ ظرفیت بازی‌های شطرنج پر است ({len(self._active_chess)}/{self.config.max_concurrent_chess}). کمی بعد امتحان کنید.",
                    )
                    return

        try:
            self._accept_game_with_supports(target_id, game_type)
        except Exception as exc:
            self._send_notice(room_id, f"❌ نتوانستم وارد بازی شوم: {exc}")
            return

        with self._lock:
            self._seen_invites.add(target_id)

        if game_type == "chess":
            self._send_notice(
                room_id,
                f"♟️ وارد بازی شدم!\n🤖 حریف شما موتور Stockfish است ({level.name_fa})",
            )
            self._start_chess_worker(target_id, level, room_id)
        else:
            self._send_notice(room_id, f"🎮 وارد بازی {label} شدم! موفق باشی.")
            self._start_other_game_worker(target_id, game_type, room_id)

    # -- Incoming socket game-invite observer ------------------------------

    def inspect_socket_payload(self, payload: Any, *, is_history: bool = False) -> None:
        message = unwrap_message(payload)
        game = as_dict(message.get("game"))
        if not game:
            return
        if str(message.get("messageType", "game")).lower() != "game":
            return

        game_type = str(game.get("gameType", "")).lower()
        room_id = str(message.get("roomId") or message.get("room_id") or "")
        challenger = as_dict(game.get("challenger"))
        opponent = as_dict(game.get("opponent"))
        creator_id = str(challenger.get("userId") or challenger.get("id") or "")
        opponent_id = str(opponent.get("userId") or opponent.get("id") or "")

        status = str(game.get("status", "")).strip().lower()
        if is_game_ended(game):
            return

        if is_history:
            if status != "active" or self.my_id not in {creator_id, opponent_id}:
                return
        else:
            if creator_id != self.my_id:
                return

        message_id = extract_message_id(message)
        if not message_id:
            return

        with self._lock:
            if message_id in self._seen_invites:
                return
            self._seen_invites.add(message_id)
            hint_level = self._pending_levels.pop(message_id, None) or self._pending_levels.pop(
                f"room:{room_id}", None
            )

        if game_type == "chess":
            if not self.has_stockfish():
                self.log("[chess] Own chess invite detected, but Stockfish executable is missing.")
                return
            with self._lock:
                if len(self._active_chess) >= self.config.max_concurrent_chess:
                    self.log(
                        f"[chess] Skipping invite {message_id}: already playing "
                        f"{len(self._active_chess)}/{self.config.max_concurrent_chess} active game(s)."
                    )
                    return
            level = hint_level or resolve_chess_level(self.config.manual_invite_level, default_code="g")
            tag = "Active game resumed" if is_history else "Own invite detected"
            self.log(f"[chess] {tag} in {room_id}: {message_id} (level={level.name_en}, status={status or 'pending'})")
            self._start_chess_worker(message_id, level, room_id)
        elif game_type in {"xo", "connect4", "memory", "rps"}:
            self.log(f"[game] Own {game_type} invite detected in {room_id}: {message_id}")
            self._start_other_game_worker(message_id, game_type, room_id)

    # -- Workers -----------------------------------------------------------

    def _start_chess_worker(self, message_id: str, level: ChessLevel, room_id: str) -> None:
        with self._lock:
            if message_id in self._watching_chess:
                return
            self._watching_chess[message_id] = level
            self._tracked[message_id] = TrackedGame(
                message_id=message_id,
                game_type="chess",
                room_id=room_id,
                status="waiting",
                level_name=level.name_en,
            )

        thread = threading.Thread(
            target=self._play_chess_loop,
            args=(message_id, level, room_id),
            name=f"chess-{message_id[:8]}",
            daemon=True,
        )
        thread.start()

    def _play_chess_loop(self, message_id: str, level: ChessLevel, room_id: str) -> None:
        self.log(
            f"[chess:{message_id[:8]}] Watching invite | level={level.name_en} "
            f"(Skill={level.skill_level}, time={level.move_time:g}s)"
        )
        started_wait = time.monotonic()
        active_claimed = False
        last_sent_fen = ""
        consecutive_errors = 0
        game_token = object()

        try:
            while not self._stop_event.is_set():
                try:
                    raw = self.client.game(message_id)
                    game = extract_game(raw)
                    status = str(game.get("status", "")).strip().lower()
                    opp_id, opp_name = _other_player_info(game, self.my_id)

                    if is_game_ended(game):
                        self.log(f"[chess:{message_id[:8]}] Game ended (status={status}).")
                        if active_claimed and opp_id and self.on_chess_end_fn is not None:
                            winner_id = str(game.get("winnerUserId") or "")
                            is_draw = bool(game.get("draw")) or status == "draw"
                            if is_draw or not winner_id:
                                human_outcome = "d"
                            elif winner_id == opp_id:
                                human_outcome = "w"
                            else:
                                human_outcome = "l"
                            try:
                                self.on_chess_end_fn(opp_id, opp_name, level.code, human_outcome)
                            except Exception:
                                pass
                        return

                    if status != "active" or not opp_id:
                        if not active_claimed and (time.monotonic() - started_wait) > self.config.invite_timeout_seconds:
                            self.log(f"[chess:{message_id[:8]}] Invite timed out with no opponent.")
                            return
                        self._stop_event.wait(self.config.poll_seconds)
                        continue

                    if not active_claimed:
                        with self._lock:
                            if len(self._active_chess) >= self.config.max_concurrent_chess:
                                self._stop_event.wait(max(2.0, self.config.poll_seconds))
                                continue
                            self._active_chess.add(message_id)
                            active_claimed = True
                            tg = self._tracked.get(message_id)
                            if tg is not None:
                                tg.status = "active"
                                tg.opponent_id = opp_id
                                tg.opponent_name = opp_name
                                tg.started_at = time.monotonic()

                        self.log(
                            f"[chess:{message_id[:8]}] Opponent joined ({opp_name}/{opp_id}). "
                            f"Using shared Stockfish ({len(self._active_chess)}/{self.config.max_concurrent_chess})!"
                        )

                    turn_user_id = str(game.get("turnUserId") or "")
                    if turn_user_id != self.my_id:
                        consecutive_errors = 0
                        self._stop_event.wait(self.config.poll_seconds)
                        continue

                    fen = extract_fen(game)
                    if not fen or fen == last_sent_fen:
                        self._stop_event.wait(self.config.poll_seconds)
                        continue

                    board = chess.Board(fen)
                    if not board.is_valid():
                        self.log(f"[chess:{message_id[:8]}] Invalid FEN received.")
                        self._stop_event.wait(self.config.poll_seconds)
                        continue
                    if board.is_game_over(claim_draw=True):
                        self.log(f"[chess:{message_id[:8]}] Board reports game over.")
                        self._stop_event.wait(self.config.poll_seconds)
                        continue

                    # Zero-CPU optimization: if only 1 legal move exists (forced), skip Stockfish!
                    legal_list = list(board.legal_moves)
                    if not legal_list:
                        self._stop_event.wait(self.config.poll_seconds)
                        continue

                    forced = len(legal_list) == 1
                    if forced:
                        move = legal_list[0]
                    else:
                        move = self._shared_engine.play_move(board, level, game_token)
                        if move is None or move not in board.legal_moves:
                            self.log(f"[chess:{message_id[:8]}] Illegal/empty move from engine.")
                            self._stop_event.wait(self.config.poll_seconds)
                            continue

                    move_payload: Dict[str, str] = {
                        "from": chess.square_name(move.from_square),
                        "to": chess.square_name(move.to_square),
                    }
                    if move.promotion:
                        move_payload["promotion"] = chess.piece_symbol(move.promotion)

                    tag = " [forced, 0s]" if forced else ""
                    self.log(
                        f"[chess:{message_id[:8]}] Move: {board.san(move)} "
                        f"({move_payload['from']}->{move_payload['to']}){tag}"
                    )
                    ack = self.client.game_move(message_id, move_payload)
                    if isinstance(ack, dict) and ack.get("ok") is False:
                        self.log(f"[chess:{message_id[:8]}] Move rejected: {ack}")
                        self._stop_event.wait(self.config.poll_seconds)
                    else:
                        last_sent_fen = fen
                        consecutive_errors = 0
                        with self._lock:
                            tg = self._tracked.get(message_id)
                            if tg is not None:
                                tg.moves_played += 1
                        self._stop_event.wait(0.5)
                except Exception as exc:
                    consecutive_errors += 1
                    err_status = getattr(exc, "status", None)
                    self.log(f"[chess:{message_id[:8]}] Error ({consecutive_errors}): {type(exc).__name__}: {exc}")
                    if err_status == 404 or consecutive_errors >= 15:
                        self.log(f"[chess:{message_id[:8]}] Stopping worker after repeated errors.")
                        return
                    self._stop_event.wait(max(2.0, self.config.poll_seconds))
        finally:
            with self._lock:
                self._watching_chess.pop(message_id, None)
                self._active_chess.discard(message_id)
                self._tracked.pop(message_id, None)

    def _start_other_game_worker(self, message_id: str, game_type: str, room_id: str) -> None:
        with self._lock:
            if message_id in self._running_other:
                return
            self._running_other.add(message_id)
            self._tracked[message_id] = TrackedGame(
                message_id=message_id,
                game_type=game_type,
                room_id=room_id,
                status="waiting",
            )

        thread = threading.Thread(
            target=self._play_other_game_loop,
            args=(message_id, game_type, room_id),
            name=f"{game_type}-{message_id[:8]}",
            daemon=True,
        )
        thread.start()

    def _play_other_game_loop(self, message_id: str, game_type: str, room_id: str) -> None:
        self.log(f"[{game_type}:{message_id[:8]}] Worker started in {room_id}.")
        started_wait = time.monotonic()
        active_seen = False
        last_state_sig = ""
        memory_tracker = MemoryTracker() if game_type == "memory" else None
        rps_ai = RpsAI() if game_type == "rps" else None
        permanently_blocked: Set[int] = set()
        turn_blocked: Set[int] = set()
        consecutive_errors = 0
        # Memory needs faster polling during active play to catch opponent's revealed cards
        active_poll = min(0.7, self.config.poll_seconds) if game_type == "memory" else self.config.poll_seconds

        try:
            while not self._stop_event.is_set():
                try:
                    raw = self.client.game(message_id)
                    game = extract_game(raw)
                    status = str(game.get("status", "")).strip().lower()
                    opp_id, opp_name = _other_player_info(game, self.my_id)

                    if is_game_ended(game):
                        self.log(f"[{game_type}:{message_id[:8]}] Ended (status={status}).")
                        return

                    if status != "active" or not opp_id:
                        if not active_seen and (time.monotonic() - started_wait) > self.config.invite_timeout_seconds:
                            self.log(f"[{game_type}:{message_id[:8]}] Invite timed out.")
                            return
                        self._stop_event.wait(self.config.poll_seconds)
                        continue

                    if not active_seen:
                        active_seen = True
                        with self._lock:
                            tg = self._tracked.get(message_id)
                            if tg is not None:
                                tg.status = "active"
                                tg.opponent_id = opp_id
                                tg.opponent_name = opp_name
                                tg.started_at = time.monotonic()
                        self.log(f"[{game_type}:{message_id[:8]}] Opponent joined ({opp_name}/{opp_id}).")

                    state = as_dict(game.get("state"))
                    if self.config.debug_games:
                        self.log(f"[debug:{game_type}] {json.dumps(game, ensure_ascii=False)[:400]}")

                    challenger = as_dict(game.get("challenger"))
                    challenger_id = str(challenger.get("userId") or challenger.get("id") or "")
                    turn_user_id = str(game.get("turnUserId") or "")

                    # ALWAYS observe Memory & RPS state even during opponent's turn!
                    if memory_tracker is not None:
                        memory_tracker.observe(state)
                    if rps_ai is not None:
                        rps_ai.observe(state, self.my_id, challenger_id)

                    if game_type != "rps" and turn_user_id and turn_user_id != self.my_id:
                        turn_blocked.clear()
                        consecutive_errors = 0
                        self._stop_event.wait(active_poll)
                        continue

                    state_sig = json.dumps(
                        {"turn": turn_user_id, "state": state, "round": state.get("round"), "seq": game.get("seq")},
                        sort_keys=True,
                        default=str,
                    )
                    if state_sig == last_state_sig:
                        self._stop_event.wait(active_poll)
                        continue

                    combined_blocked = permanently_blocked | turn_blocked
                    move_payload: Optional[Dict[str, Any]] = None
                    attempted_index: Optional[int] = None

                    if game_type == "xo":
                        cell = pick_xo_cell(state, self.my_id, challenger_id, blocked=combined_blocked)
                        if cell is not None:
                            move_payload = {"cell": cell}
                            attempted_index = cell
                    elif game_type == "connect4":
                        col = pick_connect4_col(state, self.my_id, challenger_id, blocked=combined_blocked)
                        if col is not None:
                            move_payload = {"col": col}
                            attempted_index = col
                    elif game_type == "memory" and memory_tracker is not None:
                        flip = memory_tracker.pick_flip(state, blocked_indices=combined_blocked)
                        if flip is not None:
                            move_payload = {"flip": flip}
                            attempted_index = flip
                    elif game_type == "rps" and rps_ai is not None:
                        choices = as_dict(state.get("choices") or state.get("moves"))
                        my_slot = "a" if self.my_id == challenger_id else "b"
                        already_picked = bool(choices.get(self.my_id) or choices.get(my_slot))
                        if not already_picked:
                            move_payload = {"choice": rps_ai.pick_choice()}

                    if move_payload is None:
                        self._stop_event.wait(active_poll)
                        continue

                    self.log(f"[{game_type}:{message_id[:8]}] Move: {move_payload}")
                    try:
                        ack = self.client.game_move(message_id, move_payload)
                    except Exception as move_exc:
                        msg_text = str(move_exc)
                        err_status = getattr(move_exc, "status", None)
                        if err_status == 400 and attempted_index is not None:
                            if any(w in msg_text for w in ("جفت", "matched", "پر", "full", "اشغال")):
                                permanently_blocked.add(attempted_index)
                                if memory_tracker is not None:
                                    memory_tracker.known_matched.add(attempted_index)
                                self.log(
                                    f"[{game_type}:{message_id[:8]}] Blacklisted index {attempted_index} ({msg_text})"
                                )
                            else:
                                turn_blocked.add(attempted_index)
                                self.log(
                                    f"[{game_type}:{message_id[:8]}] Skipped index {attempted_index} this turn ({msg_text})"
                                )
                            consecutive_errors += 1
                            if consecutive_errors >= 18:
                                self.log(f"[{game_type}:{message_id[:8]}] Too many rejected moves; stopping worker.")
                                return
                            self._stop_event.wait(0.35)
                            continue
                        raise

                    if isinstance(ack, dict) and ack.get("ok") is False:
                        self.log(f"[{game_type}:{message_id[:8]}] Move rejected: {ack}")
                        if attempted_index is not None:
                            turn_blocked.add(attempted_index)
                        self._stop_event.wait(active_poll)
                    else:
                        last_state_sig = state_sig
                        turn_blocked.clear()
                        consecutive_errors = 0
                        # Capture revealed card directly from move ACK if server returns updated game
                        if memory_tracker is not None and isinstance(ack, dict):
                            ack_game = extract_game(ack)
                            if isinstance(ack_game.get("state"), dict):
                                memory_tracker.observe(ack_game["state"])
                        with self._lock:
                            tg = self._tracked.get(message_id)
                            if tg is not None:
                                tg.moves_played += 1
                        self._stop_event.wait(0.55 if game_type == "memory" else 0.7)
                except Exception as exc:
                    consecutive_errors += 1
                    err_status = getattr(exc, "status", None)
                    self.log(f"[{game_type}:{message_id[:8]}] Error ({consecutive_errors}): {type(exc).__name__}: {exc}")
                    if err_status == 404 or consecutive_errors >= 15:
                        self.log(f"[{game_type}:{message_id[:8]}] Stopping worker after repeated errors.")
                        return
                    self._stop_event.wait(max(2.0, self.config.poll_seconds))
        finally:
            with self._lock:
                self._running_other.discard(message_id)
                self._tracked.pop(message_id, None)
                if len(self._seen_invites) > 500:
                    # Keep active & watching IDs, drop old finished IDs to keep RAM flat
                    self._seen_invites = set(self._watching_chess.keys()) | self._active_chess | self._running_other
