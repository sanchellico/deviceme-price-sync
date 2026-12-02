#!/usr/bin/env python3
"""Inspect Mac channel post and Air 15 M4/M5 price keys."""
from __future__ import annotations

import sys
from pathlib import Path

SCRIPT_DIR = Path("/root/deviceme-enrich")
sys.path.insert(0, str(SCRIPT_DIR))

from channel_posts import DEST_ID, MSG_MAC
from channel_sync_common import fetch_channel_message_text, load_bot_token, get_wp_products
from sync_other_prices import mac_price_key, parse_category_post


def main() -> None:
    token = load_bot_token()
    text = fetch_channel_message_text(token, DEST_ID, MSG_MAC)
    print("=== MSG_MAC", MSG_MAC, "DEST", DEST_ID, "len", len(text or ""))
    print(text or "(empty)")

    print("\n=== parsed mac catalog (air*) ===")
    rows = parse_category_post(text or "", "mac")
    for row in rows:
        key = row.get("match_key") or ""
        if "air" in key:
            print(key, "->", row.get("price"), "|", row.get("name"), "|", row.get("source_line"))

    print("\n=== WP Mac products with Air ===")
    products = get_wp_products("wp_products_mac.php")
    for p in products:
        name = p.get("name") or ""
        low = name.lower()
        if "air" in low:
            print(p.get("id"), p.get("price"), mac_price_key(name), "|", name)


if __name__ == "__main__":
    main()
