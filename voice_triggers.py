"""Keyword-triggered voice auto-responder for Vasl All-in-One Bot."""
from __future__ import annotations

import json
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from vasl import SessionClient
from vasl.bot import Message, VaslBot
from vasl.utils import normalize_digits

VOICE_LIST_COMMANDS = {"voices", "ویسها", "ویس‌ها", "صداها"}
ADD_VOICE_COMMANDS = {"addvoice", "افزودن_ویس", "ویس_جدید"}
DEL_VOICE_COMMANDS = {"delvoice", "remvoice", "حذف_ویس"}
VOICE_TOGGLE_COMMANDS = {"voice", "ویس"}
SFX_COMMANDS = {"sfx", "صدا", "پخش_صدا", "افکت"}

_ARABIC_CHAR_MAP = str.maketrans({
    "ي": "ی",
    "ى": "ی",
    "ك": "ک",
    "ة": "ه",
    "ۀ": "ه",
    "أ": "ا",
    "إ": "ا",
    "ؤ": "و",
    "ئ": "ی",
    "\u200c": " ",  # ZWNJ -> space for cleaner phrase matching
    "\u200f": "",
    "\u200e": "",
    "ـ": "",       # Tatweel/Kashida
})

_DIACRITICS_RE = re.compile(r"[\u064b-\u065f\u0670\u06d6-\u06ed]")
_MULTI_SPACE_RE = re.compile(r"\s+")
_SAFE_ID_RE = re.compile(r"[^a-zA-Z0-9_\-\u0600-\u06ff]+")


def normalize_trigger_text(text: str) -> str:
    """Normalize Persian/Arabic/English text for reliable keyword matching."""
    cleaned = normalize_digits(str(text or ""))
    cleaned = cleaned.translate(_ARABIC_CHAR_MAP)
    cleaned = _DIACRITICS_RE.sub("", cleaned)
    cleaned = _MULTI_SPACE_RE.sub(" ", cleaned).strip().lower()
    return cleaned


def _compile_keyword_pattern(keyword: str, match_mode: str = "word") -> Optional[re.Pattern[str]]:
    norm = normalize_trigger_text(keyword)
    if not norm:
        return None

    # Build regex token-by-token:
    # - consecutive identical letters (e.g. "aa" in "faah") match 2+ repeats ("FAAH", "FAAAAH")
    # - spaces match flexible whitespace
    # - trailing alpha character matches 1+ repeats ("یا خداااا", "میکوووو", "yameteee")
    parts: List[str] = []
    i = 0
    n = len(norm)
    while i < n:
        ch = norm[i]
        j = i + 1
        while j < n and norm[j] == ch:
            j += 1
        run_len = j - i
        if ch == " ":
            parts.append(r"\s+")
        elif ch.isalpha() and run_len >= 2:
            parts.append(f"{re.escape(ch)}{{{run_len},}}")
        elif ch.isalpha() and j == n and n >= 2:
            parts.append(f"{re.escape(ch)}+")
        else:
            parts.append(re.escape(ch) * run_len)
        i = j

    escaped = "".join(parts)
    mode = (match_mode or "word").strip().lower()
    if mode == "exact":
        return re.compile(rf"^{escaped}$", re.IGNORECASE)
    if mode == "contains":
        return re.compile(escaped, re.IGNORECASE)
    # Default: Unicode word-boundary match anywhere in the message
    return re.compile(rf"(?<!\w){escaped}(?!\w)", re.IGNORECASE)


@dataclass
class VoiceTrigger:
    trigger_id: str
    filename: str
    keywords: List[str]
    match_mode: str = "word"
    patterns: List[re.Pattern[str]] = field(default_factory=list)

    def rebuild_patterns(self) -> None:
        compiled: List[re.Pattern[str]] = []
        for kw in self.keywords:
            pat = _compile_keyword_pattern(kw, self.match_mode)
            if pat is not None:
                compiled.append(pat)
        self.patterns = compiled


def _as_dict(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _extract_reply_message_id(reply_obj: Any) -> Optional[str]:
    """Return the message ID of the replied-to message, if present."""
    if isinstance(reply_obj, str):
        cleaned = reply_obj.strip()
        return cleaned or None
    if not isinstance(reply_obj, dict):
        return None
    for key in ("messageId", "_id", "id"):
        val = reply_obj.get(key)
        if val:
            cleaned = str(val).strip()
            if cleaned:
                return cleaned
    return None


def _extract_audio_info(reply_obj: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], str]:
    """Extract file dict or direct URL from a replied-to voice/audio message."""
    if not isinstance(reply_obj, dict):
        return None, ""

    for key in ("file", "audio", "voice", "media"):
        val = reply_obj.get(key)
        if isinstance(val, dict):
            return val, ""

    attachments = reply_obj.get("attachments")
    if isinstance(attachments, list):
        for item in attachments:
            if isinstance(item, dict):
                return item, ""

    for key in ("voiceUrl", "audioUrl", "fileUrl", "mediaUrl", "url", "filename", "path"):
        val = reply_obj.get(key)
        if isinstance(val, str) and val.strip():
            return None, val.strip()

    return None, ""


class VoiceTriggerManager:
    """Matches incoming chat text against keyword rules and replies with voice messages."""

    def __init__(
        self,
        client: SessionClient,
        voices_dir: Path,
        *,
        enabled: bool = True,
        cooldown_seconds: float = 10.0,
        reply_to_sender: bool = True,
        prefix: str = "$",
        record_own_fn: Optional[Callable[[str, Optional[str]], None]] = None,
        logger: Callable[..., None] = print,
    ) -> None:
        self.client = client
        self.voices_dir = Path(voices_dir)
        self.config_path = self.voices_dir / "triggers.json"
        self.enabled = bool(enabled)
        self.cooldown_seconds = max(1.0, float(cooldown_seconds))
        self.reply_to_sender = bool(reply_to_sender)
        self.prefix = prefix
        self.record_own_fn = record_own_fn
        self.log = logger

        self._lock = threading.Lock()
        self._triggers: List[VoiceTrigger] = []
        self._disabled_rooms: Set[str] = set()
        self._room_cooldowns: Dict[str, float] = {}
        self._trigger_cooldowns: Dict[Tuple[str, str], float] = {}

        self.reload()

    # -- Persistence -------------------------------------------------------

    def reload(self) -> int:
        self.voices_dir.mkdir(parents=True, exist_ok=True)
        loaded: List[VoiceTrigger] = []
        disabled: Set[str] = set()

        if self.config_path.is_file():
            try:
                raw = json.loads(self.config_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    for rid in raw.get("disabled_rooms") or []:
                        if rid:
                            disabled.add(str(rid))
                    entries = raw.get("triggers") or []
                elif isinstance(raw, list):
                    entries = raw
                else:
                    entries = []

                for entry in entries:
                    if not isinstance(entry, dict):
                        continue
                    fname = str(entry.get("file") or "").strip()
                    kws = [str(k).strip() for k in (entry.get("keywords") or []) if str(k).strip()]
                    if not fname or not kws:
                        continue
                    tid = str(entry.get("id") or Path(fname).stem).strip()
                    mode = str(entry.get("match_mode") or "word").strip().lower()
                    vt = VoiceTrigger(trigger_id=tid, filename=fname, keywords=kws, match_mode=mode)
                    vt.rebuild_patterns()
                    if vt.patterns:
                        loaded.append(vt)
            except Exception as exc:
                self.log(f"[voice] Failed to load {self.config_path}: {exc}")

        with self._lock:
            self._triggers = loaded
            self._disabled_rooms = disabled

        missing = [t.filename for t in loaded if not (self.voices_dir / t.filename).is_file()]
        if missing:
            self.log(f"[voice] Warning: missing audio file(s) in {self.voices_dir}: {missing}")
        self.log(f"[voice] Loaded {len(loaded)} voice trigger(s) from {self.voices_dir}")
        return len(loaded)

    def _save_locked(self) -> None:
        self.voices_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "disabled_rooms": sorted(self._disabled_rooms),
            "triggers": [
                {
                    "id": t.trigger_id,
                    "file": t.filename,
                    "keywords": t.keywords,
                    "match_mode": t.match_mode,
                }
                for t in self._triggers
            ],
        }
        tmp = self.config_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(self.config_path)

    # -- Matching & Sending ------------------------------------------------

    def match(self, room_id: str, raw_text: str) -> Optional[VoiceTrigger]:
        """Find the first matching voice trigger for a chat message (if enabled)."""
        if not self.enabled or not raw_text:
            return None
        # Never trigger on bot commands (e.g. $delvoice miku)
        stripped = raw_text.strip()
        if not stripped or stripped.startswith(self.prefix):
            return None

        norm = normalize_trigger_text(stripped)
        if not norm:
            return None

        with self._lock:
            if room_id in self._disabled_rooms:
                return None
            triggers = list(self._triggers)

        for trigger in triggers:
            for pattern in trigger.patterns:
                if pattern.search(norm):
                    return trigger
        return None

    def handle_text_message(self, msg: Message) -> bool:
        """Check message for a voice keyword and dispatch sending in a background thread."""
        trigger = self.match(msg.room_id, msg.content)
        if trigger is None:
            return False

        audio_path = self.voices_dir / trigger.filename
        if not audio_path.is_file():
            self.log(f"[voice] Audio file missing for trigger {trigger.trigger_id!r}: {audio_path}")
            return False

        now = time.monotonic()
        with self._lock:
            last_room = self._room_cooldowns.get(msg.room_id, 0.0)
            if now - last_room < self.cooldown_seconds:
                return False
            last_trig = self._trigger_cooldowns.get((msg.room_id, trigger.trigger_id), 0.0)
            if now - last_trig < self.cooldown_seconds:
                return False
            self._room_cooldowns[msg.room_id] = now
            self._trigger_cooldowns[(msg.room_id, trigger.trigger_id)] = now
            if len(self._trigger_cooldowns) > 1000:
                cutoff = now - 300.0
                self._trigger_cooldowns = {
                    k: v for k, v in self._trigger_cooldowns.items() if v >= cutoff
                }

        # Reply-forwarding for ALL users:
        # If the trigger message is a reply to someone else's message, attach the voice reply
        # directly to THAT original message; otherwise reply to the trigger message itself.
        target_reply_id = _extract_reply_message_id(msg.reply_to) or msg.message_id

        threading.Thread(
            target=self._send_voice_worker,
            args=(msg.room_id, audio_path, trigger.trigger_id, target_reply_id),
            name=f"voice-{trigger.trigger_id[:12]}",
            daemon=True,
        ).start()
        return True

    def _send_voice_worker(
        self,
        room_id: str,
        audio_path: Path,
        trigger_id: str,
        reply_message_id: Optional[str],
    ) -> None:
        reply_payload = (
            {"messageId": reply_message_id}
            if (self.reply_to_sender and reply_message_id)
            else None
        )
        ack = None
        try:
            ack = self.client.send_voice(
                str(audio_path),
                room_id=room_id,
                reply_to=reply_payload,
            )
        except Exception as first_exc:
            # If server rejects replyTo shape on /chat/send-voice, retry cleanly without replyTo
            if reply_payload is not None:
                try:
                    ack = self.client.send_voice(str(audio_path), room_id=room_id)
                except Exception as second_exc:
                    self.log(
                        f"[voice] send_voice failed for {trigger_id!r} in {room_id}: {second_exc}"
                    )
                    return
            else:
                self.log(
                    f"[voice] send_voice failed for {trigger_id!r} in {room_id}: {first_exc}"
                )
                return

        self.log(f"[voice] Sent {audio_path.name} (trigger={trigger_id}) in {room_id}")
        sent_id = VaslBot.message_id_from_ack(ack)
        if sent_id and self.record_own_fn is not None:
            self.record_own_fn(room_id, sent_id)

    # -- Management Commands ($voices, $addvoice, $delvoice, $voice on/off) -

    def format_list(self, room_id: str) -> str:
        with self._lock:
            triggers = list(self._triggers)
            is_off = room_id in self._disabled_rooms

        status = "🔇 خاموش در این چت" if is_off else ("🔊 روشن" if self.enabled else "🔇 خاموش (سراسری)")
        lines = [
            f"🎙️ لیست ویس‌های خودکار ({len(triggers)} مورد)",
            f"⚡ وضعیت: {status} | ⏱️ کول‌داون: {int(self.cooldown_seconds)}ث",
            "",
        ]
        if not triggers:
            lines.append("فعلاً هیچ ویس خودکاری تنظیم نشده است.")
        else:
            for idx, t in enumerate(triggers, 1):
                exists = "✅" if (self.voices_dir / t.filename).is_file() else "❌"
                kws = " ، ".join(t.keywords)
                lines.append(f"{idx}. {exists} [{t.trigger_id}] ← {kws}")

        lines.append("")
        lines.append(f"💡 افزودن ویس جدید (صاحب ربات): ریپلای روی ویس + {self.prefix}addvoice کلمه1, کلمه2")
        return "\n".join(lines)

    def set_room_enabled(self, room_id: str, enabled: bool) -> str:
        with self._lock:
            if enabled:
                self._disabled_rooms.discard(room_id)
            else:
                self._disabled_rooms.add(room_id)
            self._save_locked()
        if enabled:
            return "🔊 پاسخ‌گویی خودکار ویس در این چت روشن شد."
        return "🔇 پاسخ‌گویی خودکار ویس در این چت خاموش شد."

    def add_from_reply(self, msg: Message, raw_keywords: str) -> str:
        """Download a replied-to voice/audio message and bind it to one or more keywords."""
        reply = _as_dict(msg.reply_to)
        if not reply:
            return (
                f"⚠️ برای اضافه کردن ویس، روی یک پیام صوتی/ویس ریپلای کن و بنویس:\n"
                f"{self.prefix}addvoice کلمه1, کلمه2"
            )

        keywords = [
            k.strip()
            for k in re.split(r"[,،|]+", raw_keywords or "")
            if k.strip()
        ]
        if not keywords:
            return f"⚠️ حداقل یک کلمه بنویس! مثال:\n{self.prefix}addvoice سلام, درود"

        # If reply payload lacks full file info, try fetching around message or room history
        file_obj, raw_url = _extract_audio_info(reply)
        if not file_obj and not raw_url:
            target_mid = str(reply.get("_id") or reply.get("id") or reply.get("messageId") or "")
            if target_mid:
                try:
                    recent = self.client.room_messages(msg.room_id, limit=40)
                    for item in recent:
                        if isinstance(item, dict) and str(item.get("_id") or item.get("id") or "") == target_mid:
                            file_obj, raw_url = _extract_audio_info(item)
                            break
                except Exception:
                    pass

        url: Optional[str] = None
        ext = ".mp3"
        if file_obj:
            url = self.client.playable_url(file_obj)
            orig_name = str(file_obj.get("name") or file_obj.get("filename") or "")
            mime = str(file_obj.get("mimeType") or file_obj.get("mimetype") or "").lower()
            suffix = Path(orig_name.split("?", 1)[0]).suffix.lower()
            if suffix in {".mp3", ".ogg", ".oga", ".opus", ".wav", ".webm", ".m4a", ".aac"}:
                ext = suffix
            elif "webm" in mime:
                ext = ".webm"
            elif "ogg" in mime or "opus" in mime:
                ext = ".ogg"
            elif "wav" in mime:
                ext = ".wav"
            elif "mp4" in mime or "m4a" in mime:
                ext = ".m4a"
        elif raw_url:
            url = self.client.resolve_file_url(raw_url)
            suffix = Path(raw_url.split("?", 1)[0]).suffix.lower()
            if suffix in {".mp3", ".ogg", ".oga", ".opus", ".wav", ".webm", ".m4a", ".aac"}:
                ext = suffix

        if not url:
            return "❌ در پیام ریپلای‌شده فایل صوتی/ویس پیدا نشد."

        base_id = _SAFE_ID_RE.sub("_", normalize_trigger_text(keywords[0])).strip("_") or f"voice_{int(time.time())}"
        filename = f"{base_id}{ext}"
        dest = self.voices_dir / filename

        try:
            self.voices_dir.mkdir(parents=True, exist_ok=True)
            self.client.download(url, str(dest))
        except Exception as exc:
            return f"❌ دانلود فایل ویس ناموفق بود: {exc}"

        new_trigger = VoiceTrigger(
            trigger_id=base_id,
            filename=filename,
            keywords=keywords,
            match_mode="word",
        )
        new_trigger.rebuild_patterns()

        with self._lock:
            self._triggers = [t for t in self._triggers if t.trigger_id != base_id]
            self._triggers.append(new_trigger)
            self._save_locked()

        kws_str = " ، ".join(keywords)
        self.log(f"[voice] Added trigger {base_id!r} ({filename}) -> {keywords}")
        return f"✅ ویس «{base_id}» ذخیره و فعال شد!\n🔑 کلمات کلیدی: {kws_str}"

    def remove_trigger(self, query: str) -> str:
        target = normalize_trigger_text(query)
        if not target:
            return f"⚠️ نام یا کلمه کلیدی ویس را بنویس! مثال:\n{self.prefix}delvoice miku"

        removed: Optional[VoiceTrigger] = None
        with self._lock:
            kept: List[VoiceTrigger] = []
            for t in self._triggers:
                match_id = normalize_trigger_text(t.trigger_id) == target
                match_kw = any(normalize_trigger_text(k) == target for k in t.keywords)
                if removed is None and (match_id or match_kw):
                    removed = t
                else:
                    kept.append(t)
            if removed is not None:
                self._triggers = kept
                self._save_locked()

        if removed is None:
            return "❌ ویسی با این نام یا کلمه کلیدی پیدا نشد."

        self.log(f"[voice] Removed trigger {removed.trigger_id!r}")
        return f"🗑️ ویس «{removed.trigger_id}» از لیست حذف شد."

    def play_by_name(self, msg: Message, query: str) -> Optional[str]:
        """Play a voice/SFX trigger on demand via $sfx <name/keyword>."""
        q = normalize_trigger_text(query)
        with self._lock:
            triggers = list(self._triggers)
        if not q:
            names = " , ".join(t.trigger_id for t in triggers[:25])
            return (
                f"🔊 پخش دستی ویس و افکت میم (SFX)\n\n"
                f"📌 مثال: `{self.prefix}sfx vineboom` یا `{self.prefix}sfx rizz`\n"
                f"🎙️ صداهای موجود ({len(triggers)} مورد):\n{names}"
            )
        chosen: Optional[VoiceTrigger] = None
        for t in triggers:
            if normalize_trigger_text(t.trigger_id) == q or any(
                normalize_trigger_text(k) == q for k in t.keywords
            ):
                chosen = t
                break
        if chosen is None:
            for t in triggers:
                if q in normalize_trigger_text(t.trigger_id) or any(
                    q in normalize_trigger_text(k) for k in t.keywords
                ):
                    chosen = t
                    break
        if chosen is None:
            return f"❌ افکت یا ویسی با نام «{query}» پیدا نشد! برای لیست کامل بزن `{self.prefix}voices`."

        audio_path = self.voices_dir / chosen.filename
        if not audio_path.is_file():
            return f"❌ فایل صوتی `{chosen.filename}` روی سرور پیدا نشد."

        target_reply_id = _extract_reply_message_id(msg.reply_to) or msg.message_id
        threading.Thread(
            target=self._send_voice_worker,
            args=(msg.room_id, audio_path, chosen.trigger_id, target_reply_id),
            name=f"sfx-{chosen.trigger_id[:12]}",
            daemon=True,
        ).start()
        return None

