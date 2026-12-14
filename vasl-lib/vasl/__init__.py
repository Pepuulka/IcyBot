"""Python SDK for vasl.social.

Two API surfaces, one package:

* :class:`DevClient` — the official developer API (``/api/v1``) with
  ``vsk_...`` keys, scopes, HMAC-signed requests and stable error codes.
* :class:`SessionClient` — the internal API the web/mobile apps use, driven by
  a session JWT; this is what bot accounts use together with
  :class:`Realtime`.

Quick start::

    from vasl import DevClient, SessionClient, VaslBot

    api = DevClient("vsk_live_xxx_secret")
    api.search.tracks(artist="Shajarian", limit=5)

    me = SessionClient(token="eyJ...").me()

    bot = VaslBot(display_name="my_bot", password="...")
    bot.command("ping", lambda ctx: ctx.reply("pong"))
    bot.run()
"""

from .bot import Command, Context, Message, VaslBot
from .captcha import solve_captcha
from .config import (
    API_ORIGIN,
    CAPTCHA_BASE,
    CDN_BASE,
    DEV_API_BASE,
    REALTIME_URL,
    SESSION_API_BASE,
    __version__,
)
from .devapi import DevClient
from .errors import (
    APIError,
    AuthenticationError,
    CaptchaError,
    ConflictError,
    HTTPError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitError,
    RealtimeUnavailableError,
    ServerError,
    SessionExpiredError,
    SignatureError,
    TransportError,
    UploadTooLargeError,
    ValidationError,
    VaslError,
)
from .models import UploadResult
from .moderation import (
    ADMIN_ROLES,
    ALL_RESTRICTIONS,
    MEDIA_KINDS,
    MEDIA_POLICIES,
    MODERATION_EVENTS,
    MUTED_ALL,
    RESTRICTIONS,
    duration_seconds,
    is_admin_role,
    is_owner_role,
    normalize_media_kind,
    normalize_media_policy,
    normalize_permissions,
    normalize_restrictions,
    role_of,
)
from .realtime import Realtime
from .session import SessionClient
from .signing import canonical_query, sign_headers

__all__ = [
    "__version__",
    # endpoints
    "API_ORIGIN",
    "DEV_API_BASE",
    "SESSION_API_BASE",
    "CAPTCHA_BASE",
    "REALTIME_URL",
    "CDN_BASE",
    # clients
    "DevClient",
    "SessionClient",
    "Realtime",
    "VaslBot",
    "UploadResult",
    # bot helpers
    "Message",
    "Context",
    "Command",
    # moderation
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
    # utilities
    "solve_captcha",
    "canonical_query",
    "sign_headers",
    # errors
    "VaslError",
    "TransportError",
    "HTTPError",
    "APIError",
    "AuthenticationError",
    "SessionExpiredError",
    "SignatureError",
    "PermissionDeniedError",
    "NotFoundError",
    "ValidationError",
    "CaptchaError",
    "ConflictError",
    "UploadTooLargeError",
    "RateLimitError",
    "ServerError",
    "RealtimeUnavailableError",
]
