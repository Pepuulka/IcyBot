"""Vasl All-in-One Bot: "$" Prefix + $cm + 3+ Chess Games + Moderation + Log Channel + $KILL."""
from __future__ import annotations

import os
import re
import sys
import threading
import time
import traceback
from collections import deque
from typing import Any, Deque, Dict, List, Optional, Set, Tuple

from vasl import AuthenticationError, Realtime, SessionClient, VaslError
from vasl.bot import Message, VaslBot
from vasl.utils import enable_utf8_console, normalize_digits

from config import BotConfig
from fal_image import render_fal_png
from fun_commands import (
    CHOOSE_COMMANDS,
    COMPLIMENT_COMMANDS,
    DARE_COMMANDS,
    FAL_COMMANDS,
    JOKE_COMMANDS,
    QUOTE_COMMANDS,
    RATE_COMMANDS,
    ROAST_COMMANDS,
    SHIP_COMMANDS,
    TRUTH_COMMANDS,
    WYR_COMMANDS,
    cmd_8ball,
    cmd_calc,
    cmd_choose,
    cmd_compliment,
    cmd_dare,
    cmd_dice,
    cmd_flip,
    cmd_joke,
    cmd_quote,
    cmd_rate,
    cmd_roast,
    cmd_ship,
    cmd_truth,
    cmd_wyr,
    format_fal_text,
    pick_fal_fortune,
)
from offline_ai import AI_COMMANDS, CALC_COMMANDS, OFFLINE_AI
from game_manager import GameManager
from info_commands import InfoCommands, _user_id
from log_channel import ChannelLogger
from menu_handler import MenuManager
from pathlib import Path
from mod_commands import MOD_COMMAND_NAMES, ModerationCommands
from community_features import (
    ANTILINK_COMMANDS,
    ANTISPAM_COMMANDS,
    AUTOREACT_COMMANDS,
    CHESS_STATS_COMMANDS,
    QUIZ_COMMANDS,
    QUIZ_TOP_COMMANDS,
    MUSIC_SUGGEST_COMMANDS,
    AURA_COMMANDS,
    AURA_TOP_COMMANDS,
    LYRICS_COMMANDS,
    REMIND_COMMANDS,
    SHAZAM_COMMANDS,
    WELCOME_COMMANDS,
    AntiSpamManager,
    AuraManager,
    AutoReactManager,
    BotDataStore,
    ChessStatsManager,
    MusicSuggestManager,
    QuizManager,
    ReminderManager,
    ShazamLyricsManager,
    WelcomeManager,
)
from voice_triggers import (
    ADD_VOICE_COMMANDS,
    DEL_VOICE_COMMANDS,
    SFX_COMMANDS,
    VOICE_LIST_COMMANDS,
    VOICE_TOGGLE_COMMANDS,
    VoiceTriggerManager,
)

DELETE_COMMANDS = {"delete", "del", "حذف", "پاک"}
KILL_COMMANDS = {"kill"}
CM_COMMANDS = {"cm", "games", "active", "بازیها", "بازی‌ها"}
IGNORE_COMMANDS = {"ignore", "blockbot", "بلاک", "محروم"}
UNIGNORE_COMMANDS = {"unignore", "unblockbot", "انبلاک", "رفع_بلاک", "رفع_محرومیت"}
IGNORED_LIST_COMMANDS = {"ignored", "blocklist", "بلاکها", "بلاک‌ها", "محرومها"}
ADD_BOTADMIN_COMMANDS = {"addbotadmin", "botadmin", "افزودن_ادمین_ربات", "ادمین_ربات"}
DEL_BOTADMIN_COMMANDS = {"delbotadmin", "rembotadmin", "حذف_ادمین_ربات"}
LIST_BOTADMINS_COMMANDS = {"botadmins", "ادمینهای_ربات", "ادمین‌های_ربات"}
WARN_COMMANDS = {"warn", "اخطار"}
UNWARN_COMMANDS = {"unwarn", "حذف_اخطار"}
WARNS_COMMANDS = {"warns", "اخطارها"}
CLEAR_WARNS_COMMANDS = {"clearwarns", "پاک_اخطار"}


class VaslAllInOneBot:
    def __init__(self, config: BotConfig) -> None:
        self.config = config
        self.prefix: str = config.prefix
        self.client = SessionClient(token=config.token or None)
        self.my_id: str = ""
        self.my_name: str = ""
        self.owner_ids: Set[str] = set(config.owner_ids)
        self.owner_usernames: Set[str] = set(config.owner_usernames)

        self.rt: Optional[Realtime] = None
        self.channel_logger: Optional[ChannelLogger] = None
        self.info: Optional[InfoCommands] = None
        self.menu: Optional[MenuManager] = None
        self.games: Optional[GameManager] = None
        self.mod: Optional[ModerationCommands] = None
        self.voices: Optional[VoiceTriggerManager] = None
        self.store: Optional[BotDataStore] = None
        self.quiz: Optional[QuizManager] = None
        self.autoreact: Optional[AutoReactManager] = None
        self.chess_stats: Optional[ChessStatsManager] = None
        self.welcome: Optional[WelcomeManager] = None
        self.antispam: Optional[AntiSpamManager] = None
        self.music_suggest: Optional[MusicSuggestManager] = None
        self.aura: Optional[AuraManager] = None
        self.reminders: Optional[ReminderManager] = None
        self.shazam: Optional[ShazamLyricsManager] = None

        self._stop_event = threading.Event()
        self._killing = threading.Event()
        self._sub_lock = threading.Lock()
        self._subscribed_rooms: Set[str] = set()
        self._room_names: Dict[str, str] = {}
        self._allowed_rooms: Set[str] = set(config.rooms)
        self._cooldowns: Dict[Tuple[str, str], float] = {}
        self._cooldown_lock = threading.Lock()

        self._own_history_lock = threading.Lock()
        self._own_history: Dict[str, Deque[Tuple[str, str]]] = {}
        self._room_recent: Dict[str, Deque[Tuple[str, str]]] = {}

        self._ttl_lock = threading.Lock()
        self._pending_ttl: List[Tuple[str, str, float, float]] = []
        self._scheduled_deletes: Set[str] = set()

    def log(self, *args: Any) -> None:
        stamp = time.strftime("%H:%M:%S")
        line = f"[{stamp}] " + " ".join(str(a) for a in args)
        if self.channel_logger is not None:
            self.channel_logger.emit(line)
        else:
            print(line, flush=True)

    def get_room_name(self, room_id: str) -> str:
        name = self._room_names.get(room_id)
        if name:
            return name
        try:
            room = self.client.room(room_id)
            if isinstance(room, dict):
                resolved = str(room.get("name") or room.get("title") or "").strip()
                if resolved:
                    self._room_names[room_id] = resolved
                    return resolved
        except Exception:
            pass
        return room_id

    # -- Owner verification ------------------------------------------------

    def _resolve_owner_identities(self) -> None:
        for uname in list(self.owner_usernames):
            try:
                found = self.client.user_by_mention(uname)
                uid = _user_id(found)
                if uid:
                    self.owner_ids.add(uid)
            except Exception:
                pass
        self.log(
            f"[owner] Authorized owner IDs: {sorted(self.owner_ids)} | "
            f"usernames: {sorted(self.owner_usernames)}"
        )

    def is_owner(self, msg: Message) -> bool:
        if self.owner_ids:
            return bool(msg.sender_id and msg.sender_id in self.owner_ids)
        return bool(msg.sender_name and msg.sender_name.strip().lower() in self.owner_usernames)

    def is_bot_admin(self, msg: Message) -> bool:
        if self.is_owner(msg):
            return True
        uid = str(msg.sender_id or "").strip()
        if not uid:
            return False
        if uid in self.config.bot_admins:
            return True
        if self.store is not None and self.store.is_bot_admin(uid):
            return True
        return False

    def _resolve_ignore_target(self, msg: Message, args: List[str]) -> Tuple[str, str]:
        """Resolve (user_id, display_name) from reply_to or first command argument."""
        if isinstance(msg.reply_to, dict):
            sender = msg.reply_to.get("sender") if isinstance(msg.reply_to.get("sender"), dict) else {}
            r_uid = str(
                msg.reply_to.get("userId")
                or msg.reply_to.get("senderId")
                or sender.get("userId")
                or sender.get("_id")
                or sender.get("id")
                or ""
            )
            if r_uid:
                r_name = str(
                    sender.get("displayName")
                    or msg.reply_to.get("displayName")
                    or msg.reply_to.get("senderName")
                    or r_uid
                )
                return r_uid, r_name

        if not args:
            return "", ""

        token = args[0].strip().lstrip("@")
        if token.isdigit():
            found = self.info.lookup_user(token) if self.info is not None else None
            name = (
                str((found.get("user") or found).get("displayName") or token)
                if isinstance(found, dict)
                else token
            )
            return token, name

        if self.info is not None:
            found = self.info.lookup_user(token)
            if isinstance(found, dict):
                uid = _user_id(found)
                if uid:
                    inner = found.get("user") if isinstance(found.get("user"), dict) else found
                    name = str(inner.get("displayName") or inner.get("username") or token)
                    return uid, name
        return "", ""

    def _can_delete(self, msg: Message) -> bool:
        if self.is_owner(msg):
            return True
        if msg.sender_id == self.my_id:
            return True
        if msg.sender_id in self.config.bot_admins:
            return True
        return False

    # -- Instant $KILL shutdown --------------------------------------------

    def _execute_kill(self, msg: Message) -> None:
        if self._killing.is_set():
            return
        self._killing.set()
        self._stop_event.set()

        self.log(
            f"[KILL] Immediate shutdown requested by owner "
            f"({msg.sender_name or 'owner'} / {msg.sender_id}) in {msg.room_id}."
        )
        try:
            self.send_text(msg.room_id, "🛑 بات به دستور صاحب ربات خاموش شد.")
        except Exception:
            pass

        if self.games is not None:
            try:
                self.games.shutdown_all()
            except Exception:
                pass

        if self.channel_logger is not None:
            try:
                self.channel_logger.stop()
            except Exception:
                pass

        if self.rt is not None:
            try:
                self.rt.close()
            except Exception:
                pass

        try:
            self.client.close()
        except Exception:
            pass

        os._exit(0)

    # -- Authentication ----------------------------------------------------

    def authenticate(self) -> None:
        if self.client.token:
            try:
                self.client.auth_session()
                me = self.client.me()
                self.my_id = str(
                    self.client.user_id or me.get("userId") or me.get("id") or me.get("_id") or ""
                )
                self.my_name = str(me.get("displayName") or "")
                self.log(f"[auth] Token OK | bot_account={self.my_name} | user_id={self.my_id}")
                return
            except AuthenticationError:
                self.log("[auth] VASL_TOKEN rejected/expired.")

        if self.config.display_name and self.config.password:
            self.log(f"[auth] Logging in with username {self.config.display_name!r} (auto-captcha)...")
            self.client.login(self.config.display_name, self.config.password)
            me = self.client.me()
            self.my_id = str(
                self.client.user_id or me.get("userId") or me.get("id") or me.get("_id") or ""
            )
            self.my_name = str(me.get("displayName") or self.config.display_name)
            self.log(f"[auth] Login OK | bot_account={self.my_name} | user_id={self.my_id}")
            return

        raise AuthenticationError(
            "No valid credentials. Set VASL_TOKEN (or VASL_USER + VASL_PASS) in .env."
        )

    # -- Own-message tracking & auto-delete --------------------------------

    def _record_room_message(
        self, room_id: str, message_id: Optional[str], created_at: Optional[str] = None
    ) -> None:
        if not room_id or not message_id:
            return
        mid = str(message_id)
        ts = str(created_at or "")
        with self._own_history_lock:
            if len(self._room_recent) > 150 and room_id not in self._room_recent:
                oldest_room = next(iter(self._room_recent))
                self._room_recent.pop(oldest_room, None)
            dq = self._room_recent.setdefault(room_id, deque(maxlen=150))
            if not any(existing_id == mid for _, existing_id in dq):
                dq.append((ts, mid))

    def _get_room_recent_ids(self, room_id: str) -> List[Tuple[str, str]]:
        with self._own_history_lock:
            return list(self._room_recent.get(room_id, ()))

    def _forget_room_ids(self, room_id: str, ids: Set[str]) -> None:
        if not ids:
            return
        with self._own_history_lock:
            for store, cap in ((self._room_recent, 150), (self._own_history, 120)):
                dq = store.get(room_id)
                if dq is not None:
                    store[room_id] = deque((item for item in dq if item[1] not in ids), maxlen=cap)

    def _record_own_message(
        self, room_id: str, message_id: Optional[str], created_at: Optional[str] = None
    ) -> None:
        if not room_id or not message_id:
            return
        mid = str(message_id)
        ts = str(created_at or "")
        with self._own_history_lock:
            if len(self._own_history) > 150 and room_id not in self._own_history:
                oldest_room = next(iter(self._own_history))
                self._own_history.pop(oldest_room, None)
            dq = self._own_history.setdefault(room_id, deque(maxlen=120))
            if not any(existing_id == mid for _, existing_id in dq):
                dq.append((ts, mid))
            rdq = self._room_recent.setdefault(room_id, deque(maxlen=150))
            if not any(existing_id == mid for _, existing_id in rdq):
                rdq.append((ts, mid))

    def _delete_message_safely(self, message_id: str) -> bool:
        if not message_id:
            return False
        try:
            self.client.delete_message(message_id)
            return True
        except Exception as exc:
            self.log(f"[delete] Could not delete {message_id}: {exc}")
            return False
        finally:
            with self._ttl_lock:
                self._scheduled_deletes.discard(message_id)

    def schedule_delete(self, message_id: Optional[str], delay: float) -> None:
        if not message_id or delay <= 0:
            return
        mid = str(message_id)
        with self._ttl_lock:
            if mid in self._scheduled_deletes:
                return
            self._scheduled_deletes.add(mid)
        timer = threading.Timer(delay, self._delete_message_safely, args=(mid,))
        timer.daemon = True
        timer.start()

    def _match_pending_ttl(self, room_id: str, message_id: str, content: str) -> None:
        cleaned = content.strip()
        if not room_id or not message_id or not cleaned:
            return
        now = time.monotonic()
        matched_ttl: Optional[float] = None
        with self._ttl_lock:
            kept: List[Tuple[str, str, float, float]] = []
            for entry in self._pending_ttl:
                r_id, txt, ttl, ts = entry
                if now - ts > 60.0:
                    continue
                if matched_ttl is None and r_id == room_id and txt == cleaned:
                    matched_ttl = ttl
                    continue
                kept.append(entry)
            self._pending_ttl = kept
        if matched_ttl is not None:
            self.schedule_delete(message_id, matched_ttl)

    # -- Messaging ---------------------------------------------------------

    def send_text(self, room_id: str, text: str, *, ttl: Optional[float] = None) -> Any:
        if not room_id or not text:
            return None
        ack = None
        if self.rt is not None and self.rt.connected:
            try:
                ack = self.rt.send_message(room_id, text)
            except Exception as exc:
                self.log(f"[send] Socket send failed, falling back to REST: {exc}")
        if ack is None:
            try:
                ack = self.client.send_message(room_id, text)
            except Exception as exc:
                self.log(f"[send] REST send failed in {room_id}: {exc}")
                return None

        msg_id = VaslBot.message_id_from_ack(ack)
        if msg_id:
            self._record_own_message(room_id, msg_id)
            if ttl is not None and ttl > 0:
                self.schedule_delete(msg_id, ttl)
        elif ttl is not None and ttl > 0:
            with self._ttl_lock:
                self._pending_ttl.append((room_id, text.strip(), float(ttl), time.monotonic()))
        return ack


    def send_photo(
        self,
        room_id: str,
        png: bytes,
        width: int,
        height: int,
        *,
        caption: str = "",
    ) -> Any:
        """Upload one PNG and post it as a chat image (no link, no file card)."""
        if not room_id or not png:
            return None
        try:
            ack = self.client.send_file(
                png,
                room_id=room_id,
                filename="hafez-fal.png",
                mime_type="image/png",
                description=caption,
                width=width,
                height=height,
            )
        except Exception as exc:
            self.log(f"[send] image send failed in {room_id}: {exc}")
            return None
        msg_id = VaslBot.message_id_from_ack(ack)
        if msg_id:
            self._record_own_message(room_id, msg_id)
        return ack

    # -- $delete N implementation ------------------------------------------

    def _handle_delete_command(self, msg: Message, args: List[str]) -> None:
        p = self.prefix
        room_id = msg.room_id
        if not self._can_delete(msg):
            self.send_text(
                room_id,
                "⛔ فقط صاحب ربات (iqleft) یا ادمین‌های تعریف‌شده می‌توانند پیام‌ها را حذف کنند.",
                ttl=8.0,
            )
            return

        if not args:
            self.send_text(room_id, f"❓ تعداد پیام‌ها را مشخص کن! مثال:\n{p}delete 10", ttl=10.0)
            return

        try:
            count = int(normalize_digits(args[0]))
        except ValueError:
            self.send_text(room_id, f"⚠️ لطفاً یک عدد معتبر وارد کن! مثال:\n{p}delete 10", ttl=10.0)
            return

        if count < 1:
            self.send_text(room_id, "⚠️ عدد باید حداقل ۱ باشد.", ttl=8.0)
            return

        count = min(count, self.config.max_delete_count)
        cmd_msg_id = msg.message_id or ""

        candidates: Dict[str, str] = {}
        with self._own_history_lock:
            for ts, mid in self._own_history.get(room_id, ()):
                if mid and mid != cmd_msg_id:
                    candidates[mid] = ts

        history_msgs: List[Any] = []
        try:
            history_msgs = self.client.room_messages(room_id, limit=max(60, count * 4))
        except Exception:
            try:
                history_msgs = self.client.room_messages(room_id)
            except Exception as exc:
                self.log(f"[delete] room_messages failed in {room_id}: {exc}")

        for raw_m in history_msgs:
            if not isinstance(raw_m, dict):
                continue
            parsed = Message.from_socket(raw_m)
            mid = parsed.message_id or ""
            if not mid or mid == cmd_msg_id:
                continue
            sender_id = parsed.sender_id
            if not sender_id and isinstance(raw_m.get("game"), dict):
                challenger = raw_m["game"].get("challenger")
                if isinstance(challenger, dict):
                    sender_id = str(challenger.get("userId") or challenger.get("id") or "")
            if sender_id == self.my_id:
                candidates[mid] = str(parsed.created_at or candidates.get(mid) or "")

        ordered_ids = sorted(
            candidates.keys(),
            key=lambda mid: (candidates[mid], mid),
            reverse=True,
        )
        targets = ordered_ids[:count]

        if msg.sender_id == self.my_id and cmd_msg_id:
            self._delete_message_safely(cmd_msg_id)

        if not targets:
            self.send_text(room_id, "ℹ️ پیامی از طرف ربات برای حذف پیدا نشد.", ttl=6.0)
            return

        deleted_ok = 0
        for mid in targets:
            if self._delete_message_safely(mid):
                deleted_ok += 1
            time.sleep(0.22)

        deleted_set = set(targets)
        with self._own_history_lock:
            dq = self._own_history.get(room_id)
            if dq is not None:
                self._own_history[room_id] = deque(
                    (item for item in dq if item[1] not in deleted_set),
                    maxlen=250,
                )

        self.log(f"[delete] Deleted {deleted_ok}/{len(targets)} bot message(s) in {room_id}.")
        self.send_text(room_id, f"🗑️ تعداد {deleted_ok} پیام اخیر ربات حذف شد.", ttl=6.0)

    # -- Room discovery & subscription ------------------------------------

    def _discover_room_ids(self) -> List[str]:
        room_ids: List[str] = []
        if self.config.rooms:
            room_ids.extend(self.config.rooms)
        else:
            try:
                for room in self.client.my_rooms():
                    if isinstance(room, dict):
                        rid = room.get("roomId") or room.get("id") or room.get("_id")
                        if rid:
                            rid_str = str(rid)
                            room_ids.append(rid_str)
                            rname = str(room.get("name") or room.get("title") or "").strip()
                            if rname:
                                self._room_names[rid_str] = rname
            except Exception as exc:
                self.log(f"[rooms] my_rooms() failed: {exc}")

        if self.channel_logger and self.channel_logger.room_id:
            room_ids.append(self.channel_logger.room_id)

        return list(dict.fromkeys(room_ids))

    def _subscribe_all(self, initial: bool = False) -> None:
        if self.rt is None or not self.rt.connected or self._stop_event.is_set():
            return
        with self._sub_lock:
            room_ids = self._discover_room_ids()
            new_count = 0
            for rid in room_ids:
                if self._stop_event.is_set() or self.rt is None or not self.rt.connected:
                    break
                if rid in self._subscribed_rooms:
                    continue
                try:
                    ack = self.rt.subscribe(rid, timeout=6.0)
                    self._subscribed_rooms.add(rid)
                    new_count += 1
                    if initial and isinstance(ack, dict) and self.games is not None:
                        for container in (ack, ack.get("data")):
                            if isinstance(container, dict):
                                for key in ("messages", "items"):
                                    items = container.get(key)
                                    if isinstance(items, list):
                                        for item in items[-10:]:
                                            self.games.inspect_socket_payload(item, is_history=True)
                    time.sleep(0.08)
                except Exception as exc:
                    self.log(f"[rooms] subscribe {rid} skipped: {exc}")

            if initial:
                self.log(f"[rooms] Subscribed to {len(self._subscribed_rooms)} rooms (groups + PVs).")
            elif new_count:
                self.log(f"[rooms] Discovered & subscribed to {new_count} new room(s).")

    def _room_refresh_loop(self) -> None:
        while not self._stop_event.wait(self.config.room_refresh_seconds):
            try:
                self._subscribe_all(initial=False)
            except Exception as exc:
                self.log(f"[rooms] refresh error: {exc}")

    # -- Cooldown ----------------------------------------------------------

    def _check_cooldown(self, sender_id: str, key: str, seconds: float = 1.5) -> bool:
        now = time.monotonic()
        with self._cooldown_lock:
            seen = self._cooldowns.get((sender_id, key))
            if seen is not None and now - seen < seconds:
                return False
            self._cooldowns[(sender_id, key)] = now
            if len(self._cooldowns) > 1000:
                cutoff = now - 120.0
                self._cooldowns = {k: v for k, v in self._cooldowns.items() if v >= cutoff}
            return True

    # -- Command parser (strict single prefix, default "$") ----------------

    def _parse_command(self, raw_text: str) -> Optional[Tuple[str, List[str]]]:
        if not raw_text.startswith(self.prefix):
            return None
        body = normalize_digits(raw_text[len(self.prefix) :].strip())
        if not body:
            return None
        parts = body.split()
        return parts[0].lower(), parts[1:]

    # -- Event handling ----------------------------------------------------

    def _on_member_joined(self, payload: Any) -> None:
        if self._killing.is_set() or self.welcome is None or not isinstance(payload, dict):
            return
        try:
            rid = str(payload.get("roomId") or payload.get("room") or "")
            user = payload.get("user") if isinstance(payload.get("user"), dict) else payload
            uid = str(user.get("userId") or user.get("_id") or user.get("id") or "")
            name = str(user.get("displayName") or user.get("username") or user.get("name") or "")
            if rid:
                self.welcome.welcome_member(rid, uid, name, self.my_id)
        except Exception:
            pass

    def _on_new_message(self, payload: Any) -> None:
        if self._killing.is_set():
            return
        try:
            msg = Message.from_socket(payload)
            if not msg.room_id:
                return

            # 0. Priority check: $KILL from owner (iqleft) works IMMEDIATELY from ANY room/channel
            if msg.is_text:
                parsed_priority = self._parse_command(msg.content.strip())
                if parsed_priority and parsed_priority[0] in KILL_COMMANDS:
                    if self.is_owner(msg):
                        threading.Thread(
                            target=self._execute_kill, args=(msg,), daemon=False
                        ).start()
                    else:
                        self.log(
                            f"[security] Ignored {self.prefix}KILL attempt from non-owner "
                            f"{msg.sender_name or '?'} ({msg.sender_id}) in {msg.room_id}"
                        )
                    return

            # Avoid feedback loops on bot's own log channel messages
            if (
                self.channel_logger
                and self.channel_logger.room_id
                and msg.room_id == self.channel_logger.room_id
                and msg.sender_id == self.my_id
            ):
                return

            if self._allowed_rooms and msg.room_id not in self._allowed_rooms:
                return

            # 0.5 Record message ID for fast $clear N (bounded, low-RAM)
            if msg.message_id:
                self._record_room_message(msg.room_id, msg.message_id, msg.created_at)

            # 1. Always inspect LIVE game invites (including own manual chess invites)
            if self.games is not None:
                self.games.inspect_socket_payload(payload, is_history=False)

            # 2. Track own messages + fallback menu/TTL hooks
            if msg.sender_id == self.my_id:
                if msg.message_id:
                    self._record_own_message(msg.room_id, msg.message_id, msg.created_at)
                    if self.menu is not None:
                        self.menu.note_own_message(msg.room_id, msg.message_id, msg.content)
                    self._match_pending_ttl(msg.room_id, msg.message_id, msg.content)
                if not self.config.allow_self_commands:
                    parsed_self = self._parse_command(msg.content.strip())
                    if not parsed_self or parsed_self[0] not in DELETE_COMMANDS:
                        return

            # 2.5 Auto-Welcome on system join messages
            if self.welcome is not None and msg.sender_id != self.my_id:
                if self.welcome.inspect_system_message(msg, self.my_id):
                    return

            # 2.6 Anti-Spam & Anti-Link check (runs on all non-admin messages)
            if self.antispam is not None and msg.sender_id != self.my_id:
                if self.antispam.check_message(msg):
                    return

            # 2.7 Bot-level Ignore List (Owner-blocked users get complete silence)
            if (
                self.store is not None
                and msg.sender_id
                and msg.sender_id != self.my_id
                and not self.is_owner(msg)
                and self.store.is_user_ignored(msg.sender_id)
            ):
                return

            if not msg.is_text:
                return

            raw_text = msg.content.strip()
            if not raw_text:
                return

            # 3. Interactive menu number selection (1, 2, 3, 9, 0 — Persian or ASCII digits)
            if self.menu is not None and self.menu.handle_number_input(
                msg.room_id, msg.sender_id, raw_text
            ):
                return

            # 4. Strict prefix command dispatch (default "$")
            parsed = self._parse_command(raw_text)
            if parsed is None:
                # 4.5 Direct "who are you" reply -> "ربات iqleft"
                if msg.sender_id != self.my_id and re.search(r"\bwho\s+are\s+you\b", raw_text, re.I):
                    if self._check_cooldown(msg.room_id, "who_are_you", 5.0):
                        self.send_text(msg.room_id, "ربات iqleft")
                    return
                # 5. Active quiz answer check (non-command messages)
                if self.quiz is not None and msg.sender_id != self.my_id:
                    if self.quiz.check_answer(msg):
                        return
                # 6. Keyword-triggered voice auto-responder
                voiced = False
                if self.voices is not None and msg.sender_id != self.my_id:
                    voiced = self.voices.handle_text_message(msg)
                # 7. Silent Auto-React (only if no voice was triggered)
                if not voiced and self.autoreact is not None and msg.sender_id != self.my_id:
                    self.autoreact.maybe_react(msg)
                return

            cmd, args = parsed
            threading.Thread(
                target=self._run_command,
                args=(cmd, args, msg),
                daemon=True,
            ).start()
        except Exception:
            self.log("[error] _on_new_message failed:\n" + traceback.format_exc())

    def _run_command(self, cmd: str, args: List[str], msg: Message) -> None:
        assert self.info is not None and self.menu is not None and self.games is not None
        room_id = msg.room_id

        try:
            # --- Owner-Only Bot Ignore / Unignore ($ignore, $unignore, $ignored) ---
            if self.store is not None and cmd in IGNORE_COMMANDS:
                if not self.is_owner(msg):
                    return
                uid, name = self._resolve_ignore_target(msg, args)
                if not uid:
                    self.send_text(
                        room_id,
                        f"❓ روی پیام کاربر ریپلای کن یا نام/آیدی او را بنویس. مثال:\n{self.prefix}ignore username",
                        ttl=12.0,
                    )
                    return
                if uid == self.my_id or uid in self.owner_ids:
                    self.send_text(room_id, "🛡️ امکان بلاک کردن صاحب ربات یا خود ربات وجود ندارد.", ttl=10.0)
                    return
                self.store.ignore_user(uid, name)
                self.log(f"[owner] Ignored user {name} ({uid}) by {msg.sender_id}")
                self.send_text(
                    room_id,
                    f"🔇 کاربر «{name}» از استفاده از ربات محروم شد (بات دیگر هیچ پاسخی به او نمی‌دهد).",
                    ttl=12.0,
                )
                return

            if self.store is not None and cmd in UNIGNORE_COMMANDS:
                if not self.is_owner(msg):
                    return
                uid, name = self._resolve_ignore_target(msg, args)
                if not uid:
                    self.send_text(
                        room_id,
                        f"❓ روی پیام کاربر ریپلای کن یا نام/آیدی او را بنویس. مثال:\n{self.prefix}unignore username",
                        ttl=12.0,
                    )
                    return
                removed_name = self.store.unignore_user(uid)
                if removed_name is None:
                    self.send_text(room_id, "ℹ️ این کاربر در لیست محروم‌های ربات نبود.", ttl=10.0)
                else:
                    self.log(f"[owner] Unignored user {removed_name} ({uid}) by {msg.sender_id}")
                    self.send_text(
                        room_id,
                        f"🔊 محرومیت کاربر «{removed_name}» از ربات برداشته شد.",
                        ttl=12.0,
                    )
                return

            if self.store is not None and cmd in IGNORED_LIST_COMMANDS:
                if not self.is_owner(msg):
                    return
                items = self.store.list_ignored_users()
                if not items:
                    self.send_text(room_id, "✅ هیچ کاربری از ربات محروم نیست.", ttl=12.0)
                    return
                lines = [f"🔇 لیست محروم‌های ربات ({len(items)} نفر):", ""]
                for idx, (uid, name) in enumerate(items[:30], 1):
                    lines.append(f"{idx}. {name} ({uid})")
                self.send_text(room_id, "\n".join(lines), ttl=25.0)
                return

            # --- Owner-Only Bot Admin Delegation ($addbotadmin, $delbotadmin, $botadmins) ---
            if self.store is not None and cmd in ADD_BOTADMIN_COMMANDS:
                if not self.is_owner(msg):
                    self.send_text(room_id, "⛔ فقط مالک ربات می‌تواند ادمین ربات اضافه کند.", ttl=8.0)
                    return
                uid, name = self._resolve_ignore_target(msg, args)
                if not uid or uid == self.my_id:
                    self.send_text(
                        room_id,
                        f"❓ روی پیام کاربر ریپلای کن یا نامش را بنویس. مثال:\n{self.prefix}addbotadmin username",
                        ttl=12.0,
                    )
                    return
                added = self.store.add_bot_admin(uid, name, msg.sender_name or msg.sender_id)
                self.log(f"[owner] addbotadmin {name} ({uid}) by {msg.sender_id}")
                if added:
                    self.send_text(
                        room_id,
                        f"🛡️ کاربر «{name}» (`{uid}`) به لیست ادمین‌های ربات اضافه شد!\n"
                        f"اکنون به دستورات مدیریت، اخطار و تنظیمات گروه دسترسی دارد.",
                        ttl=18.0,
                    )
                else:
                    self.send_text(room_id, f"ℹ️ «{name}» از قبل ادمین ربات بود.", ttl=10.0)
                return

            if self.store is not None and cmd in DEL_BOTADMIN_COMMANDS:
                if not self.is_owner(msg):
                    self.send_text(room_id, "⛔ فقط مالک ربات می‌تواند ادمین ربات را حذف کند.", ttl=8.0)
                    return
                uid, name = self._resolve_ignore_target(msg, args)
                if not uid:
                    self.send_text(room_id, f"❓ مثال: {self.prefix}delbotadmin username (یا با ریپلای)", ttl=10.0)
                    return
                removed = self.store.remove_bot_admin(uid)
                if removed is None:
                    self.send_text(room_id, "ℹ️ این کاربر در لیست ادمین‌های ربات نبود.", ttl=10.0)
                else:
                    self.log(f"[owner] delbotadmin {removed} ({uid}) by {msg.sender_id}")
                    self.send_text(room_id, f"🗑️ دسترسی ادمین ربات از «{removed}» گرفته شد.", ttl=14.0)
                return

            if self.store is not None and cmd in LIST_BOTADMINS_COMMANDS:
                if not self.is_bot_admin(msg):
                    return
                admins = self.store.list_bot_admins()
                lines = [
                    "🛡️ لیست مدیران IcyBot",
                    f"👑 مالک: {', '.join(sorted(self.owner_usernames)) or ', '.join(sorted(self.owner_ids))}",
                    "",
                ]
                if not admins:
                    lines.append("👤 هنوز هیچ ادمین رباتی با دستور اضافه نشده است.")
                else:
                    lines.append(f"🛡️ ادمین‌های ربات ({len(admins)} نفر):")
                    for idx, (uid, name) in enumerate(admins, 1):
                        lines.append(f"  {idx}. {name} ({uid})")
                self.send_text(room_id, "\n".join(lines), ttl=25.0)
                return

            # --- Warning System ($warn / $unwarn / $warns / $clearwarns) ---
            if self.store is not None and cmd in (WARN_COMMANDS | UNWARN_COMMANDS | WARNS_COMMANDS | CLEAR_WARNS_COMMANDS):
                is_allowed = self.is_bot_admin(msg) or (self.mod is not None and self.mod._sender_is_allowed(msg))
                if cmd in WARNS_COMMANDS:
                    uid, name = self._resolve_ignore_target(msg, args)
                    if not uid:
                        uid, name = msg.sender_id, (msg.sender_name or msg.sender_id)
                    items = self.store.get_warnings(room_id, uid)
                    if not items:
                        self.send_text(room_id, f"✅ «{name}» هیچ اخطاری در این گروه ندارد (0/3).", ttl=15.0)
                    else:
                        lines = [f"⚠️ اخطارهای «{name}» ({len(items)}/3):", ""]
                        for i, it in enumerate(items, 1):
                            lines.append(f"{i}. [{it.get('at', '')}] {it.get('reason', '')}")
                        self.send_text(room_id, "\n".join(lines), ttl=25.0)
                    return

                if not is_allowed:
                    self.send_text(room_id, "⛔ فقط ادمین یا مالک ربات می‌تواند اخطار ثبت/حذف کند.", ttl=8.0)
                    return

                uid, name = self._resolve_ignore_target(msg, args)
                if not uid:
                    self.send_text(room_id, f"❓ روی پیام کاربر ریپلای کن یا نامش را بنویس. مثال:\n{self.prefix}warn username اسپم", ttl=12.0)
                    return
                if uid == self.my_id or uid in self.owner_ids:
                    self.send_text(room_id, "🛡️ امکان اخطار دادن به مالک یا خود ربات وجود ندارد.", ttl=10.0)
                    return

                if cmd in WARN_COMMANDS:
                    reason_args = args if msg.reply_to else args[1:]
                    reason = " ".join(reason_args).strip() or "عدم رعایت قوانین گروه"
                    count = self.store.add_warning(room_id, uid, name, reason)
                    if count >= 3:
                        self.store.clear_warnings(room_id, uid)
                        try:
                            self.client.mute_user(room_id, uid, duration="15m")
                            mute_note = "🔇 به‌دلیل رسیدن به ۳ اخطار، کاربر برای **۱۵ دقیقه سکوت** شد و اخطارها ریست شد!"
                        except Exception:
                            mute_note = "⚠️ کاربر به ۳ اخطار رسید (ربات برای سکوت خودکار نیاز به ادمین بودن در گروه دارد)."
                        self.send_text(
                            room_id,
                            f"🚨 اخطار سوم (3/3) برای «{name}»!\n📝 دلیل: {reason}\n{mute_note}",
                            ttl=30.0,
                        )
                    else:
                        self.send_text(
                            room_id,
                            f"⚠️ اخطار **{count}/3** برای «{name}» ثبت شد!\n📝 دلیل: {reason}\n"
                            f"(در اخطار سوم ۱۵ دقیقه سکوت خودکار اعمال می‌شود)",
                            ttl=25.0,
                        )
                    return

                if cmd in UNWARN_COMMANDS:
                    rem = self.store.remove_warning(room_id, uid)
                    self.send_text(room_id, f"✅ یک اخطار از «{name}» کم شد (باقی‌مانده: {rem}/3).", ttl=15.0)
                    return

                if cmd in CLEAR_WARNS_COMMANDS:
                    self.store.clear_warnings(room_id, uid)
                    self.send_text(room_id, f"🧹 تمام اخطارهای «{name}» در این گروه پاک شد.", ttl=15.0)
                    return

            # --- $sfx (On-Demand Meme Sound Effects & Voices) ---
            if self.voices is not None and cmd in SFX_COMMANDS:
                if not self._check_cooldown(msg.sender_id, "sfx", 3.0):
                    return
                res = self.voices.play_by_name(msg, " ".join(args))
                if res:
                    self.send_text(room_id, res, ttl=25.0)
                return

            # --- $ai (Offline Lightweight AI <10 MB RAM) & $calc ---
            if cmd in AI_COMMANDS:
                if not self._check_cooldown(msg.sender_id, "ai", 1.5):
                    return
                ans = OFFLINE_AI.chat(
                    " ".join(args),
                    user_id=msg.sender_id,
                    user_name=msg.sender_name or "",
                )
                self.send_text(room_id, ans, ttl=90.0)
                return

            if cmd in CALC_COMMANDS:
                if not self._check_cooldown(msg.sender_id, "calc", 1.2):
                    return
                self.send_text(room_id, cmd_calc(args, prefix=self.prefix), ttl=40.0)
                return

            # --- $delete ---
            if cmd in DELETE_COMMANDS:
                if not self._check_cooldown(msg.sender_id, "delete", 2.0):
                    return
                self._handle_delete_command(msg, args)
                return

            # --- $cm (Active Games / Current Matches) ---
            if cmd in CM_COMMANDS:
                if not self._check_cooldown(msg.sender_id, "cm", 1.5):
                    return
                self.send_text(room_id, self.games.format_active_games(), ttl=30.0)
                return

            # --- $shazam (Song Detection) ---
            if self.shazam is not None and cmd in SHAZAM_COMMANDS:
                if not self._check_cooldown(msg.sender_id, "shazam", 8.0):
                    return
                self.send_text(room_id, self.shazam.detect_song_from_reply(msg), ttl=60.0)
                return

            # --- $lyrics <song> ---
            if self.shazam is not None and cmd in LYRICS_COMMANDS:
                if not self._check_cooldown(msg.sender_id, "lyrics", 3.0):
                    return
                self.send_text(room_id, self.shazam.fetch_lyrics(" ".join(args)), ttl=90.0)
                return

            # --- $remind <time> <text> ---
            if self.reminders is not None and cmd in REMIND_COMMANDS:
                if not self._check_cooldown(msg.sender_id, "remind", 2.0):
                    return
                self.send_text(room_id, self.reminders.schedule(msg, args), ttl=20.0)
                return

            # --- $aura & $auratop ---
            if self.aura is not None and cmd in AURA_COMMANDS:
                if not self._check_cooldown(msg.sender_id, "aura", 2.0):
                    return
                self.send_text(room_id, self.aura.check_aura(msg.sender_id, msg.sender_name or msg.sender_id), ttl=40.0)
                return

            if self.aura is not None and cmd in AURA_TOP_COMMANDS:
                if not self._check_cooldown(msg.sender_id, "auratop", 2.0):
                    return
                self.send_text(room_id, self.aura.format_leaderboard(), ttl=40.0)
                return

            # --- Music Suggestion ($suggestme [query]) ---
            if self.music_suggest is not None and cmd in MUSIC_SUGGEST_COMMANDS:
                if not self._check_cooldown(msg.sender_id, "suggestme", 3.0):
                    return
                self.send_text(room_id, self.music_suggest.suggest(" ".join(args)), ttl=60.0)
                return

            # --- Speed Quiz ($quiz, $quiztop) ---
            if self.quiz is not None and cmd in QUIZ_COMMANDS:
                if not self._check_cooldown(msg.sender_id, "quiz", 3.0):
                    return
                self.quiz.start_quiz(room_id)
                return

            if self.quiz is not None and cmd in QUIZ_TOP_COMMANDS:
                if not self._check_cooldown(msg.sender_id, "quiztop", 2.0):
                    return
                self.send_text(room_id, self.quiz.format_leaderboard(), ttl=35.0)
                return

            # --- Chess Stats ($chessstats / $cs) ---
            if self.chess_stats is not None and cmd in CHESS_STATS_COMMANDS:
                if not self._check_cooldown(msg.sender_id, "chessstats", 2.0):
                    return
                target_id = msg.sender_id
                target_name = msg.sender_name or msg.sender_id
                if msg.reply_to and isinstance(msg.reply_to, dict):
                    s_obj = msg.reply_to.get("sender") if isinstance(msg.reply_to.get("sender"), dict) else {}
                    r_uid = str(msg.reply_to.get("userId") or msg.reply_to.get("senderId") or s_obj.get("userId") or "")
                    if r_uid:
                        target_id = r_uid
                        target_name = str(s_obj.get("displayName") or msg.reply_to.get("displayName") or r_uid)
                self.send_text(room_id, self.chess_stats.format_stats(target_id, target_name), ttl=35.0)
                return

            # --- Admin Toggles: $autoreact, $welcome, $antispam, $antilink ---
            if cmd in (AUTOREACT_COMMANDS | WELCOME_COMMANDS | ANTISPAM_COMMANDS | ANTILINK_COMMANDS):
                if not (self.is_owner(msg) or (self.mod is not None and self.mod._sender_is_allowed(msg))):
                    self.send_text(room_id, "⛔ فقط ادمین گروه یا صاحب ربات می‌تواند این تنظیم را تغییر دهد.", ttl=8.0)
                    return
                arg = (args[0].lower() if args else "").strip()
                if arg in {"on", "روشن", "1", "enable", "فعال"}:
                    val = True
                elif arg in {"off", "خاموش", "0", "disable", "غیرفعال"}:
                    val = False
                else:
                    self.send_text(room_id, f"❓ استفاده:\n{self.prefix}{cmd} on\n{self.prefix}{cmd} off", ttl=12.0)
                    return
                if cmd in AUTOREACT_COMMANDS and self.autoreact is not None:
                    self.send_text(room_id, self.autoreact.set_enabled(room_id, val), ttl=12.0)
                elif cmd in WELCOME_COMMANDS and self.welcome is not None:
                    self.send_text(room_id, self.welcome.set_enabled(room_id, val), ttl=12.0)
                elif cmd in ANTISPAM_COMMANDS and self.antispam is not None:
                    self.send_text(room_id, self.antispam.set_antispam(room_id, val), ttl=12.0)
                elif cmd in ANTILINK_COMMANDS and self.antispam is not None:
                    self.send_text(room_id, self.antispam.set_antilink(room_id, val), ttl=12.0)
                return

            # --- Voice Auto-Responder Commands ($voices, $addvoice, $delvoice, $voice on/off) ---
            if self.voices is not None and cmd in VOICE_LIST_COMMANDS:
                if not self._check_cooldown(msg.sender_id, "voices", 2.0):
                    return
                self.send_text(room_id, self.voices.format_list(room_id), ttl=35.0)
                return

            if self.voices is not None and cmd in ADD_VOICE_COMMANDS:
                if not self.is_owner(msg):
                    self.send_text(room_id, "⛔ فقط صاحب ربات (iqleft) می‌تواند ویس جدید اضافه کند.", ttl=8.0)
                    return
                raw_kws = " ".join(args).strip()
                res = self.voices.add_from_reply(msg, raw_kws)
                self.send_text(room_id, res, ttl=20.0)
                return

            if self.voices is not None and cmd in DEL_VOICE_COMMANDS:
                if not self.is_owner(msg):
                    self.send_text(room_id, "⛔ فقط صاحب ربات (iqleft) می‌تواند ویس حذف کند.", ttl=8.0)
                    return
                res = self.voices.remove_trigger(" ".join(args).strip())
                self.send_text(room_id, res, ttl=15.0)
                return

            if self.voices is not None and cmd in VOICE_TOGGLE_COMMANDS:
                if not (self.is_owner(msg) or (self.mod is not None and self.mod._sender_is_allowed(msg))):
                    self.send_text(room_id, "⛔ فقط صاحب ربات یا ادمین گروه می‌تواند ویس خودکار را روشن/خاموش کند.", ttl=8.0)
                    return
                arg = (args[0].lower() if args else "").strip()
                if arg in {"on", "روشن", "1", "enable", "فعال"}:
                    self.send_text(room_id, self.voices.set_room_enabled(room_id, True), ttl=12.0)
                elif arg in {"off", "خاموش", "0", "disable", "غیرفعال"}:
                    self.send_text(room_id, self.voices.set_room_enabled(room_id, False), ttl=12.0)
                else:
                    self.send_text(
                        room_id,
                        f"❓ استفاده:\n{self.prefix}voice on (روشن)\n{self.prefix}voice off (خاموش)\n{self.prefix}voices (لیست ویس‌ها)",
                        ttl=15.0,
                    )
                return

            # --- Group Moderation Commands ---
            if self.config.enable_moderation and self.mod is not None and cmd in MOD_COMMAND_NAMES:
                if not self._check_cooldown(msg.sender_id, f"mod:{cmd}", 1.2):
                    return
                self.mod.handle(cmd, args, msg)
                return

            # --- Info commands ---
            if cmd in {"help", "راهنما"}:
                if not self._check_cooldown(msg.sender_id, "help", 1.5):
                    return
                self.menu.open_main(room_id, msg.sender_id)

            elif cmd in {"ping", "پینگ"}:
                if not self._check_cooldown(msg.sender_id, "ping", 1.5):
                    return
                self.send_text(room_id, self.info.ping())

            elif cmd in {"info", "اطلاعات"}:
                if not self._check_cooldown(msg.sender_id, "info", 2.0):
                    return
                self.send_text(room_id, self.info.info(room_id))

            elif cmd in {"me", "من"}:
                if not self._check_cooldown(msg.sender_id, "me", 2.0):
                    return
                self.send_text(room_id, self.info.me(msg))

            elif cmd in {"members", "اعضا"}:
                if not self._check_cooldown(msg.sender_id, "members", 3.0):
                    return
                self.send_text(room_id, self.info.members(room_id))

            elif cmd in {"online", "آنلاین"}:
                if not self._check_cooldown(msg.sender_id, "online", 3.0):
                    return
                self.send_text(room_id, self.info.online(room_id))

            elif cmd in {"profile", "پروفایل"}:
                if not self._check_cooldown(msg.sender_id, "profile", 2.0):
                    return
                self.send_text(room_id, self.info.profile(msg, args))

            elif cmd in {"top", "برترین", "برترینها"}:
                if not self._check_cooldown(msg.sender_id, "top", 3.0):
                    return
                self.send_text(room_id, self.info.top())

            elif cmd in {"whois", "کاربر"}:
                if not self._check_cooldown(msg.sender_id, "whois", 2.0):
                    return
                self.send_text(room_id, self.info.whois(msg, args))

            elif cmd in {"link", "لینک"}:
                if not self._check_cooldown(msg.sender_id, "link", 2.0):
                    return
                self.send_text(room_id, self.info.link(msg, args))

            # --- Games & Fun ---
            elif cmd in {"play", "بازی"}:
                if not self._check_cooldown(msg.sender_id, "play", 2.5):
                    return
                level_arg = args[0] if args else None
                self.games.accept_replied_game(room_id, msg.reply_to, level_arg=level_arg)

            elif cmd in {"p", "chess", "شطرنج"}:
                if not self._check_cooldown(msg.sender_id, "chess_invite", 3.0):
                    return
                level_arg = args[0] if args else "m"
                self.games.create_chess_invite(room_id, level_arg)

            elif cmd in {"xo", "دوز"}:
                if not self._check_cooldown(msg.sender_id, "game_invite", 3.0):
                    return
                self.games.create_other_game_invite(room_id, "xo")

            elif cmd in {"connect4", "c4"}:
                if not self._check_cooldown(msg.sender_id, "game_invite", 3.0):
                    return
                self.games.create_other_game_invite(room_id, "connect4")

            elif cmd in {"memory", "حافظه"}:
                if not self._check_cooldown(msg.sender_id, "game_invite", 3.0):
                    return
                self.games.create_other_game_invite(room_id, "memory")

            elif cmd in {"rps", "سنگ"}:
                if not self._check_cooldown(msg.sender_id, "game_invite", 3.0):
                    return
                self.games.create_other_game_invite(room_id, "rps")

            elif cmd in {"dice", "تاس"}:
                if not self._check_cooldown(msg.sender_id, "fun", 1.5):
                    return
                self.send_text(room_id, cmd_dice(args))

            elif cmd in {"flip", "coin", "سکه"}:
                if not self._check_cooldown(msg.sender_id, "fun", 1.5):
                    return
                self.send_text(room_id, cmd_flip())

            elif cmd in {"8ball", "پیشگو"}:
                if not self._check_cooldown(msg.sender_id, "fun", 1.5):
                    return
                self.send_text(room_id, cmd_8ball(args, prefix=self.prefix))

            elif cmd in FAL_COMMANDS:
                if not self._check_cooldown(msg.sender_id, "fal", 2.0):
                    return
                verses, reading = pick_fal_fortune()
                card = render_fal_png(verses, reading)
                if card is not None:
                    png, width, height = card
                    if self.send_photo(room_id, png, width, height) is not None:
                        return
                # Fallback: Pillow/font missing or upload rejected.
                self.send_text(room_id, format_fal_text(verses, reading))

            elif cmd in SHIP_COMMANDS:
                if not self._check_cooldown(msg.sender_id, "fun", 1.5):
                    return
                _, r_name = self._resolve_ignore_target(msg, [])
                self.send_text(room_id, cmd_ship(msg.sender_name or "تو", args, reply_name=r_name, prefix=self.prefix), ttl=40.0)

            elif cmd in RATE_COMMANDS:
                if not self._check_cooldown(msg.sender_id, "fun", 1.5):
                    return
                self.send_text(room_id, cmd_rate(args, prefix=self.prefix), ttl=35.0)

            elif cmd in ROAST_COMMANDS:
                if not self._check_cooldown(msg.sender_id, "fun", 2.0):
                    return
                t_uid, t_name = self._resolve_ignore_target(msg, args)
                target_label = t_name or (" ".join(args).strip().lstrip("@") if args else (msg.sender_name or "تو"))
                is_own_t = bool(t_uid in self.owner_ids or target_label.lower() in self.owner_usernames)
                self.send_text(room_id, cmd_roast(target_label, is_owner_target=is_own_t), ttl=35.0)

            elif cmd in COMPLIMENT_COMMANDS:
                if not self._check_cooldown(msg.sender_id, "fun", 2.0):
                    return
                _, t_name = self._resolve_ignore_target(msg, args)
                target_label = t_name or (" ".join(args).strip().lstrip("@") if args else (msg.sender_name or "تو"))
                self.send_text(room_id, cmd_compliment(target_label), ttl=35.0)

            elif cmd in TRUTH_COMMANDS:
                if not self._check_cooldown(msg.sender_id, "fun", 1.5):
                    return
                self.send_text(room_id, cmd_truth(), ttl=45.0)

            elif cmd in DARE_COMMANDS:
                if not self._check_cooldown(msg.sender_id, "fun", 1.5):
                    return
                self.send_text(room_id, cmd_dare(), ttl=45.0)

            elif cmd in WYR_COMMANDS:
                if not self._check_cooldown(msg.sender_id, "fun", 1.5):
                    return
                self.send_text(room_id, cmd_wyr(), ttl=45.0)

            elif cmd in CHOOSE_COMMANDS:
                if not self._check_cooldown(msg.sender_id, "fun", 1.5):
                    return
                self.send_text(room_id, cmd_choose(args, prefix=self.prefix), ttl=35.0)

            elif cmd in QUOTE_COMMANDS:
                if not self._check_cooldown(msg.sender_id, "fun", 1.5):
                    return
                self.send_text(room_id, cmd_quote(), ttl=45.0)

            elif cmd in JOKE_COMMANDS:
                if not self._check_cooldown(msg.sender_id, "fun", 1.5):
                    return
                self.send_text(room_id, cmd_joke(), ttl=45.0)

        except Exception:
            self.log(f"[cmd] handler for {self.prefix}{cmd} failed:\n" + traceback.format_exc())

    # -- Run loop ----------------------------------------------------------

    def run(self) -> int:
        enable_utf8_console()
        self.authenticate()

        self.channel_logger = ChannelLogger(
            self.client,
            self.config.log_channel,
            enabled=self.config.log_channel_enabled,
            flush_seconds=self.config.log_flush_seconds,
        )
        log_room_id = self.channel_logger.start()
        if log_room_id:
            self.log(f"[log-channel] Mirroring CMD logs to room: {log_room_id}")

        self._resolve_owner_identities()

        self.info = InfoCommands(self.client, prefix=self.prefix, logger=self.log)
        self.menu = MenuManager(
            self.client,
            self.send_text,
            prefix=self.prefix,
            ttl_seconds=self.config.menu_ttl_seconds,
            logger=self.log,
        )
        OFFLINE_AI.prefix = self.prefix
        self.store = BotDataStore(Path(__file__).resolve().parent / "data" / "bot_data.json", logger=self.log)
        self.chess_stats = ChessStatsManager(self.store, prefix=self.prefix)
        self.quiz = QuizManager(self.store, self.send_text, prefix=self.prefix, logger=self.log)
        self.autoreact = AutoReactManager(self.client, self.store, default_enabled=True, logger=self.log)
        self.welcome = WelcomeManager(
            self.client,
            self.store,
            self.send_text,
            Path(self.config.voices_dir),
            default_enabled=False,
            ttl_seconds=30.0,
            logger=self.log,
        )
        self.games = GameManager(
            self.client,
            self.my_id,
            self.config,
            self.send_text,
            room_name_fn=self.get_room_name,
            on_chess_end_fn=self.chess_stats.record,
            logger=self.log,
        )
        self.mod = ModerationCommands(
            self.client,
            self.info,
            self.my_id,
            owner_ids_fn=lambda: self.owner_ids,
            is_owner_fn=self.is_owner,
            send_fn=self.send_text,
            is_bot_admin_fn=self.is_bot_admin,
            prefix=self.prefix,
            max_clear_count=self.config.max_clear_count,
            recent_ids_fn=self._get_room_recent_ids,
            forget_ids_fn=self._forget_room_ids,
            logger=self.log,
        )
        self.antispam = AntiSpamManager(
            self.client,
            self.store,
            self.send_text,
            is_exempt_fn=lambda m: self.is_owner(m) or m.sender_id == self.my_id or (self.mod is not None and self.mod._sender_is_allowed(m)),
            logger=self.log,
        )
        self.music_suggest = MusicSuggestManager(
            self.client,
            prefix=self.prefix,
            logger=self.log,
        )
        self.aura = AuraManager(self.store, prefix=self.prefix)
        self.reminders = ReminderManager(self.send_text, prefix=self.prefix, logger=self.log)
        self.shazam = ShazamLyricsManager(self.client, prefix=self.prefix, logger=self.log)
        self.voices = VoiceTriggerManager(
            self.client,
            Path(self.config.voices_dir),
            enabled=self.config.voice_triggers_enabled,
            cooldown_seconds=self.config.voice_cooldown_seconds,
            reply_to_sender=self.config.voice_reply_to_sender,
            prefix=self.prefix,
            record_own_fn=self._record_own_message,
            logger=self.log,
        )

        if self.games.has_stockfish():
            self.log(
                f"[chess] Stockfish ready (shared, lazy): {self.config.stockfish_path} "
                f"(max_concurrent={self.config.max_concurrent_chess}, "
                f"Hash={self.config.engine_hash_mb}MB, Threads={self.config.engine_threads}, "
                f"GM={self.config.gm_move_time:g}s, idle_quit={self.config.engine_idle_seconds:g}s)"
            )
        else:
            self.log(
                f"[warn] Stockfish NOT found at {self.config.stockfish_path}. "
                "Other bot features will work; run install_stockfish.bat to enable chess."
            )

        self.rt = Realtime(
            token_provider=lambda: self.client.token,
            send_gap=self.config.send_gap,
            logger=self.log,
        )
        self.rt.on("new-message")(self._on_new_message)
        for join_ev in ("member-joined", "room:member-joined", "user-joined"):
            self.rt.on(join_ev)(self._on_member_joined)

        initial_done = threading.Event()

        @self.rt.on_ready()
        def on_ready() -> None:
            if initial_done.is_set() and not self._stop_event.is_set():
                self.log("[realtime] Reconnected — syncing missed rooms in background.")
                threading.Thread(
                    target=self._subscribe_all, kwargs={"initial": False}, daemon=True
                ).start()

        self.rt.connect()
        self._subscribe_all(initial=True)
        initial_done.set()

        if not self.config.rooms:
            threading.Thread(target=self._room_refresh_loop, daemon=True).start()

        self.log(
            f"[bot] Vasl All-in-One Bot LIVE! prefix={self.prefix!r} | "
            f"bot={self.my_name or self.my_id} | chess_limit={self.config.max_concurrent_chess} | "
            f"mod={'ON' if self.config.enable_moderation else 'OFF'}"
        )
        try:
            self.rt.run_forever()
        except KeyboardInterrupt:
            self.log("[bot] Stopping (KeyboardInterrupt)...")
        finally:
            self._stop_event.set()
            if self.reminders is not None:
                self.reminders.shutdown()
            if self.games is not None:
                self.games.shutdown_all()
            if self.channel_logger is not None:
                self.channel_logger.stop()
            if self.rt is not None:
                self.rt.close()
            self.client.close()
        return 0


def main() -> int:
    config = BotConfig.load()
    bot = VaslAllInOneBot(config)
    try:
        return bot.run()
    except VaslError as exc:
        print(f"Vasl error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
