#!/usr/bin/env python3
"""
Sync Apple Watch catalog to deviceme.ru WooCommerce.

Reads merged Watch prices (BIGBAG + TOP PRICE + AMT), matches/creates WC products
in category Apple Watch (id=20, slug=aw).
"""
import argparse
import asyncio
import hashlib
import json
import logging
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, "/root/price_bot")

from channel_posts import USE_BIGBAG, empty_bigbag_messages as _empty_msgs

from merge_aw_ap import (
    AMT_ID,
    API_HASH,
    API_ID,
    BIGBAG_ID,
    TOP_PRICE_ID,
    normalize,
    parse_watch_amt,
    parse_watch_bb,
    parse_watch_tp,
)
from telethon import TelegramClient
from wp_pricing import channel_to_site_price

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("sync_watch")

SESSION_PATH = "/root/price_bot/price_updater_session"
WP_HOST = os.environ.get("WP_SSH_HOST", "root@139.100.207.176")
WP_SSH_PASS = os.environ.get("WP_SSH_PASS", "D44Q6pcS8mB6")
WP_DOCKER = "deviceme-wp"
WATCH_CATEGORY_ID = 20

SSH_BASE = f"sshpass -p {WP_SSH_PASS} ssh -o StrictHostKeyChecking=no {WP_HOST}"

DESC = {
    "series": (
        "Apple Watch — умные часы Apple с актуальными функциями здоровья и фитнеса.\n\n"
        "• Оригинальная техника Apple\n"
        "• Официальная гарантия\n"
        "• Доставка по России\n"
        "• Цена обновляется автоматически\n\n"
        "Заказ: @deviceme_ru"
    ),
    "ultra": (
        "Apple Watch Ultra — максимальная автономность и прочность для активного образа жизни.\n\n"
        "• Оригинальная техника Apple\n"
        "• Официальная гарантия\n"
        "• Доставка по России\n\n"
        "Заказ: @deviceme_ru"
    ),
    "se": (
        "Apple Watch SE — доступные умные часы Apple с ключевыми функциями.\n\n"
        "• Оригинальная техника Apple\n"
        "• Официальная гарантия\n"
        "• Доставка по России\n\n"
        "Заказ: @deviceme_ru"
    ),
}


def ssh(cmd: str, timeout: int = 120) -> str:
    r = subprocess.run(
        f'{SSH_BASE} "{cmd}"',
        shell=True,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if r.returncode != 0 and r.stderr:
        log.debug("ssh stderr: %s", r.stderr[:300])
    return r.stdout.strip()


def wp_run_php(local_php_path: str, env: dict | None = None) -> str:
    remote_php = "/tmp/wp_apply_watch_sync.php"
    subprocess.run(
        f"sshpass -p {WP_SSH_PASS} scp -o StrictHostKeyChecking=no "
        f"{local_php_path} {WP_HOST}:{remote_php}",
        shell=True,
        check=True,
        timeout=60,
    )
    env_parts = " ".join(f"-e {k}={v}" for k, v in (env or {}).items())
    cmd = (
        f"docker cp {remote_php} {WP_DOCKER}:/tmp/wp_apply_watch_sync.php && "
        f"docker exec {env_parts} {WP_DOCKER} wp eval-file /tmp/wp_apply_watch_sync.php --allow-root"
    )
    return ssh(cmd)


def strip_price_and_flags(disp: str) -> str:
    t = re.sub(r"[\U0001F1E0-\U0001F1FF]+", "", disp)
    t = re.sub(r"(?:\s+|(?<=[A-Za-z]))\d{1,3}\.\d{3}\s*$", "", t)
    t = re.sub(r"\s[\d.]+\s*$", "", t.strip())
    t = re.sub(r"\s+", " ", t).strip()
    return t


def format_watch_product_name(display: str) -> str:
    t = strip_price_and_flags(display)
    t = re.sub(r"^⚫️\s*", "", t)
    t = re.sub(r"^AW\s+", "Apple Watch ", t, flags=re.I)
    if not t.lower().startswith("apple watch"):
        t = "Apple Watch " + t
    t = re.sub(r"\bSE2\b", "SE 2", t, flags=re.I)
    t = re.sub(r"\bSE3\b", "SE 3", t, flags=re.I)
    t = re.sub(r"\bS(\d{1,2})\b", r"Series \1", t)
    t = re.sub(r"\b(40|42|44|46|49)\b(?!\s*mm)", r"\1mm", t)
    t = re.sub(r"\bSB\b", "Sport Band", t)
    t = re.sub(r"\bLB\b", "Sport Loop", t)
    t = re.sub(r"\bOB\b", "Ocean Band", t)
    t = re.sub(r"\bTML\b", "Titanium Milanese Loop", t)
    t = re.sub(r"\bA/L\b", "Alpine Loop", t)
    t = re.sub(r"\bMil\s*Lp\b", "Milanese Loop", t, flags=re.I)
    # Band shorthand before color expansion (Nat Loop = Milanese Loop, not "Natural Loop").
    t = re.sub(r"\bMilanese\s+Nat\s+Loop\b", "Milanese Loop", t, flags=re.I)
    t = re.sub(r"\bNat\s+Loop\b", "Milanese Loop", t, flags=re.I)
    t = re.sub(r"\bTi\b", "Titanium", t)
    t = re.sub(r"\bTitan\b", "Titanium", t)
    t = re.sub(r"\bPur Fog\b", "Purple Fog", t, flags=re.I)
    t = re.sub(r"\bNat\b", "Natural", t)
    if re.search(r"\bultra\b", t, re.I):
        t = re.sub(r"\bNatural\b(?!\s+Titanium)", "Natural Titanium", t, flags=re.I)
    # Cyrillic size letters from Russian Telegram price lists.
    t = re.sub(r"\b[Мм]\s*$", "M/L", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def watch_match_key(text: str) -> str:
    return normalize(text)


def wp_name_to_dedup(name: str) -> str:
    t = name.lower().replace("apple watch", "").strip()
    t = re.sub(r"\bseries\s+", "s", t)
    t = re.sub(r"\bse\s+2\b", "se2", t)
    t = re.sub(r"\bse\s+3\b", "se3", t)
    t = re.sub(r"\bse\s+2024\b", "se2", t)
    t = re.sub(r"(\d+)mm\b", r"\1", t)
    t = re.sub(r"\bsilver fog\b", "silver purple fog", t)
    t = re.sub(r"\bjet black\b", "jet black", t)
    t = re.sub(r"\balpine loop\b", "alpine loop", t)
    t = re.sub(r"\btrail milanese loop\b", "titanium milanese loop", t)
    t = re.sub(r"\bblack titanium\b", "black titanium", t)
    return normalize(t)


def make_sku(dedup_key: str) -> str:
    clean = re.sub(r"[^a-z0-9]+", "-", dedup_key.lower()).strip("-")
    sku = f"watch-{clean}"
    if len(sku) > 58:
        suffix = hashlib.md5(dedup_key.encode()).hexdigest()[:6]
        sku = f"{sku[:50]}-{suffix}"
    return sku


def short_description(name: str, price: int) -> str:
    return f"{name}. Оригинал Apple, гарантия, доставка по РФ."


def detect_section(name: str, dedup_key: str) -> str:
    low = (name + " " + dedup_key).lower()
    if "ultra" in low:
        return "ultra"
    if re.search(r"\bse[23]?\b", low) or "se 2" in low or "se 3" in low:
        return "se"
    return "series"


def is_managed_watch(name: str) -> bool:
    low = name.lower()
    if not low.startswith("apple watch"):
        return False
    return bool(
        re.search(
            r"\b(ultra|series|se\s*[23]?|se2|se3|s[89]|s10|s11|s12)\b",
            low,
        )
    )


async def fetch_watch_catalog():
    client = TelegramClient(SESSION_PATH, API_ID, API_HASH)
    await client.connect()

    bb_aw = ""
    async for msg in (client.iter_messages(BIGBAG_ID, limit=40) if USE_BIGBAG else _empty_msgs()):
        txt = msg.text or ""
        if "Apple Watch" in txt:
            bb_aw = txt
            break

    tp_aw = (await client.get_messages(TOP_PRICE_ID, ids=1161)).text or ""

    amt_aw = ""
    async for msg in client.iter_messages(AMT_ID, limit=100):
        txt = msg.text or ""
        if "⌚" in txt and "apple watch" in txt.lower():
            amt_aw = txt
            break

    items = []
    items.extend(parse_watch_bb(bb_aw))
    items.extend(parse_watch_tp(tp_aw))
    items.extend(parse_watch_amt(amt_aw))

    catalog = {}
    for display, dedup, channel_price in items:
        site_price = channel_to_site_price(channel_price)
        if dedup not in catalog or site_price < catalog[dedup]["price"]:
            name = format_watch_product_name(display)
            section = detect_section(name, dedup)
            catalog[dedup] = {
                "match_key": dedup,
                "dedup_key": dedup,
                "price": site_price,
                "channel_price": channel_price,
                "name": name,
                "sku": make_sku(dedup),
                "short_description": short_description(name, site_price),
                "description": DESC.get(section, DESC["series"]),
            }

    await client.disconnect()
    return list(catalog.values())


def get_wp_watch_products():
    ssh(f"docker cp /tmp/wp_products_watch.php {WP_DOCKER}:/tmp/wp_products_watch.php")
    out = ssh(
        f"docker exec {WP_DOCKER} wp eval-file /tmp/wp_products_watch.php --allow-root 2>/dev/null"
    )
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        log.error("Bad WP JSON: %s", out[:300])
        return []


def series_token(dedup: str) -> str:
    m = re.match(r"^(se2|se3|s\d{1,2}|ultra\s*\d|ultra)", dedup)
    if not m:
        return ""
    return re.sub(r"\s+", "", m.group(0))


def pick_catalog_for_wp(wp_name: str, catalog_by_key: dict, catalog_list: list) -> dict | None:
    dedup = wp_name_to_dedup(wp_name)
    if dedup in catalog_by_key:
        return catalog_by_key[dedup]

    wp_series = series_token(dedup)
    prefix_cands = []
    for item in catalog_list:
        key = item["match_key"]
        if wp_series and series_token(key) != wp_series:
            continue
        if key.startswith(dedup) or dedup.startswith(key):
            prefix_cands.append(item)
    if prefix_cands:
        return min(prefix_cands, key=lambda x: (len(x["match_key"]), x["price"]))

    wp_tokens = set(dedup.split())
    best = None
    best_score = 0
    for item in catalog_list:
        key = item["match_key"]
        if wp_series and series_token(key) != wp_series:
            continue
        score = len(wp_tokens & set(key.split()))
        if score > best_score and score >= 3:
            best_score = score
            best = item
    return best


def build_sync_plan(catalog, wp_products):
    catalog_by_key = {item["match_key"]: item for item in catalog}
    matched_wp_ids = set()
    matched_catalog_keys = set()
    create, update = [], []

    for p in wp_products:
        if not p["name"].lower().startswith("apple watch"):
            continue

        item = None
        if p.get("sku"):
            item = next((c for c in catalog if c["sku"] == p["sku"]), None)
        if not item:
            item = catalog_by_key.get(wp_name_to_dedup(p["name"]))
        if not item:
            item = pick_catalog_for_wp(p["name"], catalog_by_key, catalog)
        if not item:
            continue

        matched_wp_ids.add(p["id"])
        matched_catalog_keys.add(item["match_key"])
        changes = {}
        if int(p.get("price") or 0) != item["price"]:
            changes["price"] = item["price"]
        if not p.get("sku"):
            changes["sku"] = item["sku"]
        if p.get("stock_status") != "instock":
            changes["stock_status"] = "instock"
        if p["name"] != item["name"] or changes or not p.get("description"):
            update.append(
                {
                    "id": p["id"],
                    "sku": item["sku"],
                    "name": item["name"],
                    "price": item["price"],
                    "short_description": short_description(item["name"], item["price"]),
                    "description": item["description"],
                    **changes,
                }
            )

    for item in catalog:
        if item["match_key"] in matched_catalog_keys:
            continue
        create.append(item)

    outofstock = []
    for p in wp_products:
        if p["id"] in matched_wp_ids:
            continue
        if not is_managed_watch(p["name"]):
            continue
        if p.get("stock_status") == "outofstock":
            continue
        outofstock.append(p["id"])

    return create, update, outofstock


def apply_sync(payload_path: str, dry_run: bool) -> dict:
    php_path = "/root/price_bot/wp_apply_watch_sync.php"
    env = {
        "SYNC_PAYLOAD_FILE": "/tmp/watch_sync_payload.json",
        "SYNC_DRY_RUN": "1" if dry_run else "0",
    }
    subprocess.run(
        f"sshpass -p {WP_SSH_PASS} scp -o StrictHostKeyChecking=no "
        f"{payload_path} {WP_HOST}:/tmp/watch_sync_payload.json",
        shell=True,
        check=True,
        timeout=60,
    )
    ssh(f"docker cp /tmp/watch_sync_payload.json {WP_DOCKER}:/tmp/watch_sync_payload.json")
    out = wp_run_php(php_path, env)
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        log.error("WP sync response: %s", out[:500])
        return {"error": out[:500]}


async def run(dry_run: bool = False):
    log.info("=== Watch product sync started (dry_run=%s) ===", dry_run)

    catalog = await fetch_watch_catalog()
    log.info("Catalog: %d Apple Watch positions", len(catalog))

    wp_products = get_wp_watch_products()
    log.info("WP Watch products: %d", len(wp_products))

    create, update, outofstock = build_sync_plan(catalog, wp_products)
    log.info("Plan: create=%d update=%d outofstock=%d", len(create), len(update), len(outofstock))

    for item in create[:8]:
        log.info("  NEW  %s | %d", item["name"][:58], item["price"])
    if len(create) > 8:
        log.info("  ... and %d more", len(create) - 8)

    for item in update[:5]:
        log.info("  UPD  #%s %s | %d", item["id"], item["name"][:45], item["price"])

    payload = {
        "category_id": WATCH_CATEGORY_ID,
        "create": create,
        "update": update,
        "outofstock": outofstock,
    }

    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(payload, f, ensure_ascii=False)
        payload_path = f.name

    try:
        result = apply_sync(payload_path, dry_run=dry_run)
    finally:
        os.unlink(payload_path)

    log.info("Result: %s", json.dumps(result, ensure_ascii=False))
    log.info("=== Watch product sync done ===")
    return result


def main():
    parser = argparse.ArgumentParser(description="Sync Apple Watch products to WooCommerce")
    parser.add_argument("--dry-run", action="store_true", help="Plan only, no WP changes")
    args = parser.parse_args()
    asyncio.run(run(dry_run=args.dry_run))


if __name__ == "__main__":
    main()
