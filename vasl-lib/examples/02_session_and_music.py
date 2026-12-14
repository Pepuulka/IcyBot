"""Session API — profile, music search and file download.

Use a session token copied from the browser:
DevTools → Application → Local Storage → https://vasl.social →
key ``vasl_jwt_token``.

    export VASL_TOKEN="eyJhbGciOi..."
    python examples/02_session_and_music.py "Ye Roozi"
"""

from __future__ import annotations

import os
import sys

from vasl import SessionClient, VaslError
from vasl.utils import enable_utf8_console


def main() -> int:
    enable_utf8_console()
    token = os.environ.get("VASL_TOKEN")
    if not token:
        print(
            "VASL_TOKEN is not set.\n"
            "Copy it from the browser (DevTools → Application → Local Storage →\n"
            "https://vasl.social → vasl_jwt_token) or run: vasl login --user NAME",
            file=sys.stderr,
        )
        return 1

    query = sys.argv[1] if len(sys.argv) > 1 else None
    client = SessionClient(token)

    try:
        profile = client.me()
        print(f"logged in as {profile.get('displayName')} (id={client.user_id})")

        songs = client.music_search(query, limit=5)
        for index, song in enumerate(songs, 1):
            meta = song.get("audioMetadata") or {}
            print(
                f"{index}. {meta.get('title') or song.get('name')} — "
                f"{meta.get('artist', '')}"
            )

        if songs:
            url = client.playable_url(songs[0])
            print("\nfirst result URL:", url)
            if url:
                path = client.download(url, "downloads/first_result.mp3")
                print("saved to", path)

        print("\nfeed sample:")
        for item in client.feed()[:3]:
            print("-", item.get("title") or item.get("name") or item.get("_id"))
    except VaslError as exc:
        print(f"error: {exc}", file=sys.stderr)
        if exc.code:
            print(f"code: {exc.code}", file=sys.stderr)
        return 1
    finally:
        client.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
