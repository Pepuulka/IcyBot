"""Command-line helper: ``python -m vasl`` / ``vasl``.

Commands::

    vasl login --user NAME            # captcha solved automatically; token saved
    vasl me                           # profile of the saved session
    vasl search "محمد رضا شجریان"      # music store search
    vasl rooms --public               # list chat rooms
    vasl send ROOM_ID "hello"
    vasl devapi health                # developer API checks (needs vsk_ key)

The token is stored in ``~/.config/vasl/credentials.json`` (mode 0600). Pass
``--token`` or set ``VASL_TOKEN`` / ``VASL_API_KEY`` to bypass the file.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
from typing import Any, Dict, List, Optional

from .config import CREDENTIALS_PATH, DEV_API_BASE
from .devapi import DevClient
from .errors import ConflictError, VaslError
from .session import SessionClient
from .utils import enable_utf8_console

__all__ = ["main"]


def _print(payload: Any) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))


# -- credential storage ----------------------------------------------------


def load_credentials() -> Dict[str, Any]:
    try:
        raw = CREDENTIALS_PATH.read_text(encoding="utf-8")
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_credentials(data: Dict[str, Any]) -> None:
    """Write the token file atomically with ``0600`` from the very first byte.

    ``write_text`` would create the temp file with the process umask (often
    0644) and only tighten it afterwards, leaving a readable-by-others window
    that contains a session token.
    """

    CREDENTIALS_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = CREDENTIALS_PATH.with_suffix(".tmp")
    payload = json.dumps(data, ensure_ascii=False, indent=1)
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    tmp.replace(CREDENTIALS_PATH)
    try:
        os.chmod(CREDENTIALS_PATH, 0o600)
    except OSError:  # pragma: no cover - Windows without chmod support
        pass


def resolve_token(args: argparse.Namespace) -> Optional[str]:
    return (
        getattr(args, "token", None)
        or os.environ.get("VASL_TOKEN")
        or load_credentials().get("token")
    )


def _client(args: argparse.Namespace) -> SessionClient:
    token = resolve_token(args)
    client = SessionClient(token=token)
    if not client.token:
        raise SystemExit(
            "no session token: run `vasl login --user NAME` or pass --token"
        )
    return client


# -- commands --------------------------------------------------------------


def cmd_login(args: argparse.Namespace) -> int:
    password = args.password or getpass.getpass(
        f"password for {args.user} (not stored): "
    )
    client = SessionClient()
    payload = client.login(args.user, password)
    saved = load_credentials()
    saved.update(
        {
            "token": client.token,
            "display_name": args.user,
            "user_id": client.user_id,
        }
    )
    save_credentials(saved)
    print(f"[+] logged in as {args.user} (user_id={client.user_id})")
    print(f"    token saved to {CREDENTIALS_PATH}")
    if args.verbose:
        _print(payload)
    return 0


def cmd_me(args: argparse.Namespace) -> int:
    _print(_client(args).me())
    return 0


def cmd_search(args: argparse.Namespace) -> int:
    results = _client(args).music_search(args.query, limit=args.limit)
    for index, song in enumerate(results, 1):
        title = (song.get("audioMetadata") or {}).get("title") or song.get("name")
        artist = (song.get("audioMetadata") or {}).get("artist") or song.get("artist")
        print(f"{index:2d}. {title}" + (f" — {artist}" if artist else ""))
    if not results:
        print("no results")
    return 0


def cmd_rooms(args: argparse.Namespace) -> int:
    client = _client(args)
    rooms = client.public_rooms() if args.public else client.my_rooms()
    for room in rooms:
        print(
            f"{room.get('_id') or room.get('id') or room.get('roomId')}\t"
            f"{room.get('name') or room.get('title') or ''}"
        )
    if not rooms:
        print("no rooms")
    return 0


def ensure_room_membership(client: Any, room_id: str) -> None:
    """Join before sending; an existing membership is not an error."""

    try:
        client.join_room(room_id)
    except ConflictError:
        return
    except VaslError as exc:
        text = str(exc).lower()
        if "member" in text or "عضو" in str(exc):
            return
        raise


def cmd_send(args: argparse.Namespace) -> int:
    # REST send is not part of the documented session API; use the socket.
    from .realtime import Realtime

    client = _client(args)
    # The socket only receives room events for rooms the account is in.
    ensure_room_membership(client, args.room)
    socket = Realtime(client.token or "", send_gap=0, logger=print)
    socket.connect()
    try:
        ack = socket.send_message(args.room, args.text)
        _print(ack)
    finally:
        socket.close()
    return 0


def cmd_devapi(args: argparse.Namespace) -> int:
    key = args.key or os.environ.get("VASL_API_KEY")
    client = DevClient(key, signed=args.signed, base_url=args.host or DEV_API_BASE)
    try:
        if args.what == "health":
            _print(client.health())
        elif args.what == "limits":
            _print(client.limits())
        else:
            _print(client.me())
    finally:
        client.close()
    return 0


# -- parser ----------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vasl", description="Vasl (vasl.social) SDK command line"
    )
    parser.add_argument("--token", help="session JWT (defaults to saved token)")
    sub = parser.add_subparsers(dest="command", required=True)

    login = sub.add_parser("login", help="log in and save a session token")
    login.add_argument("--user", required=True, help="display name")
    login.add_argument("--password", help="password (prompted when omitted)")
    login.add_argument("--verbose", action="store_true")
    login.set_defaults(func=cmd_login)

    me = sub.add_parser("me", help="show the current profile")
    me.set_defaults(func=cmd_me)

    search = sub.add_parser("search", help="search the music store")
    search.add_argument("query")
    search.add_argument("--limit", type=int, default=8)
    search.set_defaults(func=cmd_search)

    rooms = sub.add_parser("rooms", help="list chat rooms")
    rooms.add_argument("--public", action="store_true", help="public rooms only")
    rooms.set_defaults(func=cmd_rooms)

    send = sub.add_parser("send", help="send a chat message over the socket")
    send.add_argument("room")
    send.add_argument("text")
    send.set_defaults(func=cmd_send)

    devapi = sub.add_parser("devapi", help="developer API checks")
    devapi.add_argument(
        "what", nargs="?", default="me", choices=["me", "limits", "health"]
    )
    devapi.add_argument("--key", help="vsk_... API key (or VASL_API_KEY)")
    devapi.add_argument(
        "--signed", action="store_true", help="use HMAC signing (level 2+)"
    )
    devapi.add_argument("--host", help="override the API base")
    devapi.set_defaults(func=cmd_devapi)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    enable_utf8_console()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except VaslError as exc:
        print(f"error: {exc}", file=sys.stderr)
        if exc.code:
            print(f"code: {exc.code}", file=sys.stderr)
        if exc.request_id:
            print(f"request_id: {exc.request_id}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
