"""Room/channel moderation vocabulary: restrictions, durations, roles, events.

The moderation endpoints themselves live on the *session* API (the surface the
web and mobile apps use), so :class:`vasl.session.SessionClient` carries the
methods. This module holds the shared vocabulary plus offline validators, so a
bot can reject a typo before spending a request and the returned payloads are
exactly what the server expects.

Restriction keys (the ``restrictions`` object inside a room's settings or a
per-member restriction)::

    sendText, sendImage, sendVideo, sendGif, sendFile, sendAudio,
    sendSticker, sendVasl

``mutedAll`` is the switch behind the app's "mute" button: it mutes the member
completely and is what :meth:`SessionClient.mute_user` sends. The server treats
``mutedAll`` as a full mute, not as one more entry next to the per-type keys.

Durations: the API takes ``durationSec``; ``None`` means permanent. Humans and
bot commands speak ``"10m"``, ``"1h30m"`` or ``"۲ روز"``, which
:func:`duration_seconds` converts (Persian/Arabic digits included).

Roles: only ``owner`` and ``admin`` moderate a room or channel. ``owner`` is
also an admin, so :func:`is_admin_role` accepts both.
"""

from __future__ import annotations

import math
import re
from typing import Any, Dict, Iterable, Mapping, Optional, Tuple

from .utils import data_of, normalize_digits

__all__ = [
    "MUTED_ALL",
    "RESTRICTIONS",
    "ALL_RESTRICTIONS",
    "ADMIN_ROLES",
    "MEDIA_POLICIES",
    "MEDIA_KINDS",
    "MODERATION_EVENTS",
    "normalize_restrictions",
    "normalize_permissions",
    "duration_seconds",
    "normalize_media_policy",
    "normalize_media_kind",
    "role_of",
    "is_admin_role",
    "is_owner_role",
]

MUTED_ALL = "mutedAll"

# Per-content-type restrictions, exactly as the server spells them.
RESTRICTIONS: Tuple[str, ...] = (
    "sendText",
    "sendImage",
    "sendVideo",
    "sendGif",
    "sendFile",
    "sendAudio",
    "sendSticker",
    "sendVasl",
)
ALL_RESTRICTIONS: Tuple[str, ...] = (MUTED_ALL,) + RESTRICTIONS

ADMIN_ROLES: Tuple[str, ...] = ("owner", "admin")
MEDIA_POLICIES: Tuple[str, ...] = ("everyone", "admins")
MEDIA_KINDS: Tuple[str, ...] = ("camera", "screen")

#: Socket events a member receives when moderation is applied *to* them, or
#: when the room/voice session changes under them. Subscribe with
#: ``@bot.event("room-banned")`` / ``rt.add_handler("vc:kicked", ...)``.
MODERATION_EVENTS: Tuple[str, ...] = (
    "room-banned",
    "you-were-removed",
    "room-deleted",
    "vc:kicked",
    "vc:force-muted",
    "vc:media-forced-off",
)


_CANONICAL = {name.lower(): name for name in ALL_RESTRICTIONS}

# Friendly aliases (English and Persian) so command arguments read naturally.
_ALIASES: Dict[str, str] = {
    "text": "sendText",
    "message": "sendText",
    "messages": "sendText",
    "msg": "sendText",
    "متن": "sendText",
    "پیام": "sendText",
    "image": "sendImage",
    "images": "sendImage",
    "photo": "sendImage",
    "photos": "sendImage",
    "pic": "sendImage",
    "عکس": "sendImage",
    "تصویر": "sendImage",
    "video": "sendVideo",
    "videos": "sendVideo",
    "clip": "sendVideo",
    "ویدیو": "sendVideo",
    "فیلم": "sendVideo",
    "gif": "sendGif",
    "گیف": "sendGif",
    "file": "sendFile",
    "files": "sendFile",
    "document": "sendFile",
    "فایل": "sendFile",
    "audio": "sendAudio",
    "voice": "sendAudio",
    "sound": "sendAudio",
    "صدا": "sendAudio",
    "ویس": "sendAudio",
    "sticker": "sendSticker",
    "stickers": "sendSticker",
    "استیکر": "sendSticker",
    "vasl": "sendVasl",
    "وصل": "sendVasl",
    "all": MUTED_ALL,
    "mute": MUTED_ALL,
    "muted": MUTED_ALL,
    "everything": MUTED_ALL,
    "همه": MUTED_ALL,
    "میوت": MUTED_ALL,
    "سکوت": MUTED_ALL,
}

_SPLIT_RE = re.compile(r"[,;\s]+")

_UNIT_SECONDS: Dict[str, int] = {
    "s": 1,
    "sec": 1,
    "secs": 1,
    "second": 1,
    "seconds": 1,
    "ثانیه": 1,
    "m": 60,
    "min": 60,
    "mins": 60,
    "minute": 60,
    "minutes": 60,
    "دقیقه": 60,
    "h": 3600,
    "hr": 3600,
    "hrs": 3600,
    "hour": 3600,
    "hours": 3600,
    "ساعت": 3600,
    "d": 86400,
    "day": 86400,
    "days": 86400,
    "روز": 86400,
    "w": 604800,
    "week": 604800,
    "weeks": 604800,
    "هفته": 604800,
}
_PERMANENT = {
    "",
    "0",
    "permanent",
    "forever",
    "never",
    "always",
    "دائمی",
    "همیشگی",
    "ابدی",
    "نامحدود",
}
_DURATION_TOKEN = re.compile(r"(\d+(?:\.\d+)?)\s*([^\d\s]+)")
_NUMERIC_ONLY = re.compile(r"\d+(?:\.\d+)?")
_DURATION_FILLER = " ,،;+و"


def _canonical(name: str, *, strict: bool) -> str:
    lowered = str(name).strip().lower()
    if lowered in _CANONICAL:
        return _CANONICAL[lowered]
    if lowered in _ALIASES:
        return _ALIASES[lowered]
    if strict:
        raise ValueError(
            f"unknown restriction {name!r}; expected one of "
            + ", ".join(ALL_RESTRICTIONS)
            + " (or pass strict=False to forward a new server key)"
        )
    return str(name).strip()


def normalize_restrictions(
    value: Any = None, *, strict: bool = True
) -> Dict[str, bool]:
    """Return the ``restrictions`` object the API expects.

    Accepted inputs: ``None``/``False``/``""`` (nothing restricted), ``True``
    (full mute), a mapping (falsy values dropped), or an iterable/comma or
    space separated string of names and aliases (``"text, images"``,
    ``"عکس"``, ``"all"``).

    >>> normalize_restrictions(["text", "photos"])
    {'sendText': True, 'sendImage': True}
    >>> normalize_restrictions("mute")
    {'mutedAll': True}
    """

    if value is None or value is False:
        return {}
    if value is True:
        return {MUTED_ALL: True}
    if isinstance(value, str):
        names = [part for part in _SPLIT_RE.split(normalize_digits(value)) if part]
        return {_canonical(name, strict=strict): True for name in names}
    if isinstance(value, Mapping):
        result: Dict[str, bool] = {}
        for key, enabled in value.items():
            if not enabled:
                continue
            result[_canonical(str(key), strict=strict)] = True
        return result
    if isinstance(value, Iterable):
        result = {}
        for name in value:
            text = normalize_digits(str(name)).strip()
            if text:
                result[_canonical(text, strict=strict)] = True
        return result
    raise ValueError(
        f"restrictions must be a dict, list, string or bool, not {type(value).__name__}"
    )


def normalize_permissions(permissions: Any = None) -> Optional[Dict[str, bool]]:
    """Validate an admin ``permissions`` object (``None`` = server default).

    The permission keys belong to the server; this only enforces shape, so a
    permission added later keeps working. An explicit ``None`` means "let the
    server decide" and is omitted from the request body by the caller.
    """

    if permissions is None:
        return None
    if not isinstance(permissions, Mapping):
        raise ValueError(
            "permissions must be a dict of {name: bool} or None, "
            f"not {type(permissions).__name__}"
        )
    return {str(key): bool(value) for key, value in permissions.items()}


def duration_seconds(value: Any = None) -> Optional[int]:
    """Convert a human duration to ``durationSec`` (``None`` = permanent).

    Accepts ``None``/``0``/``"permanent"`` (permanent), numbers (seconds),
    numeric strings, and compound strings such as ``"90s"``, ``"10m"``,
    ``"1h30m"``, ``"2d"`` or ``"۱ ساعت و ۳۰ دقیقه"``. Raises :class:`ValueError`
    for negative values, unknown units and unparseable text, so a typo in a
    command never silently becomes a permanent mute.
    """

    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("duration must be a number or a string like '10m'")
    if isinstance(value, (int, float)):
        if not math.isfinite(value):
            raise ValueError("duration must be a finite number")
        if value < 0:
            raise ValueError("duration cannot be negative")
        return int(value) or None

    # Persian keyboards produce U+066B as the decimal separator ("۲٫۵ ساعت"),
    # which no locale-neutral float parser understands.
    text = normalize_digits(str(value)).strip().lower().replace("\u066b", ".")
    if text in _PERMANENT:
        return None
    if _NUMERIC_ONLY.fullmatch(text):
        return int(float(text)) or None

    total = 0.0
    matched = 0
    for match in _DURATION_TOKEN.finditer(text):
        amount = float(match.group(1))
        unit = match.group(2).strip(".")
        seconds = _UNIT_SECONDS.get(unit)
        if seconds is None:
            raise ValueError(
                f"unknown duration unit {unit!r}; use s, m, h, d or w "
                "(e.g. 30m, 2h, 7d)"
            )
        total += amount * seconds
        matched += 1
    leftover = _DURATION_TOKEN.sub("", text).strip(_DURATION_FILLER)
    if not matched or leftover:
        raise ValueError(
            f"cannot parse duration {value!r}; use e.g. 30m, 1h30m, 7d, or 'permanent'"
        )
    return int(round(total)) or None


def normalize_media_policy(value: Any = None) -> Optional[str]:
    """``"everyone"`` or ``"admins"`` (``None`` leaves the policy untouched)."""

    if value is None:
        return None
    text = normalize_digits(str(value)).strip().lower()
    aliases = {
        "all": "everyone",
        "any": "everyone",
        "everybody": "everyone",
        "همه": "everyone",
        "admins": "admins",
        "admin": "admins",
        "ادمین": "admins",
        "مدیر": "admins",
        "مدیران": "admins",
    }
    text = aliases.get(text, text)
    if text not in MEDIA_POLICIES:
        raise ValueError(
            f"media policy must be one of {', '.join(MEDIA_POLICIES)}, not {value!r}"
        )
    return text


def normalize_media_kind(value: Any = None) -> str:
    """``"camera"`` or ``"screen"`` for ``vc:mod-media-off``."""

    text = normalize_digits(str(value or "camera")).strip().lower()
    aliases = {
        "cam": "camera",
        "video": "camera",
        "webcam": "camera",
        "دوربین": "camera",
        "وبکم": "camera",
        "screenshare": "screen",
        "screen-share": "screen",
        "share": "screen",
        "صفحه": "screen",
        "اشتراک": "screen",
    }
    text = aliases.get(text, text)
    if text not in MEDIA_KINDS:
        raise ValueError(
            f"media kind must be one of {', '.join(MEDIA_KINDS)}, not {value!r}"
        )
    return text


_ROLE_KEYS = ("role", "roomRole", "myRole", "memberRole", "membershipRole")


def role_of(payload: Any) -> Optional[str]:
    """Lower-cased room role from a room/member payload, or ``None``."""

    data = data_of(payload)
    if not isinstance(data, dict):
        return None
    for key in _ROLE_KEYS:
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip().lower()
    for nested_key in ("member", "membership", "self"):
        nested = data.get(nested_key)
        if isinstance(nested, dict):
            for key in _ROLE_KEYS:
                value = nested.get(key)
                if isinstance(value, str) and value.strip():
                    return value.strip().lower()
    return None


def is_admin_role(role: Any) -> bool:
    """Whether ``role`` may moderate a room (owner counts as admin)."""

    return str(role or "").strip().lower() in ADMIN_ROLES


def is_owner_role(role: Any) -> bool:
    return str(role or "").strip().lower() == "owner"
