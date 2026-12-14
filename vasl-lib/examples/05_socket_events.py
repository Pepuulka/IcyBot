"""Manual realtime usage: subscribe to rooms and print live events.

pip install "vasl-sdk[realtime]"
export VASL_TOKEN="eyJ..."
export VASL_ROOMS="room_id"        # optional
python examples/05_socket_events.py
"""

from __future__ import annotations

import os
import sys

from vasl import Realtime, SessionClient, VaslError
from vasl.utils import enable_utf8_console


def main() -> int:
    enable_utf8_console()
    token = os.environ.get("VASL_TOKEN")
    if not token:
        print(
            "VASL_TOKEN is not set (see examples/02_session_and_music.py).",
            file=sys.stderr,
        )
        return 1

    rooms = [
        r.strip() for r in os.environ.get("VASL_ROOMS", "").split(",") if r.strip()
    ]

    client = SessionClient(token)
    print("connected as", client.user_id)

    rt = Realtime(token, logger=print)

    @rt.on("new-message")
    def on_message(message):
        print(f"[{message.get('roomId')}] {message.get('content')}")

    @rt.on("typing")
    def on_typing(payload):
        print("typing:", payload.get("roomId"))

    @rt.on("vc:participant-joined")
    def on_voice_join(payload):
        print("voice join:", payload)

    @rt.on_ready()
    def ready():
        print("socket connected")

    try:
        rt.connect()
        for room_id in rooms:
            print(room_id, "→", rt.subscribe(room_id))
        print("subscribed rooms:", rt.rooms or "(none — listening only)")
        rt.run_forever()
    except KeyboardInterrupt:
        print("closing")
    except VaslError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    finally:
        rt.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
