"""Read-only Vasl realtime probe. It does not accept invites or make moves."""
from __future__ import annotations
import json
import os
import sys
from pathlib import Path

from vasl import Realtime, SessionClient, VaslError


def load_env() -> None:
    path = Path('.env')
    if not path.exists():
        return
    for raw in path.read_text(encoding='utf-8-sig').splitlines():
        line = raw.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def main() -> int:
    load_env()
    token = os.getenv('VASL_TOKEN', '').strip()
    room_id = os.getenv('VASL_ROOM_ID', '').strip()
    if not token or not room_id:
        print('Set VASL_TOKEN and VASL_ROOM_ID in .env first.')
        return 2
    client = SessionClient(token)
    me = client.me()
    my_id = str(client.user_id or me.get('id') or me.get('userId') or '')
    print('Signed in. Account ID:', my_id or '(not exposed by SDK)')
    print('Monitoring room:', room_id)
    print('READ-ONLY MODE: no invite acceptance and no chess moves will be sent.')
    rt = Realtime(token_provider=lambda: client.token, logger=print)

    @rt.on('new-message')
    def on_message(message):
        print('\n--- NEW MESSAGE EVENT (raw data) ---')
        try:
            print(json.dumps(message, ensure_ascii=False, indent=2, default=str))
        except Exception:
            print(repr(message))
        print('-----------------------------------')
        print('If this is the chess invite YOU created, save its message ID for inspect_game.bat.')

    @rt.on_ready()
    def ready():
        print('Realtime connected; subscribing to room...')

    try:
        rt.connect()
        print('Subscription result:', rt.subscribe(room_id))
        print('Listening. Press Ctrl+C to stop.')
        rt.run_forever()
    except KeyboardInterrupt:
        print('\nStopped.')
    except Exception as exc:
        print(f'Vasl connection error: {type(exc).__name__}: {exc}', file=sys.stderr)
        return 1
    finally:
        rt.close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
