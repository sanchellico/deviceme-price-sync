#!/usr/bin/env python3
"""
Sync stock/prices from Telegram «PriceSpb» → WooCommerce (deviceme.ru).

Same rules as sync_nikita_apple.py but:
- SKU prefix spb-
- Skip (exit 0) when channel unavailable, empty feed, or «прайс не актуален»
- Does not hard-fail price cron (wrap in sync_all_prices.sh)
"""
from __future__ import annotations

import argparse
import logging
import re
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

import asyncio

import pricespb_common as spb
import sync_nikita_apple as nikita

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("sync_spb")

# Dedicated state / payloads (do not mix with Nikita-owned).
nikita.STATE_PATH = SCRIPT_DIR / "state" / "spb_owned_ids.json"
nikita.PAYLOAD_PATH = SCRIPT_DIR / "spb_sync_payload.json"


_make_sku_base = nikita.make_sku


def make_sku_spb(kind: str, key: str) -> str:
    sku = _make_sku_base(kind, key)
    if sku.startswith("spb-"):
        return sku
    return f"spb-{sku}"


nikita.make_sku = make_sku_spb


def parse_spb_text(text: str) -> list[dict]:
    """Reuse Nikita item shape (kind, category_id, name, match_key, ...)."""
    rows = spb.parse_pricespb_pricelist(text)
    items: list[dict] = []
    for row in rows:
        body = row["body"]
        ctx = row.get("sim_ctx") or row.get("source_line") or body
        flags = "".join(re.findall(r"[\U0001F1E0-\U0001F1FF]{2}", ctx))
        fmt_in = f"{body} {flags}".strip() if flags else body
        qty = int(row["qty"])
        price = int(row["price"])
        kind = nikita.classify_body(body)
        if not kind:
            continue
        fmt, cat_id, _php = nikita.FORMATTERS[kind]
        name, key = fmt(fmt_in if kind == "iphone" else body)
        if not key:
            continue
        site_price = nikita.channel_to_site_price(price)
        items.append(
            {
                "kind": kind,
                "category_id": cat_id,
                "name": name,
                "match_key": f"{kind}:{key}",
                "raw_key": key,
                "qty": qty,
                "wholesale": price,
                "price": site_price,
                "source_line": row["source_line"],
            }
        )
    return items


async def fetch_pricespb() -> str | None:
    text, stale = await spb.fetch_latest_pricespb_post()
    if text is None:
        log.warning("PriceSpb: no post or no channel access (skipped)")
        return None
    if stale:
        log.warning("PriceSpb: post marked not актуален — skip WC update (keep previous)")
        return None
    log.info("PriceSpb: using post %d chars", len(text))
    return text


def run(dry_run: bool) -> dict:
    nikita.patch_wp_apply_for_qty()
    text = asyncio.run(fetch_pricespb())
    if not text:
        return {"skipped": True, "created": 0, "updated": 0, "outofstock": 0, "errors": []}

    items = parse_spb_text(text)
    log.info("Parsed PriceSpb lines: %d", len(items))
    if not items:
        log.warning("PriceSpb: nothing recognized — skipped")
        return {"skipped": True, "created": 0, "updated": 0, "outofstock": 0, "errors": []}

    for it in items[:20]:
        log.info(
            "  %s | %s | wh=%s site=%s qty=%s",
            it["kind"],
            it["name"][:55],
            it["wholesale"],
            it["price"],
            it["qty"],
        )

    payloads, owned = nikita.build_plans(items, tag="spb")
    try:
        from channel_sync_common import get_wp_products
        from iphone_catalog_backfill import enrich_iphone_catalog_payload

        wp_iphone = get_wp_products("wp_products_iphone.php")
        iphone_payload = payloads.get(nikita.CAT_IPHONE)
        if iphone_payload:
            stats = enrich_iphone_catalog_payload(
                iphone_payload, wp_iphone, only_iphone18=False
            )
            log.info("iPhone catalog backfill (spb): %s", stats)
    except Exception as e:
        log.warning("iPhone backfill: %s", e)

    result = nikita.apply_payloads(payloads, dry_run=dry_run, tag="spb")

    if not dry_run:
        owned |= {int(x) for x in result.get("created_ids") or []}
        try:
            from channel_sync_common import apply_product_sync, get_wp_products
            from iphone_catalog_backfill import enrich_iphone_catalog_payload

            wp_iphone = get_wp_products("wp_products_iphone.php")
            img_payload = {
                "category_id": nikita.CAT_IPHONE,
                "create": [],
                "update": [],
                "outofstock": [],
            }
            stats = enrich_iphone_catalog_payload(
                img_payload, wp_iphone, only_iphone18=False
            )
            if img_payload.get("update"):
                img_res = apply_product_sync(img_payload, dry_run=False, tag="spb-img")
                log.info("Post-sync image backfill: stats=%s result=%s", stats, img_res)
        except Exception as e:
            log.warning("Post-sync image backfill: %s", e)
        nikita.save_owned_ids(owned)
        try:
            nikita.docker_exec("wp cache flush --allow-root", timeout=60)
        except Exception as e:
            log.warning("cache flush: %s", e)

    log.info("PriceSpb result: %s", result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if not args.dry_run and not args.apply:
        parser.error("Use --dry-run or --apply")
    try:
        run(dry_run=args.dry_run)
    except Exception as e:
        log.error("PriceSpb sync error (non-fatal): %s", e)
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())