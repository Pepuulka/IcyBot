"""Buffered, rate-limit-safe CMD-to-Vasl channel logger."""
from __future__ import annotations

import queue
import re
import threading
import time
from typing import List, Optional
from urllib.parse import unquote, urlsplit

from vasl import SessionClient


def parse_room_reference(raw: str) -> str:
    """Extract a Vasl room ID (room_...) or slug from a URL, @handle, or raw string."""
    value = str(raw or "").strip()
    if not value:
        return ""

    if value.startswith(("http://", "https://")):
        parts = urlsplit(value)
        candidate = parts.fragment or parts.path
        candidate = unquote(candidate).strip()
        candidate = re.sub(r"^!?/", "", candidate)
        candidate = candidate.split("?", 1)[0].strip("/")
        segments = [seg for seg in candidate.split("/") if seg]
        if not segments:
            return ""
        for idx, seg in enumerate(segments):
            if seg.lower() in {"chat", "room", "rooms", "channel", "c"} and idx + 1 < len(segments):
                return segments[idx + 1].lstrip("@").strip()
        return segments[-1].lstrip("@").strip()

    return value.lstrip("@").strip("/").strip()


class ChannelLogger:
    """Mirrors console logs to a Vasl channel/room in safe batches (anti-spam)."""

    MAX_MESSAGE_CHARS = 3400
    MIN_SEND_INTERVAL = 2.5

    def __init__(
        self,
        client: SessionClient,
        raw_target: str,
        *,
        enabled: bool = True,
        flush_seconds: float = 4.0,
    ) -> None:
        self.client = client
        self.raw_target = raw_target.strip()
        self.enabled = bool(enabled and self.raw_target)
        self.flush_seconds = max(2.0, float(flush_seconds))

        self.room_id: Optional[str] = None
        self._queue: "queue.Queue[str]" = queue.Queue(maxsize=500)
        self._stop_event = threading.Event()
        self._send_lock = threading.Lock()
        self._last_send_at = 0.0
        self._thread: Optional[threading.Thread] = None

    def _console(self, text: str) -> None:
        print(text, flush=True)

    def start(self) -> Optional[str]:
        """Resolve the configured LOG_CHANNEL URL/slug/ID and start the flusher thread."""
        if not self.enabled:
            return None

        ref = parse_room_reference(self.raw_target)
        if not ref:
            self._console(f"[log-channel] Invalid LOG_CHANNEL value: {self.raw_target!r}")
            self.enabled = False
            return None

        try:
            resolved = ref if ref.startswith("room_") else self.client.resolve_room(ref)
        except Exception as exc:
            self._console(f"[log-channel] Could not resolve {ref!r}: {exc}")
            resolved = None

        if not resolved:
            self._console(
                f"[log-channel] Could not resolve LOG_CHANNEL={self.raw_target!r} to a room ID. "
                "Make sure the channel exists and the bot account is a member/admin."
            )
            self.enabled = False
            return None

        self.room_id = str(resolved)
        try:
            self.client.join_room(self.room_id)
        except Exception:
            pass

        self._thread = threading.Thread(
            target=self._flush_loop, name="log-channel-flusher", daemon=True
        )
        self._thread.start()
        return self.room_id

    def emit(self, formatted_line: str) -> None:
        """Print to CMD immediately and enqueue for the Vasl log channel."""
        self._console(formatted_line)
        if not self.enabled or not self.room_id:
            return
        try:
            self._queue.put_nowait(formatted_line)
        except queue.Full:
            try:
                self._queue.get_nowait()
                self._queue.put_nowait(formatted_line)
            except Exception:
                pass

    def _drain_lines(self) -> List[str]:
        lines: List[str] = []
        while True:
            try:
                lines.append(self._queue.get_nowait())
            except queue.Empty:
                break
        return lines

    def _send_batch(self, lines: List[str], *, force: bool = False) -> None:
        if not lines or not self.room_id:
            return

        chunks: List[str] = []
        buf: List[str] = []
        buf_len = 0
        for line in lines:
            piece = line if len(line) <= 1000 else line[:997] + "..."
            add_len = len(piece) + (1 if buf else 0)
            if buf and buf_len + add_len > self.MAX_MESSAGE_CHARS:
                chunks.append("\n".join(buf))
                buf = [piece]
                buf_len = len(piece)
            else:
                buf.append(piece)
                buf_len += add_len
        if buf:
            chunks.append("\n".join(buf))

        with self._send_lock:
            for chunk in chunks:
                if not force:
                    wait = self._last_send_at + self.MIN_SEND_INTERVAL - time.monotonic()
                    if wait > 0:
                        time.sleep(wait)
                try:
                    self.client.send_message(self.room_id, f"📋 LOG\n{chunk}")
                    self._last_send_at = time.monotonic()
                except Exception as exc:
                    self._console(f"[log-channel] Failed to post logs: {exc}")
                    break

    def _flush_loop(self) -> None:
        while not self._stop_event.wait(self.flush_seconds):
            lines = self._drain_lines()
            if lines:
                self._send_batch(lines, force=False)

    def flush_now(self) -> None:
        if not self.enabled or not self.room_id:
            return
        lines = self._drain_lines()
        if lines:
            self._send_batch(lines, force=True)

    def stop(self) -> None:
        self._stop_event.set()
        self.flush_now()
