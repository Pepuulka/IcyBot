"""Small shared helpers: payload unwrapping, JWT claims, upload parsing."""

from __future__ import annotations

import base64
import json
import mimetypes
import os
import re
import sys
from typing import Any, Dict, List, Mapping, Optional, Tuple

__all__ = [
    "data_of",
    "extract_items",
    "jwt_claims",
    "guess_mime",
    "guess_name",
    "parse_presign",
    "parse_file_id",
    "clean_params",
    "enable_utf8_console",
    "normalize_digits",
    "inject_stereo_fmtp",
]


def enable_utf8_console() -> None:
    """Make Persian error text printable on Windows (cp1252) consoles.

    Call this once at the top of an app or example; library code never touches
    ``sys.stdout`` on its own.
    """

    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):  # pragma: no cover - closed stream
                pass


_LIST_KEYS = ("items", "results", "records", "rows", "list")
_KNOWN_LIST_KEYS = (
    "songs",
    "tracks",
    "vasls",
    "users",
    "rooms",
    "messages",
    "playlists",
    "notifications",
    "comments",
    "files",
    "genres",
)


def data_of(payload: Any) -> Any:
    """Unwrap a ``{"data": ...}`` envelope, leaving anything else untouched."""

    if isinstance(payload, dict) and "data" in payload:
        inner = payload.get("data")
        if inner is not None:
            return inner
    return payload


# Persian (U+06F0..) and Arabic-Indic (U+0660..) digits users type on mobile
# keyboards. Commands and numeric arguments must accept both.
_DIGITS = {ord(char): str(index) for index, char in enumerate("۰۱۲۳۴۵۶۷۸۹")}
_DIGITS.update({ord(char): str(index) for index, char in enumerate("٠١٢٣٤٥٦٧٨٩")})


def normalize_digits(text: Any) -> str:
    """Map Persian/Arabic-Indic digits to ASCII (``".پخش ۳"`` -> ``".پخش 3"``)."""

    return str(text).translate(_DIGITS)


_OPUS_SEND_FMTP = [
    "minptime=10",
    "stereo=1",
    "sprop-stereo=1",
    "maxaveragebitrate=256000",
]
_OPUS_FMTP_APPEND = ["stereo=1", "sprop-stereo=1", "maxaveragebitrate=256000"]
_OPUS_FMTP_OWNED = {"stereo", "sprop-stereo", "maxaveragebitrate"}
_RTPMAP_OPUS = re.compile(r"^a=rtpmap:(\d+)\s+opus/", re.IGNORECASE)
_FMTP_LINE = re.compile(r"^a=fmtp:(\d+)(?:\s(.*))?$")


def inject_stereo_fmtp(sdp: str) -> str:
    """Declare stereo Opus in an SDP offer/answer before it is sent.

    Browsers size their Opus *decoder* from ``a=fmtp``: a stereo stream
    announced without ``stereo=1`` is built as mono and the music arrives
    downmixed. Existing parameters are kept; the keys this function owns are
    replaced, never duplicated. Returns the input unchanged when the SDP has
    no Opus m-line.
    """

    if not isinstance(sdp, str) or not sdp:
        return sdp
    lines = re.split(r"\r?\n", sdp)
    fmtp_index: Dict[str, int] = {}
    for line in lines:
        match = _RTPMAP_OPUS.match(line)
        if match:
            fmtp_index[match.group(1)] = -1
    if not fmtp_index:
        return sdp
    for index, line in enumerate(lines):
        match = _FMTP_LINE.match(line)
        if match and fmtp_index.get(match.group(1)) == -1:
            fmtp_index[match.group(1)] = index
    eol = "\r\n" if "\r\n" in sdp else "\n"
    out: List[str] = []
    for index, line in enumerate(lines):
        match = _RTPMAP_OPUS.match(line)
        if match and fmtp_index.get(match.group(1)) == -1:
            params = ";".join(_OPUS_SEND_FMTP)
            out.append(line)
            out.append(f"a=fmtp:{match.group(1)} {params}")
            continue
        match = _FMTP_LINE.match(line)
        if match and fmtp_index.get(match.group(1)) == index:
            kept = [
                part.strip()
                for part in (match.group(2) or "").split(";")
                if part.strip()
                and part.strip().split("=")[0].lower() not in _OPUS_FMTP_OWNED
            ]
            out.append(f"a=fmtp:{match.group(1)} " + ";".join(kept + _OPUS_FMTP_APPEND))
            continue
        out.append(line)
    return eol.join(out)


def extract_items(payload: Any, *keys: str) -> List[Any]:
    """Best-effort list extraction across the API's response shapes."""

    if isinstance(payload, list):
        return payload
    if not isinstance(payload, dict):
        return []

    wanted = tuple(keys) + _KNOWN_LIST_KEYS + _LIST_KEYS
    for key in wanted:
        value = payload.get(key)
        if isinstance(value, list):
            return value

    for wrapper in ("data", "result", "payload", "response"):
        inner = payload.get(wrapper)
        if isinstance(inner, list):
            return inner
        if isinstance(inner, dict):
            for key in wanted:
                value = inner.get(key)
                if isinstance(value, list):
                    return value
    return []


def jwt_claims(token: Optional[str]) -> Dict[str, Any]:
    """Decode a JWT payload without verifying the signature.

    Used only to read ``id``/``sid``/``exp`` for local state; never for trust.
    """

    if not token or token.count(".") < 2:
        return {}
    part = token.split(".")[1]
    padded = part + "=" * (-len(part) % 4)
    try:
        raw = base64.urlsafe_b64decode(padded.encode("ascii"))
        claims = json.loads(raw.decode("utf-8"))
    except Exception:
        return {}
    return claims if isinstance(claims, dict) else {}


# Windows resolves common extensions from the registry (mp3 -> audio/mp3),
# so the important ones are pinned here for identical behaviour everywhere.
_MIME_OVERRIDES = {
    "mp3": "audio/mpeg",
    "m4a": "audio/mp4",
    "aac": "audio/aac",
    "ogg": "audio/ogg",
    "oga": "audio/ogg",
    "opus": "audio/ogg",
    "wav": "audio/wav",
    "flac": "audio/flac",
    "mp4": "video/mp4",
    "webm": "video/webm",
    "mkv": "video/x-matroska",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "gif": "image/gif",
    "webp": "image/webp",
    "svg": "image/svg+xml",
    "pdf": "application/pdf",
    "txt": "text/plain",
    "json": "application/json",
    "zip": "application/zip",
}


def guess_mime(filename: str) -> str:
    extension = str(filename).rsplit(".", 1)[-1].lower() if "." in str(filename) else ""
    if extension in _MIME_OVERRIDES:
        return _MIME_OVERRIDES[extension]
    return mimetypes.guess_type(filename)[0] or "application/octet-stream"


def guess_name(path_or_name: str) -> str:
    return os.path.basename(str(path_or_name).replace("\\", "/")) or "upload.bin"


def clean_params(params: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    """Drop ``None`` values so query strings stay minimal."""

    if not params:
        return {}
    return {str(k): v for k, v in params.items() if v is not None}


def parse_presign(payload: Any) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """Return ``(upload_url, key, public_url)`` from a presign response.

    Handles both ``{"upload": {...}}`` and flat payloads, plus the common
    alternate spellings seen across the two API surfaces.
    """

    if not isinstance(payload, dict):
        return None, None, None
    envelope = payload.get("data") if isinstance(payload.get("data"), dict) else payload
    # The developer API answers ``{data: {upload: {url}, storage_key}}``:
    # the key sits beside ``upload``, not inside it.
    key = (
        envelope.get("storage_key")
        or envelope.get("storageKey")
        or payload.get("storage_key")
    )
    inner = envelope.get("upload") or envelope
    if isinstance(inner, dict) and isinstance(inner.get("upload"), dict):
        inner = inner["upload"]
    if not isinstance(inner, dict):
        return None, None, None
    url = inner.get("uploadUrl") or inner.get("upload_url") or inner.get("url")
    key = key or inner.get("key") or inner.get("objectKey") or inner.get("object_key")
    public = (
        inner.get("publicUrl")
        or inner.get("public_url")
        or inner.get("cdnUrl")
        or envelope.get("publicUrl")
        or envelope.get("public_url")
        or payload.get("publicUrl")
    )
    return url, key, public


def parse_file_id(payload: Any) -> Optional[str]:
    """Pull a file id out of a finalize/upload response."""

    if not isinstance(payload, dict):
        return None
    for container in (
        payload,
        payload.get("file"),
        payload.get("data"),
        payload.get("result"),
    ):
        if isinstance(container, dict):
            for key in ("id", "_id", "fileId", "file_id"):
                value = container.get(key)
                if value:
                    return str(value)
    return None
