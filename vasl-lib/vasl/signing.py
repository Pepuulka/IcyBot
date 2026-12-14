"""HMAC request signing for the developer API (level 2 and above).

Signed canonical string (six lines, no trailing newline)::

    v1
    <METHOD>
    <path?canonical-query>
    <unix timestamp as text>
    <nonce>
    <sha256 hex of the exact request body bytes>

``HMAC-SHA256(secret, base)`` is sent as ``X-Vasl-Signature: v1=<hex>``; the
secret itself never travels. Only the key id goes on the wire in
``X-Vasl-Key``.

Query canonicalisation is the most common source of ``signature_mismatch``:
every pair is percent-decoded, sorted by name and then value, re-encoded as
RFC 3986 (nothing left unescaped), and ``?`` is omitted entirely when there
are no parameters. The path is normalised the same way ``requests`` puts it on
the wire (non-ASCII and spaces percent-encoded, existing escapes upper-cased)
so the signed string always matches the request the server receives.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import time
import urllib.parse
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

__all__ = [
    "canonical_query",
    "build_query",
    "path_with_query",
    "normalize_path",
    "quote_segment",
    "split_key",
    "sign_headers",
    "canonical_string",
]

_ABSOLUTE_PREFIXES = ("http://", "https://")
# ``requests`` keeps these characters verbatim in a path. ``/`` is added only
# when joining whole segments — never when quoting a single dynamic value.
# Matches requests' ``requote_uri`` safe set for a path segment (note that
# ``/`` is deliberately absent: encoded slashes must stay inside a segment).
_SEGMENT_SAFE = "!$&'()*+,;=:@[]~-._"


def _encode(value: str) -> str:
    return urllib.parse.quote(str(value), safe="")


def quote_segment(value: Any) -> str:
    """Percent-encode one dynamic path segment.

    ``AC/DC`` becomes ``AC%2FDC`` and ``محمد`` becomes its UTF-8 escapes, which
    is exactly what the server routes on and what the signature must cover.
    """

    return urllib.parse.quote(str(value), safe="")


def _quote_path(path: str) -> str:
    """Normalise every segment of ``path`` the way ``requests`` sends it."""

    return "/".join(
        urllib.parse.quote(urllib.parse.unquote(segment), safe=_SEGMENT_SAFE)
        for segment in str(path).split("/")
    )


def _canonical_pairs(query: str) -> str:
    pairs: List[Tuple[str, str]] = []
    for chunk in str(query).split("&"):
        if not chunk:
            continue
        key, _, value = chunk.partition("=")
        pairs.append((urllib.parse.unquote(key), urllib.parse.unquote(value)))
    pairs.sort()
    return "&".join(f"{_encode(k)}={_encode(v)}" for k, v in pairs)


def normalize_path(path: str) -> str:
    """Return the path exactly as it appears on the wire.

    Non-ASCII text and spaces are percent-encoded, existing escapes are
    normalised, and encoded slashes (``%2F``) stay inside their segment.
    """

    return _quote_path(str(path))


def build_query(params: Optional[Mapping[str, Any]] = None) -> str:
    """Serialise parameters into a canonical query string (no leading ``?``).

    ``None`` values are dropped, booleans become ``true``/``false``, and a
    list/tuple becomes repeated pairs (``tags=a&tags=b``).
    """

    if not params:
        return ""
    pairs: List[Tuple[str, str]] = []
    for key, value in params.items():
        if value is None:
            continue
        values: Iterable[Any]
        if isinstance(value, (list, tuple, set)):
            values = value
        else:
            values = (value,)
        for item in values:
            if item is None:
                continue
            if isinstance(item, bool):
                text = "true" if item else "false"
            else:
                text = str(item)
            pairs.append((str(key), text))
    pairs.sort()
    return "&".join(f"{_encode(k)}={_encode(v)}" for k, v in pairs)


def canonical_query(path_with_query: str) -> str:
    """Return ``path?query`` in the exact form the server signs."""

    raw = str(path_with_query)
    if raw.startswith(_ABSOLUTE_PREFIXES):
        parts = urllib.parse.urlsplit(raw)
        normalized = _quote_path(parts.path or "/")
        query = _canonical_pairs(parts.query)
        return urllib.parse.urlunsplit(
            (parts.scheme, parts.netloc, normalized, query, "")
        )
    path, _, query = raw.partition("?")
    normalized = _quote_path(path)
    encoded = _canonical_pairs(query)
    return f"{normalized}?{encoded}" if encoded else normalized


def path_with_query(path: str, params: Optional[Mapping[str, Any]] = None) -> str:
    """Join a path and parameters into a canonical ``path?query`` string.

    Absolute ``http(s)://`` URLs are preserved: only their path and query are
    canonicalised, never prefixed with ``/``.
    """

    text = str(path)
    if text.startswith(_ABSOLUTE_PREFIXES):
        parts = urllib.parse.urlsplit(text)
        base_path = parts.path or "/"
        query = build_query(params)
        merged = "&".join(part for part in (parts.query, query) if part)
        target = f"{base_path}?{merged}" if merged else base_path
        return urllib.parse.urlunsplit(
            (parts.scheme, parts.netloc, "", "", "")
        ) + canonical_query(target)
    if not text.startswith("/"):
        text = "/" + text
    existing_path, _, existing_query = text.partition("?")
    query = build_query(params)
    if existing_query and query:
        query = existing_query + "&" + query
    elif existing_query:
        query = existing_query
    return canonical_query(f"{existing_path}?{query}" if query else existing_path)


def split_key(full_key: str) -> Tuple[str, str]:
    """``vsk_live_<id>_<secret>`` -> ``(vsk_live_<id>, secret)``.

    ``vsk_`` keys split on their third underscore so a secret containing ``_``
    stays intact; a key without a secret part returns ``(key, "")``. Other
    shapes keep the historical "split at the last underscore" behaviour.
    """

    key = (full_key or "").strip()
    if key.startswith("vsk_"):
        parts = key.split("_", 3)
        if len(parts) < 4 or not parts[3]:
            return key, ""
        return "_".join(parts[:3]), parts[3]
    if "_" not in key:
        return key, ""
    key_id, _, secret = key.rpartition("_")
    return key_id, secret


def canonical_string(
    method: str,
    path_query: str,
    body: bytes,
    timestamp: str,
    nonce: str,
) -> str:
    body_hash = hashlib.sha256(body or b"").hexdigest()
    return "\n".join(
        [
            "v1",
            method.upper(),
            canonical_query(path_query),
            str(timestamp),
            nonce,
            body_hash,
        ]
    )


def sign_headers(
    key_id: str,
    secret: str,
    method: str,
    path_query: str,
    body: bytes = b"",
    *,
    timestamp: Optional[int] = None,
    nonce: Optional[str] = None,
) -> Dict[str, str]:
    """Return the four ``X-Vasl-*`` headers for one signed request.

    ``timestamp``/``nonce`` are injectable so signatures are reproducible in
    tests; in normal use a fresh nonce is generated for every attempt.
    """

    ts = str(int(time.time()) if timestamp is None else int(timestamp))
    if nonce is None:
        nonce = urllib.parse.quote(
            __import__("base64").urlsafe_b64encode(os.urandom(12)).decode().rstrip("="),
            safe="",
        )
    base = canonical_string(method, path_query, body, ts, nonce)
    signature = hmac.new(
        (secret or "").encode("utf-8"), base.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    return {
        "X-Vasl-Key": key_id,
        "X-Vasl-Timestamp": ts,
        "X-Vasl-Nonce": nonce,
        "X-Vasl-Signature": "v1=" + signature,
    }
