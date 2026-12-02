#!/usr/bin/env python3
"""Rebuild MSG_IPHONE_18: Duo + iPhone 18/Pro/Pro Max from TOP+AMT (+ PriceSpb merge after)."""
from __future__ import annotations

import asyncio
import logging
import os
import re
import sys

sys.path.insert(0, "/root/price_bot")

from telethon.errors import MessageNotModifiedError
from tg_client import make_client
from channel_posts import DEST_ID, MSG_IPHONE_18
from merge_iphone import (
    parse_duo_lines,
    parse_top_iphone18_lines,
    parse_amt_iphone18_lines,
    merge_and_format,
)
from publish_pricespb_quiet import strip_spb_section

API_ID = 30002618
API_HASH = "c51c73ce98cfa1355b19ef9c0eb6bac0"
TOP_PRICE_ID = -1001880830141
AMT_ID = -1002495379884
TG_LIMIT = 4096

log = logging.getLogger("publish_iphone18")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")


def _tag(rows, source):
    return [(d, k, p, source) for d, k, p in rows]


def _looks_like_duo(text: str) -> bool:
    return bool(re.search(r"\b(?:iPhone\s+)?Duo\b|iPhone\s+DUO", text or "", re.I))


async def _fetch_top_iphone18(client) -> str:
    async for msg in client.iter_messages(TOP_PRICE_ID, limit=120):
        t = msg.text or ""
        if _looks_like_duo(t) and re.search(r"iPhone\s+18", t, re.I):
            log.info("TOP iPhone 18+Duo: msg %s", msg.id)
            return t
        if re.search(r"—\s*iPhone\s+18", t, re.I):
            log.info("TOP iPhone 18: msg %s", msg.id)
            return t
    return ""


async def _fetch_amt_iphone18(client) -> str:
    async for msg in client.iter_messages(AMT_ID, limit=150):
        t = msg.text or ""
        if re.match(r"^📱?\s*iPhone\s+18\b", t.strip(), re.I) or (
            "📱iPhone 18" in t[:40]
        ):
            log.info("AMT iPhone 18: msg %s", msg.id)
            return t
    return ""


async def build_iphone18_body(client) -> str:
    tp = await _fetch_top_iphone18(client)
    amt = await _fetch_amt_iphone18(client)
    duo_items = []
    duo_items.extend(_tag(parse_duo_lines(tp, "top"), "top"))
    duo_items.extend(_tag(parse_duo_lines(amt, "amt"), "amt"))

    body_items = []
    body_items.extend(_tag(parse_top_iphone18_lines(tp), "top"))
    body_items.extend(_tag(parse_amt_iphone18_lines(amt), "amt"))

    blocks = []
    if duo_items:
        blocks.append(
            merge_and_format(duo_items, "iPhone Duo", bold=False, min_price=True)
        )
    if body_items:
        blocks.append(
            merge_and_format(body_items, "iPhone 18", bold=False, min_price=True)
        )
    return "\n\n".join(b for b in blocks if b.strip())


async def main() -> int:
    os.environ.setdefault("TG_PROXY", "socks5://127.0.0.1:9050")
    client = make_client("/root/price_bot/price_updater_session", API_ID, API_HASH)
    await client.connect()
    try:
        body = await build_iphone18_body(client)
        if not body.strip():
            log.error("Empty iPhone 18 body — abort")
            return 1
        if len(body) > TG_LIMIT:
            body = body[: TG_LIMIT - 3] + "..."
        try:
            await client.edit_message(DEST_ID, MSG_IPHONE_18, body)
            log.info("Edited msg %s (%d chars)", MSG_IPHONE_18, len(body))
        except MessageNotModifiedError:
            log.info("Msg %s unchanged", MSG_IPHONE_18)
        return 0
    finally:
        await client.disconnect()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))