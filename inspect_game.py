"""Fetch and display the raw game state for one message ID; read-only."""
from __future__ import annotations

import json
import os
import sys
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
    if len(sys.argv) < 2 or not sys.argv[1].strip():
        print("Usage: python inspect_game.py GAME_MESSAGE_ID")
        return 2
    client = SessionClient(token)
    try:
        state = client.game(sys.argv[1].strip())
        text = json.dumps(state, ensure_ascii=False, indent=2, default=str)
        print(text)
        Path("last_game_state.json").write_text(text, encoding="utf-8")
        print("\nSaved raw response to last_game_state.json")
    except Exception as exc:
        print(f"Could not fetch game: {type(exc).__name__}: {exc}")
        return 1
    finally:
        client.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
