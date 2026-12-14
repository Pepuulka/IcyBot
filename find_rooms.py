"""List all Vasl rooms, groups, channels & PVs of the bot account."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from vasl import SessionClient
from vasl.utils import enable_utf8_console

load_dotenv(Path(__file__).resolve().parent / ".env")


def main() -> int:
    enable_utf8_console()
    token = os.getenv("VASL_TOKEN", "").strip()
    if not token:
        print("Set VASL_TOKEN in .env first.")
        return 2
    client = SessionClient(token)
    try:
        rooms = client.my_rooms()
        for idx, room in enumerate(rooms, 1):
            print(f"{idx:2d}. {room.get('name') or '(PV / unnamed)'}")
            print(f"    roomId: {room.get('roomId') or room.get('id') or room.get('_id')}")
            print(f"    type  : {room.get('roomType') or room.get('type') or 'unknown'}")
    finally:
        client.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
