#!/root/deviceme-enrich/venv/bin/python3
"""Telegram session setup for DeviceMe price sync (run on wp-server)."""
from __future__ import annotations

import argparse
import asyncio
import json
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


def _login_meta_path() -> Path:
    return Path(f"{SESSION_PATH}.login.json")


def _save_login_meta(phone: str, phone_code_hash: str) -> None:
    _login_meta_path().write_text(
        json.dumps({"phone": phone, "phone_code_hash": phone_code_hash}, ensure_ascii=False),
        encoding="utf-8",
    )


def _load_login_meta(phone: str) -> str:
    path = _login_meta_path()
    if not path.exists():
        raise SystemExit(
            "No pending login. Run send-code first (phone_code_hash not saved)."
        )
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("phone") != phone:
        raise SystemExit("Phone mismatch. Run send-code again for this number.")
    h = data.get("phone_code_hash") or ""
    if not h:
        raise SystemExit("Empty phone_code_hash. Run send-code again.")
    return h


async def send_code(phone: str) -> None:
    Path(SESSION_PATH).parent.mkdir(parents=True, exist_ok=True)
    client = TelegramClient(SESSION_PATH, API_ID, API_HASH, proxy=telethon_proxy())
    await client.connect()
    # force_sms after first app-only attempts; user may not see in-app code.
    try:
        sent = await client.send_code_request(phone, force_sms=True)
    except TypeError:
        sent = await client.send_code_request(phone)
    _save_login_meta(phone, sent.phone_code_hash)
    await client.disconnect()
    print(f"Code sent to {phone}. Then run:")
    print(f"  python3 tg_auth.py sign-in --phone {phone} --code <CODE>")


async def sign_in(phone: str, code: str, password: str | None) -> None:
    client = TelegramClient(SESSION_PATH, API_ID, API_HASH, proxy=telethon_proxy())
    await client.connect()
    phone_code_hash = _load_login_meta(phone)
    try:
        await client.sign_in(phone=phone, code=code, phone_code_hash=phone_code_hash)
    except SessionPasswordNeededError:
        if not password:
            raise SystemExit("2FA enabled. Pass --password")
        await client.sign_in(password=password)
    me = await client.get_me()
    await client.disconnect()
    meta = _login_meta_path()
    if meta.exists():
        meta.unlink()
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
