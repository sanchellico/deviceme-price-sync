#!/usr/bin/env python3
"""Apply iPhone catalog backfill (images, pa_model, stock) on deviceme.ru."""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from channel_sync_common import apply_product_sync, get_wp_products  # noqa: E402
from iphone_catalog_backfill import enrich_iphone_catalog_payload  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger("iphone_backfill")

IPHONE_CAT_ID = 16


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--all-iphones", action="store_true", help="Not only 18 Pro lines")
    args = parser.parse_args()

    wp = get_wp_products("wp_products_iphone.php")
    payload = {
        "category_id": IPHONE_CAT_ID,
        "create": [],
        "update": [],
        "outofstock": [],
    }
    stats = enrich_iphone_catalog_payload(
        payload, wp, only_iphone18=not args.all_iphones
    )
    log.info("Backfill plan: %s updates=%d", stats, len(payload["update"]))
    for u in payload["update"]:
        log.info("  #%s keys=%s", u["id"], sorted(u.keys()))

    result = apply_product_sync(payload, dry_run=args.dry_run, tag="iphone-catalog")
    log.info("Result: %s", json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())