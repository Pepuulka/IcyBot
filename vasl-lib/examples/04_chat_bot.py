"""A small chat bot.

Credentials — either a session token or display name + password (the captcha
is solved automatically):

    export VASL_TOKEN="eyJ..."
    # or
    export VASL_USER="my_bot"
    export VASL_PASS="..."
    export VASL_ROOMS="room_id_1,room_id_2"   # empty = all rooms

    python examples/04_chat_bot.py
"""

from __future__ import annotations

import os
import sys
import time

from vasl import VaslBot, VaslError
from vasl.utils import enable_utf8_console


def main() -> int:
    enable_utf8_console()
    token = os.environ.get("VASL_TOKEN")
    user = os.environ.get("VASL_USER")
    password = os.environ.get("VASL_PASS")
    if not token and not (user and password):
        print(
            "No credentials: set VASL_TOKEN, or VASL_USER + VASL_PASS.\n"
            "See examples/02_session_and_music.py for where the token lives.",
            file=sys.stderr,
        )
        return 1

    rooms = [
        r.strip() for r in os.environ.get("VASL_ROOMS", "").split(",") if r.strip()
    ]
    bot = VaslBot(
        token=token,
        display_name=user,
        password=password,
        rooms=rooms,
        prefix=".",
        logger=print,
    )

    @bot.command("ping", description="health check")
    def ping(ctx):
        ctx.reply("pong 🏓")

    @bot.command("echo")
    def echo(ctx):
        ctx.reply(" ".join(ctx.args) or "(nothing to echo)")

    @bot.command("time")
    def clock(ctx):
        ctx.reply("🕒 " + time.strftime("%Y-%m-%d %H:%M:%S"))

    @bot.command("help", aliases=("h",))
    def help_command(ctx):
        lines = [
            f"{bot.prefix}{name} — {cmd.description}"
            for name, cmd in sorted(bot.commands.items())
        ]
        ctx.reply("\n".join(lines))

    try:
        bot.run()
    except KeyboardInterrupt:
        print("\nbye")
    except VaslError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    finally:
        bot.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
