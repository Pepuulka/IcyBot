"""Exception hierarchy and HTTP error mapping.

The developer API returns one error envelope:

    {"error": {"code": "...", "message": "...", "message_fa": "...",
               "doc_url": "...", "request_id": "req_..."}}

The internal session API returns either that shape or a flatter
``{"error": "CODE", "message": "..."}``. Both are normalised here.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Optional


class VaslError(Exception):
    """Base class for every error raised by this SDK."""

    def __init__(
        self,
        message: str,
        *,
        status: Optional[int] = None,
        code: Optional[str] = None,
        payload: Any = None,
        request_id: Optional[str] = None,
        doc_url: Optional[str] = None,
        retry_after: Optional[float] = None,
        text: Optional[str] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code
        self.payload = payload
        self.request_id = request_id
        self.doc_url = doc_url
        self.retry_after = retry_after
        self.text = text

    def __str__(self) -> str:
        bits = [self.message]
        if self.status:
            meta = f"(HTTP {self.status}"
            if self.code:
                meta += f", {self.code}"
            bits.append(meta + ")")
        if self.request_id:
            bits.append(f"[request_id={self.request_id}]")
        return " ".join(bits)


class TransportError(VaslError):
    """Network failure: DNS, TLS, timeout, connection reset."""


class HTTPError(VaslError):
    """Non-2xx response that the API did not describe with an error code."""


class APIError(HTTPError):
    """The API answered with a structured error."""


class AuthenticationError(APIError):
    """Missing, invalid, revoked or expired credentials."""


class SessionExpiredError(AuthenticationError):
    """Session JWT is not accepted (log in again)."""


class SignatureError(AuthenticationError):
    """HMAC signature / timestamp / nonce rejected on a signed request."""


class PermissionDeniedError(APIError):
    """Key level or scope does not allow this operation."""


class NotFoundError(APIError):
    """Resource does not exist or is hidden from this caller."""


class ValidationError(APIError):
    """Bad parameters: missing anchor, offset too deep, invalid value."""


class ConflictError(APIError):
    """Request conflicts with current state (duplicate, already member, ...)."""


class UploadTooLargeError(APIError):
    """File exceeds the level's upload limit."""


class RateLimitError(APIError):
    """Rate limit hit; ``retry_after`` holds the server's hint in seconds."""


class ServerError(APIError):
    """5xx from the API."""


class CaptchaError(VaslError, RuntimeError):
    """Cap proof-of-work challenge could not be fetched, solved or redeemed.

    Also a ``RuntimeError`` so code written before this class existed (which
    caught ``RuntimeError`` around :func:`vasl.solve_captcha`) keeps working.
    """


class RealtimeUnavailableError(VaslError):
    """python-socketio is not installed."""


_SIGNATURE_CODES = ("signature", "nonce", "timestamp")
_ESCAPED_UNICODE = re.compile(r"\\u([0-9a-fA-F]{4})")


def _decode_escaped(text: Any) -> Any:
    """Undo double-escaped ``\\uXXXX`` text some error messages arrive with.

    Escapes that form a UTF-16 surrogate pair (``\\ud83d\\ude00``) are joined
    into the real character instead of leaving two lone surrogates behind.
    """

    if not isinstance(text, str) or "\\u" not in text:
        return text
    try:
        decoded = _ESCAPED_UNICODE.sub(lambda m: chr(int(m.group(1), 16)), text)
    except (ValueError, OverflowError):  # pragma: no cover - defensive
        return text
    if any(0xD800 <= ord(char) <= 0xDFFF for char in decoded):
        try:
            return decoded.encode("utf-16", "surrogatepass").decode("utf-16")
        except UnicodeDecodeError:  # an unpaired surrogate: keep it printable
            return decoded.encode("utf-16", "surrogatepass").decode("utf-16", "replace")
    return decoded


_SESSION_CODES = (
    "INVALID_SESSION",
    "invalid_session",
    "INVALID_TOKEN",
    "invalid_token",
    "session_token_not_accepted",
)


def _pick(mapping: Dict[str, Any], *keys: str) -> Any:
    for key in keys:
        value = mapping.get(key)
        if value not in (None, ""):
            return value
    return None


def error_from_response(response: Any) -> HTTPError:
    """Build the most specific exception from a ``requests`` response."""

    status = int(getattr(response, "status_code", 0) or 0)
    text = ""
    payload: Any = None
    try:
        text = response.text or ""
    except Exception:  # pragma: no cover - defensive
        text = ""
    try:
        payload = response.json()
    except Exception:
        payload = None

    info: Dict[str, Any] = {}
    if isinstance(payload, dict):
        raw = payload.get("error")
        if isinstance(raw, dict):
            info = raw
        elif isinstance(raw, str):
            info = {"code": raw, "message": payload.get("message")}
        else:
            info = payload
    elif isinstance(payload, list):
        info = {}

    code = _pick(info, "code", "errorCode")
    if isinstance(code, str):
        code = code.strip() or None
    elif code is not None:
        code = str(code)

    message = _decode_escaped(_pick(info, "message", "error_description", "detail"))
    message_fa = _decode_escaped(_pick(info, "message_fa", "messageFa"))
    request_id = _pick(info, "request_id", "requestId")
    doc_url = _pick(info, "doc_url", "docUrl")

    retry_after: Optional[float] = None
    header = getattr(response, "headers", {}) or {}
    for key in ("Retry-After", "retry-after", "X-RateLimit-Reset-After"):
        if header.get(key):
            try:
                retry_after = float(header[key])
            except (TypeError, ValueError):
                retry_after = None
            break
    if retry_after is None:
        raw_retry = info.get("retry_after") if isinstance(info, dict) else None
        if raw_retry is not None:
            try:
                retry_after = float(raw_retry)
            except (TypeError, ValueError):
                retry_after = None

    if not message:
        message = f"HTTP {status}" + (f": {text[:200]}" if text else "")

    full = str(message)
    if message_fa:
        full = f"{full} | {message_fa}"

    kwargs = dict(
        status=status,
        code=code,
        payload=payload,
        request_id=request_id,
        doc_url=doc_url,
        retry_after=retry_after,
        text=text,
    )

    lowered = (code or "").lower()
    if code in _SESSION_CODES or "session" in lowered and "token" in lowered:
        return SessionExpiredError(full, **kwargs)
    if lowered.startswith(_SIGNATURE_CODES) or code in (
        "invalid_signature",
        "signature_mismatch",
    ):
        return SignatureError(full, **kwargs)
    if status == 401:
        return AuthenticationError(full, **kwargs)
    if status == 403:
        return PermissionDeniedError(full, **kwargs)
    if status == 404:
        return NotFoundError(full, **kwargs)
    if status == 409:
        return ConflictError(full, **kwargs)
    if status == 413:
        return UploadTooLargeError(full, **kwargs)
    if status == 429:
        return RateLimitError(full, **kwargs)
    if status == 400 or status == 422:
        return ValidationError(full, **kwargs)
    if status >= 500:
        return ServerError(full, **kwargs)
    if code:
        return APIError(full, **kwargs)
    return HTTPError(full, **kwargs)


__all__ = [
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
    "ConflictError",
    "UploadTooLargeError",
    "RateLimitError",
    "ServerError",
    "CaptchaError",
    "RealtimeUnavailableError",
    "error_from_response",
]
