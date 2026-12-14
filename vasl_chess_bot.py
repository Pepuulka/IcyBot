"""Vasl chess bot: plays only chess invitations created by this account.

The bot never accepts invitations. It watches the configured room, identifies
an invitation whose challenger is the signed-in account, waits for the other
player to accept, then plays only when Vasl reports that it is this account's
turn. Use only in games where the opponent knows an engine is playing.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any, Optional

import chess
import chess.engine
from dotenv import load_dotenv
from vasl import Realtime, SessionClient

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

TOKEN = os.getenv("VASL_TOKEN", "").strip()
ROOM_ID = os.getenv("VASL_ROOM_ID", "").strip()
STOCKFISH_PATH = os.getenv(
    "STOCKFISH_PATH", str(ROOT / "stockfish" / "stockfish.exe")
).strip()
ENGINE_THREADS = max(1, int(os.getenv("ENGINE_THREADS", "4")))
ENGINE_HASH_MB = max(16, int(os.getenv("ENGINE_HASH_MB", "512")))
MOVE_TIME = max(0.1, float(os.getenv("MOVE_TIME_SECONDS", "1.5")))
POLL_SECONDS = max(0.75, float(os.getenv("POLL_SECONDS", "1.5")))

client: Optional[SessionClient] = None
my_id = ""
seen_invites: set[str] = set()
worker_lock = threading.Lock()
running_games: set[str] = set()


def as_dict(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def unwrap_message(payload: Any) -> dict:
    """Find the message object in common Socket.IO/API envelope shapes."""
    if not isinstance(payload, dict):
        return {}
    candidates = [payload]
    for key in ("data", "message", "item", "payload"):
        value = payload.get(key)
        if isinstance(value, dict):
            candidates.append(value)
    for item in candidates:
        if item.get("messageType") == "game" or isinstance(item.get("game"), dict):
            return item
    return payload


def extract_game(response: Any) -> dict:
    """Normalize game() responses that may wrap the game in data/game."""
    current = response
    for _ in range(5):
        if not isinstance(current, dict):
            return {}
        if isinstance(current.get("game"), dict):
            return current["game"]
        if any(k in current for k in ("status", "turnUserId", "state", "challenger")):
            return current
        next_value = current.get("data")
        if not isinstance(next_value, dict):
            break
        current = next_value
    return as_dict(current)


def extract_message_id(message: dict) -> str:
    for key in ("_id", "id", "messageId"):
        value = message.get(key)
        if value:
            return str(value)
    return ""


def extract_fen(game: dict) -> str:
    state = as_dict(game.get("state"))
    for obj in (state, game):
        fen = obj.get("fen")
        if isinstance(fen, str) and fen.strip():
            return fen.strip()
    return ""


def is_our_invite(payload: Any) -> tuple[str, dict]:
    message = unwrap_message(payload)
    game = as_dict(message.get("game"))
    if not game:
        return "", {}
    if str(message.get("messageType", "game")).lower() != "game":
        return "", {}
    if str(game.get("gameType", "")).lower() != "chess":
        return "", {}
    if str(message.get("roomId") or message.get("room_id") or "") != ROOM_ID:
        return "", {}
    challenger = as_dict(game.get("challenger"))
    creator_id = str(challenger.get("userId") or challenger.get("id") or "")
    if creator_id != my_id:
        return "", {}
    message_id = extract_message_id(message)
    if not message_id:
        return "", {}
    return message_id, game


def start_game_worker(message_id: str) -> None:
    with worker_lock:
        if message_id in running_games:
            return
        running_games.add(message_id)
    thread = threading.Thread(
        target=play_game, args=(message_id,), name=f"chess-{message_id}", daemon=True
    )
    thread.start()


def play_game(message_id: str) -> None:
    print(f"\n[game] Your invitation detected: {message_id}")
    print("[game] Waiting for the opponent to accept. The bot will not accept invites.")
    engine = None
    try:
        engine = chess.engine.SimpleEngine.popen_uci(STOCKFISH_PATH)
        engine.configure({"Threads": ENGINE_THREADS, "Hash": ENGINE_HASH_MB})
        last_sent_fen = ""
        active_seen = False

        while True:
            try:
                raw = client.game(message_id)  # type: ignore[union-attr]
                game = extract_game(raw)
                status = str(game.get("status", "")).lower()
                opponent = as_dict(game.get("opponent"))
                opponent_id = str(opponent.get("userId") or opponent.get("id") or "")
                if status in {"finished", "completed", "ended", "cancelled", "canceled"}:
                    print(f"[game] Game ended (status={status}).")
                    return
                if status != "active" or not opponent_id:
                    time.sleep(POLL_SECONDS)
                    continue

                if not active_seen:
                    active_seen = True
                    print("[game] Opponent accepted. Monitoring turns.")

                turn_user_id = str(game.get("turnUserId") or "")
                if turn_user_id != my_id:
                    time.sleep(POLL_SECONDS)
                    continue

                fen = extract_fen(game)
                if not fen:
                    print("[game] Active game has no FEN in response; waiting.")
                    time.sleep(POLL_SECONDS)
                    continue
                if fen == last_sent_fen:
                    time.sleep(POLL_SECONDS)
                    continue

                board = chess.Board(fen)
                if not board.is_valid():
                    print("[game] Invalid board position received; refusing to move.")
                    time.sleep(POLL_SECONDS)
                    continue
                if board.is_game_over(claim_draw=True):
                    print("[game] Board is already finished.")
                    time.sleep(POLL_SECONDS)
                    continue

                result = engine.play(board, chess.engine.Limit(time=MOVE_TIME))
                move = result.move
                if move not in board.legal_moves:
                    print("[game] Engine returned an illegal move; refusing to send.")
                    time.sleep(POLL_SECONDS)
                    continue

                move_payload = {
                    "from": chess.square_name(move.from_square),
                    "to": chess.square_name(move.to_square),
                }
                if move.promotion:
                    move_payload["promotion"] = chess.piece_symbol(move.promotion)

                print(f"[move] {board.san(move)} ({move_payload['from']}-{move_payload['to']})")
                ack = client.game_move(message_id, move_payload)  # type: ignore[union-attr]
                if isinstance(ack, dict) and ack.get("ok") is False:
                    print(f"[move] Vasl rejected move: {ack}")
                else:
                    last_sent_fen = fen
                    print("[move] Sent.")
            except Exception as exc:
                print(f"[game] Temporary error: {type(exc).__name__}: {exc}")
                time.sleep(max(2.0, POLL_SECONDS))
    finally:
        if engine is not None:
            try:
                engine.quit()
            except Exception:
                pass
        with worker_lock:
            running_games.discard(message_id)


def main() -> int:
    global client, my_id
    if not TOKEN or not ROOM_ID:
        print("Set VASL_TOKEN and VASL_ROOM_ID in .env.")
        return 2
    if not Path(STOCKFISH_PATH).is_file():
        print("Stockfish executable not found:")
        print(STOCKFISH_PATH)
        print("Run install_stockfish.bat, then start this bot again.")
        return 2

    client = SessionClient(TOKEN)
    me = client.me()
    my_id = str(client.user_id or me.get("id") or me.get("userId") or "")
    if not my_id:
        print("Could not determine the signed-in Vasl account ID.")
        return 2

    print("Signed in. Account ID:", my_id)
    print("Monitoring only room:", ROOM_ID)
    print("Rule: only chess invites created by this account are monitored.")
    print("Transparency: use only when the opponent knows an engine is playing.")
    print("Engine:", STOCKFISH_PATH)

    rt = Realtime(token_provider=lambda: client.token, logger=print)

    @rt.on("new-message")
    def on_message(payload: Any) -> None:
        message_id, game = is_our_invite(payload)
        if not message_id:
            return
        if message_id in seen_invites:
            return
        seen_invites.add(message_id)
        print(f"[invite] Own chess invitation found: {message_id} (status={game.get('status')})")
        start_game_worker(message_id)

    try:
        rt.connect()
        ack = rt.subscribe(ROOM_ID)
        print("[realtime] Subscribed to room.")
        # Subscription ACK may include recent messages; inspect those too.
        if isinstance(ack, dict):
            containers = [ack, ack.get("data")]
            for container in containers:
                if isinstance(container, dict):
                    for key in ("messages", "items"):
                        items = container.get(key)
                        if isinstance(items, list):
                            for item in items:
                                message_id, game = is_our_invite(item)
                                if message_id and message_id not in seen_invites:
                                    seen_invites.add(message_id)
                                    print(f"[invite] Own chess invitation found in room history: {message_id}")
                                    start_game_worker(message_id)
        print("[ready] Create your own chess invitation in Vasl. Do not accept other people's invites.")
        rt.run_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    except Exception as exc:
        print(f"Vasl connection error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    finally:
        rt.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
