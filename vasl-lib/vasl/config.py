"""Hosts, endpoints and environment overrides.

Every value can be overridden at import time with an environment variable, so a
mirror host or a staging deployment needs no code changes.
"""

from __future__ import annotations

import os
from pathlib import Path

__version__ = "0.2.0"


def _env(name: str, default: str) -> str:
    return (os.environ.get(name) or default).rstrip("/")


#: Shared backend origin (web app). The mobile app mirror is api.vasl.social.
API_ORIGIN = _env("VASL_API_ORIGIN", "https://api2.vasl.social")

#: Official developer API (API keys, `vsk_...`). Gateway sits at host level.
#: The docs publish ``https://vasl.club/api/v1``, but that host is not serving
#: (expired certificate, checked 2026-11-26); the shared origin works today.
#: Override with ``VASL_DEV_BASE`` to follow the documented host.
DEV_API_BASE = _env("VASL_DEV_BASE", API_ORIGIN + "/api/v1")

#: Internal API used by the web/mobile apps (session JWT).
SESSION_API_BASE = _env("VASL_SESSION_BASE", API_ORIGIN + "/api")

#: Cap proof-of-work captcha endpoints (no "/" suffix, paths are appended).
CAPTCHA_BASE = _env("VASL_CAPTCHA_BASE", SESSION_API_BASE + "/captcha")

#: Socket.IO (engine.io v4) endpoint used for chat and voice signalling.
REALTIME_URL = _env("VASL_WS_URL", "https://ws.vasl.social")

#: Object storage CDN that serves uploaded files.
CDN_BASE = _env("VASL_CDN_BASE", "https://cdn.v-storage.cloud")

USER_AGENT = f"vasl-sdk/{__version__} (+https://vasl.social/developers)"

#: Where the CLI stores a session token (0600).
CREDENTIALS_PATH = Path(
    os.environ.get("VASL_CREDENTIALS")
    or (Path.home() / ".config" / "vasl" / "credentials.json")
)

__all__ = [
    "__version__",
    "API_ORIGIN",
    "DEV_API_BASE",
    "SESSION_API_BASE",
    "CAPTCHA_BASE",
    "REALTIME_URL",
    "CDN_BASE",
    "USER_AGENT",
    "CREDENTIALS_PATH",
]
