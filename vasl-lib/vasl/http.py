"""HTTP transport shared by both API surfaces.

One ``Transport`` owns a ``requests.Session``, applies authentication (Bearer
token or HMAC-signed API key), retries safe requests with backoff, honours
``Retry-After`` and converts every non-2xx response into an SDK exception.

``Transport`` is deliberately injectable: pass ``session=`` any object with a
``request(method, url, **kwargs)`` method to test against a fake.
"""

from __future__ import annotations

import json
import time
from typing import Any, Dict, Optional
from urllib.parse import urlsplit

import requests

from .config import USER_AGENT
from .errors import APIError, TransportError, error_from_response
from .signing import canonical_query, path_with_query, sign_headers, split_key

_UNSET = object()
# PUT and DELETE are idempotent by definition: replaying an ``unlike``,
# ``edit_message`` or ``delete_message`` hits the same end state, so a 429 or
# a transient 5xx is safe to retry (POST never is).
_IDEMPOTENT = frozenset({"GET", "HEAD", "OPTIONS", "PUT", "DELETE"})
_RETRY_STATUS = frozenset({429, 500, 502, 503, 504})

__all__ = ["BearerAuth", "SignedAuth", "Transport", "put_object"]


class BearerAuth:
    """``Authorization: Bearer <token>`` — session JWT or level-1 API key."""

    def __init__(self, token: Optional[str] = None) -> None:
        self.token = token

    def apply(
        self, headers: Dict[str, str], method: str, path_query: str, body: bytes
    ) -> None:
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"


class SignedAuth:
    """Header set for level-2+ keys: key id on the wire, secret stays local."""

    def __init__(self, api_key: str) -> None:
        self.key_id, self.secret = split_key(api_key)
        if not self.secret:
            raise ValueError(
                "signed auth needs a full key of the form vsk_live_<id>_<secret>"
            )

    def apply(
        self, headers: Dict[str, str], method: str, path_query: str, body: bytes
    ) -> None:
        headers.update(sign_headers(self.key_id, self.secret, method, path_query, body))


class Transport:
    """Thin, predictable layer over ``requests``."""

    def __init__(
        self,
        base_url: str,
        *,
        auth: Any = None,
        timeout: float = 20.0,
        retries: int = 2,
        backoff: float = 0.6,
        max_retry_after: float = 30.0,
        session: Any = None,
        user_agent: str = USER_AGENT,
        require_auth: Any = None,
    ) -> None:
        self.base_url = (base_url or "").rstrip("/")
        # Signed requests cover the on-the-wire path, including the base's
        # prefix (e.g. "/api/v1/me"), not the path relative to base_url.
        self._base_path = urlsplit(self.base_url).path.rstrip("/")
        self.auth = auth
        self.timeout = timeout
        self.retries = max(0, int(retries))
        self.backoff = backoff
        self.max_retry_after = max_retry_after
        self.user_agent = user_agent
        # Optional callable run before every authenticated request so a missing
        # token fails locally instead of as a server-side 401.
        self.require_auth = require_auth
        self._session = session if session is not None else requests.Session()

    # -- lifecycle ---------------------------------------------------------

    @property
    def session(self) -> Any:
        """The underlying ``requests.Session`` (or an injected fake)."""

        return self._session

    def close(self) -> None:
        close = getattr(self._session, "close", None)
        if callable(close):
            close()

    def __enter__(self) -> "Transport":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    # -- request building --------------------------------------------------

    def _url(self, path: str) -> str:
        if path.startswith("http://") or path.startswith("https://"):
            return path
        if not path.startswith("/"):
            path = "/" + path
        return self.base_url + path

    def _wire_path(self, path_query: str) -> str:
        """The request path as the server sees it (used for signing)."""

        if path_query.startswith("http://") or path_query.startswith("https://"):
            parts = urlsplit(path_query)
            target = parts.path + (f"?{parts.query}" if parts.query else "")
            return canonical_query(target)
        return canonical_query(self._base_path + path_query)

    def _headers(
        self,
        method: str,
        path_query: str,
        body: bytes,
        extra: Optional[Dict[str, str]],
        use_auth: bool,
    ) -> Dict[str, str]:
        headers: Dict[str, str] = {
            "User-Agent": self.user_agent,
            "Accept": "application/json",
        }
        if extra:
            headers.update({k: v for k, v in extra.items() if v is not None})
        if use_auth and self.auth is not None:
            self.auth.apply(headers, method, path_query, body)
        return headers

    # -- public API --------------------------------------------------------

    def request(
        self,
        method: str,
        path: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        json_body: Any = _UNSET,
        data: Any = None,
        files: Any = None,
        headers: Optional[Dict[str, str]] = None,
        auth: bool = True,
        timeout: Optional[float] = None,
        retries: Optional[int] = None,
        stream: bool = False,
        retry_unsafe: bool = False,
    ) -> requests.Response:
        method = method.upper()
        path_query = path_with_query(path, params)
        url = self._url(path_query)
        sign_path = self._wire_path(path_query)

        body: Optional[bytes]
        if files is not None:
            # requests builds the multipart body (and its boundary header).
            body = None
        elif json_body is not _UNSET:
            body = json.dumps(
                json_body, ensure_ascii=False, separators=(",", ":")
            ).encode("utf-8")
        elif isinstance(data, (bytes, bytearray)):
            body = bytes(data)
        elif isinstance(data, str):
            body = data.encode("utf-8")
        else:
            body = data

        if auth and self.require_auth is not None:
            self.require_auth()

        attempts = (self.retries if retries is None else max(0, int(retries))) + 1
        idempotent = method in _IDEMPOTENT or retry_unsafe
        last_error: Optional[BaseException] = None
        response: Optional[requests.Response] = None

        for attempt in range(attempts):
            request_headers = self._headers(
                method, sign_path, body or b"", headers, auth
            )
            if json_body is not _UNSET and files is None:
                request_headers.setdefault("Content-Type", "application/json")
            # With files, ``body`` is None but form fields still travel in
            # ``data`` (requests builds the multipart envelope and header).
            request_data = body if files is None else data
            try:
                response = self._session.request(
                    method,
                    url,
                    data=request_data,
                    files=files,
                    headers=request_headers,
                    timeout=timeout or self.timeout,
                    stream=stream,
                    allow_redirects=True,
                )
            except requests.RequestException as exc:
                last_error = exc
                if attempt + 1 < attempts and idempotent:
                    time.sleep(self.backoff * (2**attempt))
                    continue
                raise TransportError(
                    f"{type(exc).__name__}: {exc}", status=None
                ) from exc

            status = int(getattr(response, "status_code", 0) or 0)
            if status < 400 or not idempotent or attempt + 1 >= attempts:
                break

            if status in _RETRY_STATUS:
                time.sleep(self._retry_delay(response, attempt))
                continue
            break

        if response is None:  # pragma: no cover - only if attempts == 0
            raise TransportError(str(last_error or "request failed"))

        if response.status_code >= 400:
            error = error_from_response(response)
            close = getattr(response, "close", None)
            if callable(close):
                close()
            raise error
        return response

    def _retry_delay(self, response: requests.Response, attempt: int) -> float:
        header = (getattr(response, "headers", {}) or {}).get("Retry-After")
        if header:
            try:
                delay = float(header)
            except (TypeError, ValueError):
                delay = None
            if delay is not None:
                return max(0.0, min(delay, self.max_retry_after))
        return self.backoff * (2**attempt)

    def request_json(
        self,
        method: str,
        path: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        json_body: Any = _UNSET,
        **kwargs: Any,
    ) -> Any:
        response = self.request(
            method, path, params=params, json_body=json_body, **kwargs
        )
        if response.status_code == 204 or not response.content:
            return None
        try:
            return response.json()
        except ValueError as exc:
            raise APIError(
                f"expected JSON from {method} {path}, got "
                f"{response.headers.get('Content-Type', 'unknown content type')}",
                status=response.status_code,
                text=getattr(response, "text", "")[:500],
            ) from exc

    def get(self, path: str, **kwargs: Any) -> Any:
        return self.request_json("GET", path, **kwargs)

    def post(self, path: str, **kwargs: Any) -> Any:
        return self.request_json("POST", path, **kwargs)

    def patch(self, path: str, **kwargs: Any) -> Any:
        return self.request_json("PATCH", path, **kwargs)

    def delete(self, path: str, **kwargs: Any) -> Any:
        return self.request_json("DELETE", path, **kwargs)


def put_object(
    upload_url: str,
    data: bytes,
    content_type: str,
    *,
    timeout: float = 120.0,
    session: Any = None,
) -> int:
    """PUT bytes to a presigned storage URL (no auth header — the URL carries it)."""

    owns_session = session is None
    sender = session if session is not None else requests.Session()
    try:
        try:
            response = sender.put(
                upload_url,
                data=data,
                headers={"Content-Type": content_type},
                timeout=timeout,
            )
        except requests.RequestException as exc:
            raise TransportError(f"upload failed: {type(exc).__name__}: {exc}") from exc
        status = int(getattr(response, "status_code", 0) or 0)
        if status >= 400:
            text = ""
            try:
                text = (response.text or "")[:300]
            except Exception:  # pragma: no cover - defensive
                pass
            raise APIError(
                f"storage rejected the upload (HTTP {status})"
                + (f": {text}" if text else ""),
                status=status,
            )
        return status
    finally:
        # A temporary session must not leak its connection pool.
        if owns_session:
            close = getattr(sender, "close", None)
            if callable(close):
                close()
