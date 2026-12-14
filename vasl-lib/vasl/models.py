"""Small shared result objects used by both API surfaces."""

from __future__ import annotations

from typing import Any, Dict, Optional

__all__ = ["UploadResult"]


class UploadResult:
    """Result of a full presign → PUT → finalize upload cycle."""

    def __init__(
        self,
        *,
        file_id: Optional[str],
        public_url: Optional[str],
        key: Optional[str],
        content_type: str,
        size: int,
        presign: Any = None,
        finalize: Any = None,
    ) -> None:
        self.file_id = file_id
        self.public_url = public_url
        self.key = key
        self.content_type = content_type
        self.size = size
        self.presign = presign
        self.finalize = finalize

    @property
    def id(self) -> Optional[str]:
        return self.file_id

    def to_dict(self) -> Dict[str, Any]:
        return {
            "file_id": self.file_id,
            "public_url": self.public_url,
            "key": self.key,
            "content_type": self.content_type,
            "size": self.size,
        }

    def __repr__(self) -> str:  # pragma: no cover - cosmetic
        return (
            f"UploadResult(file_id={self.file_id!r}, "
            f"public_url={self.public_url!r}, size={self.size})"
        )
