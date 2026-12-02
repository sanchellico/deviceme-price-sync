#!/root/deviceme-enrich/venv/bin/python3
"""Telegram session setup for DeviceMe price sync (run on wp-server)."""
from __future__ import annotations

import argparse
import asyncio
import os
from pathlib import Path

from telethon import TelegramClient
from telethon.errors import SessionPasswordNeededError

from tg_proxy import telethon_proxy

SCRIPT_DIR = Path(__file__).resolve().parent
API_ID = int(os.environ.get("TG_API_ID", "30002618"))
API_HASH = os.environ.get("TG_API_HASH", "c51c73ce98cfa1355b19ef9c0eb6bac0")
SESSION_PATH = os.environ.get(
    "TG_SESSION_PATH", str(SCRIPT_DIR / "secrets" / "telegram.session")
)


async def send_code(phone: str) -> None:
    Path(SESSION_PATH).parent.mkdir(parents=True, exist_ok=True)
    client = TelegramClient(SESSION_PATH, API_ID, API_HASH, proxy=telethon_proxy())
    await client.connect()
    await client.send_code_request(phone)
    await client.disconnect()
    print(f"Code sent to {phone}. Then run:")
    print(f"  python3 tg_auth.py sign-in --phone {phone} --code <CODE>")


async def sign_in(phone: str, code: str, password: str | None) -> None:
    client = TelegramClient(SESSION_PATH, API_ID, API_HASH, proxy=telethon_proxy())
    await client.connect()
    try:
        await client.sign_in(phone=phone, code=code)
    except SessionPasswordNeededError:
        if not password:
            raise SystemExit("2FA enabled. Pass --password")
        await client.sign_in(password=password)
    me = await client.get_me()
    await client.disconnect()
    print(f"OK: {me.first_name} (@{me.username}) session -> {SESSION_PATH}")


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_send = sub.add_parser("send-code")
    p_send.add_argument("--phone", required=True)

    p_sign = sub.add_parser("sign-in")
    p_sign.add_argument("--phone", required=True)
    p_sign.add_argument("--code", required=True)
    p_sign.add_argument("--password")

    args = parser.parse_args()
    if args.cmd == "send-code":
        asyncio.run(send_code(args.phone))
    else:
        asyncio.run(sign_in(args.phone, args.code, args.password))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
