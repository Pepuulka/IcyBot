"""Upload a file: presign → PUT to storage → finalize.

The media pipeline is throttled (~one finalize every three minutes); a 429
means the object reached storage but has no file record yet.

    export VASL_TOKEN="eyJ..."
    python examples/03_upload.py ./photo.jpg
"""

from __future__ import annotations

import os
import sys

from vasl import RateLimitError, SessionClient, VaslError
from vasl.utils import enable_utf8_console


def main() -> int:
    enable_utf8_console()
    if len(sys.argv) < 2:
        print("usage: python examples/03_upload.py <file>", file=sys.stderr)
        return 2

    token = os.environ.get("VASL_TOKEN")
    if not token:
        print(
            "VASL_TOKEN is not set (see examples/02_session_and_music.py).",
            file=sys.stderr,
        )
        return 1

    client = SessionClient(token)
    try:
        result = client.upload(sys.argv[1])
    except RateLimitError as exc:
        print(
            f"upload throttled, try again in {exc.retry_after or 180:.0f}s",
            file=sys.stderr,
        )
        return 1
    except VaslError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print("file id   :", result.file_id)
    print("public url:", result.public_url)
    print("size      :", result.size, "bytes")

    if result.file_id:
        try:
            print("share link:", client.share_link(result.file_id))
        except VaslError as exc:
            print("share link unavailable:", exc, file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
