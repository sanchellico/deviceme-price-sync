#!/usr/bin/env python3
"""
Enrich iPhone WooCommerce products with specs from aw-store.ru.

Usage:
  python3 enrich_iphone_from_awstore.py --dry-run
  python3 enrich_iphone_from_awstore.py --apply
  python3 enrich_iphone_from_awstore.py --apply --force
"""
from __future__ import annotations

import argparse
import json
import logging
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from aw_store_specs import build_specs_index, scrape_iphone_catalog
from iphone_matching import iphone_match_key
from product_descriptions import (
    build_attributes,
    build_description_html,
    build_short_description,
    pick_specs_for_wp,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("enrich_awstore")

WP_DOCKER = "deviceme-wp"
SCRIPT_DIR = Path(__file__).resolve().parent


def is_managed_iphone(name: str) -> bool:
    import re

    low = name.lower()
    if not low.startswith("iphone"):
        return False
    return bool(re.search(r"\biphone\s+(1[67]e?|17\s+air)\b", low))


def docker_exec(cmd: str, timeout: int = 120, env: dict | None = None) -> str:
    env_parts = ""
    if env:
        env_parts = " ".join(f"-e {k}={v}" for k, v in env.items()) + " "
    result = subprocess.run(
        f"docker exec {env_parts}{WP_DOCKER} {cmd}",
        shell=True,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip())
    return result.stdout.strip()


def get_wp_iphone_products() -> list[dict]:
    subprocess.run(
        f"docker cp {SCRIPT_DIR}/wp_products_iphone.php {WP_DOCKER}:/tmp/wp_products_iphone.php",
        shell=True,
        check=True,
        timeout=30,
    )
    out = docker_exec("wp eval-file /tmp/wp_products_iphone.php --allow-root")
    return json.loads(out)


def apply_updates(updates: list[dict], dry_run: bool) -> dict:
    payload = {
        "category_id": 16,
        "create": [],
        "update": updates,
        "outofstock": [],
    }
    payload_path = "/tmp/enrich_awstore_payload.json"
    local_payload = SCRIPT_DIR / "enrich_awstore_payload.json"
    local_payload.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    if dry_run:
        return {"dry_run": True, "updated": len(updates)}

    subprocess.run(
        f"docker cp {local_payload} {WP_DOCKER}:{payload_path}",
        shell=True,
        check=True,
        timeout=30,
    )
    apply_php = SCRIPT_DIR / "wp_apply_product_sync.php"
    subprocess.run(
        f"docker cp {apply_php} {WP_DOCKER}:/tmp/wp_apply_product_sync.php",
        shell=True,
        check=True,
        timeout=30,
    )
    out = docker_exec(
        "wp eval-file /tmp/wp_apply_product_sync.php --allow-root",
        timeout=300,
        env={"SYNC_PAYLOAD_FILE": payload_path},
    )
    return json.loads(out)


def build_enrich_plan(wp_products: list[dict], specs_index: dict[str, dict], force: bool) -> list[dict]:
    plan = []
    for wp in wp_products:
        name = wp.get("name", "")
        if not is_managed_iphone(name):
            continue

        entry = pick_specs_for_wp(name, specs_index)
        if not entry or not entry.get("specs"):
            log.warning("No aw-store match for: %s", name)
            continue

        specs = entry["specs"]
        short_desc = build_short_description(name, specs)
        desc_html = build_description_html(name, specs)
        attrs = build_attributes(name, specs)

        if not force:
            old_short = (wp.get("short_description") or "").strip()
            old_desc = (wp.get("description") or "").strip()
            if (
                "Актуальная цена" not in old_short
                and len(old_desc) > 200
                and "dm-specs" in old_desc
            ):
                continue

        plan.append(
            {
                "id": wp["id"],
                "name": name,
                "short_description": short_desc,
                "description": desc_html,
                "attributes": attrs,
                "source_url": entry.get("url", ""),
                "match_key": iphone_match_key(name),
            }
        )
    return plan


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--force", action="store_true", help="Overwrite already enriched products")
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()

    if not args.dry_run and not args.apply:
        parser.error("Use --dry-run or --apply")

    log.info("Scraping aw-store.ru iPhone catalog...")
    catalog = scrape_iphone_catalog()
    log.info("Fetching product specs (%d URLs)...", len(catalog))
    specs_index = build_specs_index(catalog)

    log.info("Loading WooCommerce iPhone products...")
    wp_products = get_wp_iphone_products()
    plan = build_enrich_plan(wp_products, specs_index, args.force)
    if args.limit:
        plan = plan[: args.limit]

    log.info("Enrichment plan: %d products", len(plan))
    for item in plan[:5]:
        log.info(
            "  #%s %s -> %s",
            item["id"],
            item["name"],
            item.get("source_url", "")[:60],
        )
        log.info("    short: %s", item["short_description"][:100])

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
        sample_path = SCRIPT_DIR / "enrich_awstore_sample.json"
        sample_path.write_text(
            json.dumps(plan[:10], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        log.info("Dry run complete. Sample saved to %s", sample_path)
        return 0

    result = apply_updates(updates, dry_run=False)
    log.info("Apply result: %s", result)
    docker_exec("wp cache flush --allow-root", timeout=60)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
