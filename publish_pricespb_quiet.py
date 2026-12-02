#!/usr/bin/env python3
"""
Inject PriceSpb prices into DeviceMe iPhone channel post (msg 118), or strip if stale.

Merge rules:
- same model/SIM key: lower retail price wins (PriceSpb can undercut AMT/TOP/BIGBAG)
- keys only carried by PriceSpb yesterday but missing today → line removed
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import sys

sys.path.insert(0, os.path.dirname(__file__) or ".")

from telethon.errors import MessageNotModifiedError

import pricespb_common as spb
from channel_posts import DEST_ID, MSG_IPHONE_18
from pricespb_channel_merge import merge_spb_into_channel
from telethon import TelegramClient
from tg_proxy import telethon_proxy

API_ID = 30002618
API_HASH = "c51c73ce98cfa1355b19ef9c0eb6bac0"
SESSION = spb.SESSION_PATH

log = logging.getLogger("publish_spb")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

TG_LIMIT = 4096


def strip_spb_section(text: str) -> str:
    """Remove legacy «PriceSpb (СПб)» header block (pre-merge format)."""
    if not text:
        return ""
    lines = text.splitlines()
    out: list[str] = []
    in_spb = False
    for ln in lines:
        plain = re.sub(r"[*`]", "", (ln or "").strip())
        if plain.lower().startswith("pricespb") or plain.startswith("PriceSpb"):
            in_spb = True
            continue
        if in_spb:
            if plain.startswith("▬") or not plain:
                continue
            if re.match(r"^iPhone\s+\d", plain, re.I) or plain.startswith("**iPhone"):
                in_spb = False
                out.append(ln)
            continue
        out.append(ln)
    while out and not out[0].strip():
        out.pop(0)
    return "\n".join(out).strip()


async def main() -> int:
    os.environ.setdefault("TG_PROXY", "socks5://127.0.0.1:9050")
    text, stale = await spb.fetch_latest_pricespb_post()
    client = TelegramClient(SESSION, API_ID, API_HASH, proxy=telethon_proxy())
    await client.connect()
    try:
        msg = await client.get_messages(DEST_ID, ids=MSG_IPHONE_18)
        if not msg:
            log.error("MSG %s missing", MSG_IPHONE_18)
            return 0
        base = msg.text or ""
        body = strip_spb_section(base)

        if text is None:
            log.warning("PriceSpb channel unavailable — leave channel post unchanged")
            return 0

        if stale:
            log.info("PriceSpb stale — revert SPB overlay on msg %s", MSG_IPHONE_18)
            from pricespb_channel_merge import save_spb_channel_state

            save_spb_channel_state(set())
            combined = body
        else:
            cat = spb.parse_pricespb_pricelist(text)
            if not cat:
                log.warning("PriceSpb: nothing parsed — skip")
                return 0
            combined, nkeys = merge_spb_into_channel(body, text)
            log.info("PriceSpb merged: %d keys, %d rows parsed", len(nkeys), len(cat))

        if len(combined) > TG_LIMIT:
            combined = combined[: TG_LIMIT - 3] + "..."

        try:
            await client.edit_message(DEST_ID, MSG_IPHONE_18, combined)
            log.info("Edited msg %s (%d chars, stale=%s)", MSG_IPHONE_18, len(combined), stale)
        except MessageNotModifiedError:
            log.info("Msg %s unchanged", MSG_IPHONE_18)
        return 0
    finally:
        await client.disconnect()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))