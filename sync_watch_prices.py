#!/usr/bin/env python3
"""
Sync Apple Watch prices from DeviceMe retail Telegram channel to WooCommerce.

Bot API via Cloudflare proxy (same path as sync_iphone_prices.py).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from channel_posts import DEST_ID, MSG_WATCH_IDS
from channel_sync_common import fetch_channel_message_text, load_bot_token

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("sync_watch")

WP_DOCKER = os.environ.get("WP_DOCKER", "deviceme-wp")
WATCH_CATEGORY_ID = 20

PRICE_RE = re.compile(
    r"(?:[\U0001F1E0-\U0001F1FF]{2}|[\s—–-])"
    r"\s*"
    r"(\d{1,3}[.\s]\d{3}|\d{5,6})"
    r"(?:\s*(?:₽|руб\.?))?\s*$",
    re.I,
)
HEADER_RE = re.compile(r"^\*{0,2}\s*Apple Watch\b", re.I)
SKIP_RE = re.compile(r"^(➖|▬|#|@|https?://|📋|🆕|меню)", re.I)


def parse_price_token(raw: str) -> int | None:
    s = raw.strip().replace(" ", "").replace(",", "")
    if "." in s:
        parts = s.split(".")
        if len(parts) == 2 and len(parts[1]) == 3:
            try:
                return int(parts[0]) * 1000 + int(parts[1])
            except ValueError:
                return None
    try:
        val = int(s)
    except ValueError:
        return None
    if 5_000 <= val <= 500_000:
        return val
    return None


def normalize(text: str) -> str:
    t = text.lower().strip().replace("**", "")
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"\(?\s*20\d{2}\s*\)?", "", t)
    t = t.replace("\U0001f195", "")
    t = re.sub(r"[\U0001F1E0-\U0001F1FF]+", "", t)
    t = re.sub(r"[-–]\s*[\d.]+\s*$", "", t)
    t = re.sub(r"\b\d{4,6}\b\s*$", "", t)
    t = re.sub(r"\d+\.\d{3}\s*$", "", t)
    t = t.replace("type c", "usb-c").replace("type-c", "usb-c")
    t = re.sub(r"\bsb\b", "sport band", t)
    t = re.sub(r"\blb\b", "sport loop", t)
    t = re.sub(r"\btml\b", "titanium milanese loop", t)
    t = re.sub(r"\bal\b", "aluminium", t)
    t = re.sub(r"\bti\b", "titanium", t)
    t = re.sub(r"\bmil lp\b", "milanese loop", t)
    t = re.sub(r"\ba/l\b", "alpine loop", t)
    t = re.sub(r"\bu1\b", "ultra 1", t)
    t = re.sub(r"\bu2\b", "ultra 2", t)
    t = re.sub(r"\bu3\b", "ultra 3", t)
    t = re.sub(r"от\s*\d+\s*шт.*", "", t)
    t = re.sub(r"\(?распак\)?", "", t, flags=re.IGNORECASE)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def strip_price_and_flags(disp: str) -> str:
    t = re.sub(r"[\U0001F1E0-\U0001F1FF]+", "", disp)
    t = re.sub(r"(?:\s+|(?<=[A-Za-z]))\d{1,3}\.\d{3}\s*$", "", t)
    t = re.sub(r"\s[\d.]+\s*$", "", t.strip())
    return re.sub(r"\s+", " ", t).strip()


def format_watch_product_name(display: str) -> str:
    t = strip_price_and_flags(display)
    t = re.sub(r"^[⚫️🔘\ufe0f\s]+", "", t)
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
    t = re.sub(r"\bMilanese\s+Nat\s+Loop\b", "Milanese Loop", t, flags=re.I)
    t = re.sub(r"\bNat\s+Loop\b", "Milanese Loop", t, flags=re.I)
    t = re.sub(r"\bTi\b", "Titanium", t)
    t = re.sub(r"\bTitan\b", "Titanium", t)
    t = re.sub(r"\bPur Fog\b", "Purple Fog", t, flags=re.I)
    t = re.sub(r"\bNat\b", "Natural", t)
    if re.search(r"\bultra\b", t, re.I):
        t = re.sub(r"\bNatural\b(?!\s+Titanium)", "Natural Titanium", t, flags=re.I)
    t = re.sub(r"\b[Мм]\s*$", "M/L", t)
    return re.sub(r"\s+", " ", t).strip()


def wp_name_to_dedup(name: str) -> str:
    t = name.lower().replace("apple watch", "").strip()
    t = re.sub(r"\bseries\s+", "s", t)
    t = re.sub(r"\bse\s+2\b", "se2", t)
    t = re.sub(r"\bse\s+3\b", "se3", t)
    t = re.sub(r"\bse\s+2024\b", "se2", t)
    t = re.sub(r"(\d+)mm\b", r"\1", t)
    t = re.sub(r"\bsilver fog\b", "silver purple fog", t)
    t = re.sub(r"\btrail milanese loop\b", "titanium milanese loop", t)
    return normalize(t)


def channel_line_to_dedup(line: str) -> str:
    name = format_watch_product_name(line)
    return wp_name_to_dedup(name)


def series_token(dedup: str) -> str:
    m = re.match(r"^(se2|se3|s\d{1,2}|ultra\s*\d|ultra)", dedup)
    if not m:
        return ""
    return re.sub(r"\s+", "", m.group(0))


def parse_channel_post(text: str) -> list[dict]:
    items: list[dict] = []
    in_watch = False
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or SKIP_RE.match(line):
            continue
        if HEADER_RE.match(line):
            in_watch = True
            continue
        if re.match(r"^(iPhone|iPad|AirPods|MacBook|Mac\b)", line, re.I):
            in_watch = False
            continue
        if not in_watch and not re.search(
            r"\b(SE2|SE3|S1[01]|Ultra|AW\s|Apple Watch)\b", line, re.I
        ):
            continue
        in_watch = True
        m = PRICE_RE.search(line.replace("**", ""))
        if not m:
            nums = list(re.finditer(r"\b(\d{1,3}[.\s]\d{3}|\d{4,6})\b", line))
            if not nums:
                continue
            m = nums[-1]
        price = parse_price_token(m.group(1))
        if price is None:
            continue
        model_part = line[: m.start()].strip()
        model_part = re.sub(r"[\U0001F1E0-\U0001F1FF]{2}", "", model_part)
        model_part = re.sub(r"\s+", " ", model_part).strip(" -—|")
        if not model_part:
            continue
        name = format_watch_product_name(model_part)
        key = wp_name_to_dedup(name)
        if not key or len(key) < 4:
            continue
        items.append(
            {
                "name": name,
                "price": price,
                "match_key": key,
                "source_line": line,
            }
        )
    return items


def merge_catalog(items: list[dict]) -> dict[str, dict]:
    catalog: dict[str, dict] = {}
    for item in items:
        key = item["match_key"]
        cur = catalog.get(key)
        if not cur or item["price"] < cur["price"]:
            catalog[key] = item
    return catalog


def docker_exec(cmd: str, timeout: int = 180) -> str:
    result = subprocess.run(
        f"docker exec {WP_DOCKER} {cmd}",
        shell=True,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip())
    return result.stdout.strip()


def get_wp_watch_products() -> list[dict]:
    php = SCRIPT_DIR / "wp_products_watch.php"
    subprocess.run(
        ["docker", "cp", str(php), f"{WP_DOCKER}:/tmp/wp_products_watch.php"],
        check=True,
        timeout=30,
    )
    out = docker_exec("wp eval-file /tmp/wp_products_watch.php --allow-root")
    return json.loads(out)


def apply_sync(payload: dict, dry_run: bool) -> dict:
    local_path = SCRIPT_DIR / "watch_sync_payload.json"
    local_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    if dry_run:
        return {
            "dry_run": True,
            "updated": len(payload.get("update", [])),
            "outofstock": 0,
        }
    payload_path = "/tmp/watch_sync_payload.json"
    subprocess.run(
        ["docker", "cp", str(local_path), f"{WP_DOCKER}:{payload_path}"],
        check=True,
        timeout=30,
    )
    apply_php = SCRIPT_DIR / "wp_apply_product_sync.php"
    subprocess.run(
        ["docker", "cp", str(apply_php), f"{WP_DOCKER}:/tmp/wp_apply_product_sync.php"],
        check=True,
        timeout=30,
    )
    out = subprocess.run(
        [
            "docker",
            "exec",
            "-e",
            f"SYNC_PAYLOAD_FILE={payload_path}",
            WP_DOCKER,
            "wp",
            "eval-file",
            "/tmp/wp_apply_product_sync.php",
            "--allow-root",
        ],
        capture_output=True,
        text=True,
        timeout=180,
    )
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip() or out.stdout.strip())
    docker_exec("wp cache flush --allow-root", timeout=60)
    return json.loads(out.stdout.strip())


def pick_wp_for_item(
    item: dict, wp_by_key: dict[str, list[dict]], used: set[int]
) -> dict | None:
    key = item["match_key"]
    exact = [p for p in wp_by_key.get(key, []) if p["id"] not in used]
    if exact:
        return sorted(exact, key=lambda x: x["id"])[0]

    series = series_token(key)
    prefix = []
    for wp_key, rows in wp_by_key.items():
        if series and series_token(wp_key) != series:
            continue
        if wp_key.startswith(key) or key.startswith(wp_key):
            for row in rows:
                if row["id"] not in used:
                    prefix.append((len(wp_key), row))
    if prefix:
        prefix.sort(key=lambda x: (x[0], x[1]["id"]))
        return prefix[0][1]

    wp_tokens = set(key.split())
    best = None
    best_score = 0
    for wp_key, rows in wp_by_key.items():
        if series and series_token(wp_key) != series:
            continue
        score = len(wp_tokens & set(wp_key.split()))
        if score < 3 or score <= best_score:
            continue
        free = [r for r in rows if r["id"] not in used]
        if not free:
            continue
        best_score = score
        best = sorted(free, key=lambda x: x["id"])[0]
    return best


def build_sync_plan(catalog: dict[str, dict], wp_products: list[dict]) -> dict:
    wp_by_key: dict[str, list[dict]] = {}
    for p in wp_products:
        key = wp_name_to_dedup(p["name"])
        wp_by_key.setdefault(key, []).append(p)

    used: set[int] = set()
    update_by_id: dict[int, dict] = {}
    matched = 0

    for key, item in catalog.items():
        wp = pick_wp_for_item(item, wp_by_key, used)
        if not wp:
            log.warning("No WP match for %s (%s)", key, item["source_line"][:90])
            continue
        # Ultra 4 not in retail Dest yet — do not restock/overwrite from channel
        wp_name = (wp.get("name") or "").lower()
        if re.search(r"ultra\s*4", wp_name) or re.search(r"ultra\s*4", key):
            log.info(
                "Skip Ultra 4 channel update: #%s %s",
                wp["id"],
                (wp.get("name") or "")[:70],
            )
            continue
        used.add(wp["id"])
        matched += 1
        changes: dict = {"id": wp["id"]}
        changed = False
        if int(wp.get("price") or 0) != item["price"]:
            changes["price"] = item["price"]
            changed = True
        if wp.get("stock_status") != "instock":
            changes["stock_status"] = "instock"
            changed = True
        if changed:
            update_by_id[wp["id"]] = changes

    outofstock: list[int] = []
    for p in wp_products:
        if p["id"] in used:
            continue
        name = (p.get("name") or "").lower()
        if not name.startswith("apple watch"):
            continue
        if p.get("stock_status") == "outofstock":
            continue
        outofstock.append(p["id"])
        log.info("OOS (not in channel): #%s %s", p["id"], (p.get("name") or "")[:70])

    log.info(
        "Matched %d / %d channel keys to WP; update=%d outofstock=%d",
        matched,
        len(catalog),
        len(update_by_id),
        len(outofstock),
    )
    update = [update_by_id[pid] for pid in sorted(update_by_id)]
    return {
        "category_id": WATCH_CATEGORY_ID,
        "create": [],
        "update": update,
        "outofstock": outofstock,
    }


def run(dry_run: bool) -> dict:
    token = load_bot_token()
    texts: list[str] = []
    for mid in MSG_WATCH_IDS:
        try:
            text = fetch_channel_message_text(token, DEST_ID, mid)
            texts.append(text)
            log.info("fetched msg %s chars=%s head=%s", mid, len(text), text.split("\n", 1)[0][:60])
        except Exception as e:
            err = str(e)
            if "protected content" in err.lower():
                raise SystemExit(
                    "Channel Protect Content is ON — turn it off for Deviceme.ru_ price"
                ) from e
            log.warning("skip msg %s: %s", mid, e)

    if not texts:
        raise SystemExit("No Watch posts readable")

    items: list[dict] = []
    for text in texts:
        items.extend(parse_channel_post(text))
    catalog = merge_catalog(items)
    log.info("Channel items parsed: %d unique keys", len(catalog))

    wp_products = get_wp_watch_products()
    payload = build_sync_plan(catalog, wp_products)
    log.info(
        "Plan: update=%d outofstock=%d",
        len(payload["update"]),
        len(payload["outofstock"]),
    )
    for row in payload["update"][:15]:
        log.info("  UPD #%s -> %s", row["id"], row["price"])

    result = apply_sync(payload, dry_run=dry_run)
    log.info("Apply result: %s", result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if not args.dry_run and not args.apply:
        parser.error("Use --dry-run or --apply")
    run(dry_run=args.dry_run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
