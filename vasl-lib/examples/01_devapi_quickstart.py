"""Official developer API (/api/v1) — read-only quickstart.

Create a key in the app: Settings → Account → Developer
(or https://vasl.social/developers). Level 1 keys use bearer auth; level 2+
keys must be signed.

    export VASL_API_KEY="vsk_live_..._..."
    python examples/01_devapi_quickstart.py
"""

from __future__ import annotations

import os

from vasl import DevClient, PermissionDeniedError, RateLimitError, VaslError
from vasl.utils import enable_utf8_console


def main() -> int:
    enable_utf8_console()
    api = DevClient(os.environ.get("VASL_API_KEY"), signed=False)

    try:
        me = api.me()
        print(f"level={me.get('level')} scopes={me.get('scopes')}")
        print("limits:", api.limits())

        print("\ngenres:", [g.get("name") for g in api.music.genres()][:5])

        # Searches need at least one "anchor" filter (artist/album/genre/tags/
        # uploader/uploaded_after/uploaded_before); a bare keyword is rejected
        # with 400 query_needs_anchor.
        tracks = api.search.tracks(artist="Mohammad Reza Shajarian", limit=3)
        for track in tracks:
            title = (track.get("audioMetadata") or {}).get("title") or track.get("name")
            print("-", title)

        print(
            "\npublic rooms:", [r.get("name") for r in api.chat.rooms(public=True)][:5]
        )
    except PermissionDeniedError as exc:
        print("key is missing a scope:", exc.code, exc.message)
        return 1
    except RateLimitError as exc:
        print(f"slow down, retry after {exc.retry_after}s")
        return 1
    except VaslError as exc:
        print("API error:", exc)
        if exc.request_id:
            print("quote this request_id to support:", exc.request_id)
        if not os.environ.get("VASL_API_KEY"):
            print("\nSet VASL_API_KEY to a vsk_... key first (see the docstring).")
        return 1
    finally:
        api.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
