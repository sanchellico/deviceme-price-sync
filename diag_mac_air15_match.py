#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, "/root/deviceme-enrich")

from channel_posts import DEST_ID, MSG_MAC
from channel_sync_common import (
    build_price_updates,
    fetch_channel_message_text,
    get_wp_products,
    load_bot_token,
    merge_by_key,
)
from sync_other_prices import mac_price_key, parse_category_post


def main() -> None:
    token = load_bot_token()
    text = fetch_channel_message_text(token, DEST_ID, MSG_MAC)
    catalog = merge_by_key(parse_category_post(text, "mac"))

    print("=== channel air15 (after merge lowest) ===")
    for k, v in sorted(catalog.items()):
        if "air15" in k:
            print(k, v["price"], "|", v["name"])

    wp = get_wp_products("wp_products_mac.php")
    print("\n=== WP Air 15 vs channel ===")
    for p in wp:
        name = p.get("name") or ""
        if "air" not in name.lower() or "15" not in name.lower():
            continue
        key = mac_price_key(name)
        ch = catalog.get(key)
        print(f"#{p['id']} site={p.get('price')} key={key}")
        print(f"   name: {name}")
        if ch:
            print(f"   channel={ch['price']} | {ch['name']}")
        else:
            print("   channel: NO MATCH")

    payload = build_price_updates(catalog, wp, mac_price_key, 19)
    id_to_name = {p["id"]: p.get("name") for p in wp}
    print("\n=== planned updates (air15 only) ===")
    for u in payload.get("update", []):
        name = id_to_name.get(u["id"], "")
        if "15" in (name or "") and "air" in (name or "").lower():
            print(u, "|", name)


if __name__ == "__main__":
    main()
