#!/usr/bin/env python3
"""
Enrich iPhone products missing specs using pitergsm.ru.

Fills gaps left by aw-store (iPhone 16 Pro, Pro Max, 16e, etc.).
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from enrich_common import (
    apply_updates,
    docker_exec,
    get_wp_iphone_products,
    is_enrichable_iphone,
    needs_enrichment,
)
from iphone_matching import iphone_match_key, normalize_wp_product_name
from pitergsm_specs import build_specs_index, scrape_catalog
from product_descriptions import (
    build_attributes,
    build_description_html,
    build_short_description,
    pick_specs_for_wp,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("enrich_pitergsm")
SCRIPT_DIR = Path(__file__).resolve().parent


def build_enrich_plan(
    wp_products: list[dict],
    specs_index: dict[str, dict],
    force: bool,
) -> list[dict]:
    plan = []
    for wp in wp_products:
        name = wp.get("name", "")
        if not is_enrichable_iphone(name):
            continue
        if not needs_enrichment(wp, force):
            continue

        norm_name = normalize_wp_product_name(name)
        entry = pick_specs_for_wp(norm_name, specs_index)
        if not entry or not entry.get("specs"):
            log.warning("No pitergsm specs for: %s", name)
            continue

        specs = entry["specs"]
        plan.append(
            {
                "id": wp["id"],
                "name": name,
                "short_description": build_short_description(norm_name, specs),
                "description": build_description_html(norm_name, specs),
                "attributes": build_attributes(norm_name, specs),
                "source_url": entry.get("url", ""),
                "match_key": iphone_match_key(name),
            }
        )
    return plan


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()

    if not args.dry_run and not args.apply:
        parser.error("Use --dry-run or --apply")

    log.info("Loading WooCommerce products...")
    wp_products = get_wp_iphone_products()
    targets = [
        wp
        for wp in wp_products
        if is_enrichable_iphone(wp.get("name", "")) and needs_enrichment(wp, args.force)
    ]
    log.info("Products needing enrichment: %d", len(targets))

    needed_keys: set[str] = set()
    wp_names_by_key: dict[str, str] = {}
    for wp in targets:
        norm_name = normalize_wp_product_name(wp["name"])
        key = iphone_match_key(norm_name)
        needed_keys.add(key)
        wp_names_by_key[key] = norm_name

    log.info("Scraping pitergsm.ru catalog...")
    catalog = scrape_catalog()
    log.info("Fetching specs for %d variants...", len(needed_keys))
    specs_index = build_specs_index(catalog, needed_keys, wp_names_by_key)

    plan = build_enrich_plan(targets, specs_index, force=True)
    if args.limit:
        plan = plan[: args.limit]

    log.info("Enrichment plan: %d products", len(plan))
    for item in plan[:5]:
        log.info("  #%s %s", item["id"], item["name"])
        log.info("    %s", item["short_description"][:110])
        log.info("    %s", item.get("source_url", "")[:70])

    updates = [
        {
            "id": item["id"],
            "short_description": item["short_description"],
            "description": item["description"],
            "attributes": item["attributes"],
        }
        for item in plan
    ]

    if args.dry_run:
        sample = SCRIPT_DIR / "enrich_pitergsm_sample.json"
        sample.write_text(json.dumps(plan[:10], ensure_ascii=False, indent=2), encoding="utf-8")
        log.info("Dry run: %d updates. Sample -> %s", len(plan), sample)
        return 0

    result = apply_updates(updates, payload_name="enrich_pitergsm_payload.json")
    log.info("Apply result: %s", result)
    docker_exec("wp cache flush --allow-root", timeout=60)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
