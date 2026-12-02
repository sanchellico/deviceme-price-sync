#!/usr/bin/env python3
"""Enrich Mac products using pitergsm.ru."""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from enrich_common import apply_updates, docker_exec, get_wp_mac_products, needs_enrichment
from mac_descriptions import (
    build_attributes,
    build_description_html,
    build_short_description,
    pick_specs_for_wp,
)
from mac_matching import is_enrichable_mac, mac_match_key, normalize_wp_mac_name
from pitergsm_mac_specs import build_mac_specs_index, scrape_catalog

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("enrich_mac")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    if not args.dry_run and not args.apply:
        parser.error("Use --dry-run or --apply")

    wp_products = get_wp_mac_products()
    targets = [wp for wp in wp_products if is_enrichable_mac(wp["name"]) and needs_enrichment(wp, args.force)]
    log.info("Mac products to enrich: %d / %d", len(targets), len(wp_products))

    needed_keys: set[str] = set()
    wp_names_by_key: dict[str, str] = {}
    for wp in targets:
        norm = normalize_wp_mac_name(wp["name"])
        key = mac_match_key(norm)
        needed_keys.add(key)
        wp_names_by_key[key] = norm

    catalog = scrape_catalog()
    specs_index = build_mac_specs_index(catalog, needed_keys, wp_names_by_key)

    plan = []
    for wp in targets:
        norm = normalize_wp_mac_name(wp["name"])
        entry = pick_specs_for_wp(norm, specs_index)
        if not entry or not entry.get("specs"):
            log.warning("No specs for %s", wp["name"])
            continue
        specs = entry["specs"]
        plan.append(
            {
                "id": wp["id"],
                "name": wp["name"],
                "short_description": build_short_description(norm, specs),
                "description": build_description_html(norm, specs),
                "attributes": build_attributes(norm, specs),
                "source_url": entry.get("url", ""),
            }
        )

    log.info("Plan: %d products", len(plan))
    if args.dry_run:
        Path("enrich_mac_sample.json").write_text(json.dumps(plan[:8], ensure_ascii=False, indent=2), encoding="utf-8")
        return 0

    updates = [
        {
            "id": i["id"],
            "short_description": i["short_description"],
            "description": i["description"],
            "attributes": i["attributes"],
        }
        for i in plan
    ]
    result = apply_updates(updates, payload_name="enrich_mac_payload.json", category_id=19)
    log.info("Apply result: %s", result)
    docker_exec("wp cache flush --allow-root", timeout=60)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
