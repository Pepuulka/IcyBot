"""Helpers shared by the session client and its domain mixins."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from ..uploads import read_source
from ..utils import data_of


def _put_upload(
    transport: Any,
    path: str,
    field: str,
    source: Any,
    *,
    filename: Optional[str] = None,
    mime_type: Optional[str] = None,
    timeout: float = 90,
) -> Any:
    """PUT one image in its own multipart field (profile/room pictures).

    Deliberately separate from the chat media helper: these routes take a
    fixed field name and no message metadata.
    """

    data, name, detected = read_source(source, filename)
    response = transport.request(
        "PUT",
        path,
        files={field: (name, data, mime_type or detected)},
        timeout=timeout,
    )
    return data_of(response.json())


def _read_blob(response: Any) -> bytes:
    """Read a streaming blob response and always close it."""

    try:
        return b"".join(chunk for chunk in response.iter_content(65536) if chunk)
    finally:
        close = getattr(response, "close", None)
        if callable(close):
            close()


def _form_fields(fields: Any) -> Dict[str, str]:
    """Turn a multipart form body into the string values requests expects."""

    result: Dict[str, str] = {}
    for key, value in (fields or {}).items():
        if value is None or value is False:
            continue
        if isinstance(value, bool):
            result[key] = "true"
        elif isinstance(value, (dict, list)):
            result[key] = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        else:
            result[key] = str(value)
    return result


def _ids(values: Any) -> List[str]:
    """Normalise one id or an iterable of ids into a de-duplicated list."""

    if isinstance(values, (str, bytes)):
        values = [values]
    cleaned = [str(value).strip() for value in (values or []) if str(value).strip()]
    return list(dict.fromkeys(cleaned))
