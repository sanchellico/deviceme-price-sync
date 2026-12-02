#!/usr/bin/env python3
"""
Sync iPhone prices from DeviceMe retail Telegram channel to WooCommerce.

Uses Bot API via Cloudflare proxy (no Telethon / MTProto).
Requires @Avito_pushing_bot as channel admin.
If channel has «Protect content», temporarily disable it so copyMessage returns text.
"""
from __future__ import annotations

import argparse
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

from channel_posts import (
    DEST_ID,
    MSG_IPHONE_13_14,
    MSG_IPHONE_15,
    MSG_IPHONE_16,
    MSG_IPHONE_17,
    MSG_IPHONE_18,
    MSG_IPHONE_IDS,
)
from channel_sync_common import fetch_channel_message_text, load_bot_token, tg_api
from iphone_catalog_backfill import enrich_iphone_catalog_payload
from iphone_matching import infer_channel_sim, iphone_match_key, sim_priority
from product_descriptions import build_attributes

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("sync_iphone")

WP_DOCKER = os.environ.get("WP_DOCKER", "deviceme-wp")
IPHONE_CATEGORY_ID = 16

# e.g. "17 Pro Max 256GB Orange 🇯🇵111.200" or "... 🇬🇧 142.600"
PRICE_RE = re.compile(
    r"(?:[\U0001F1E0-\U0001F1FF]{2}|[\s—–-])"
    r"\s*"
    r"(\d{1,3}[.\s]\d{3}|\d{5,6})"
    r"(?:\s*(?:₽|руб\.?))?\s*$",
    re.I,
)
HEADER_RE = re.compile(r"^\*{0,2}\s*iPhone\b", re.I)
SKIP_RE = re.compile(
    r"^(➖|▬|#|@|https?://|📋|🆕|меню|trade|аксессуар|watch|airpods|ipad|mac|"
    r"🇺🇸🇯🇵|🇪🇺🇦🇺|🇨🇳)",
    re.I,
)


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
    if 15_000 <= val <= 2_000_000:
        return val
    return None


def strip_price_from_line(line: str) -> tuple[str, int | None]:
    clean = line.replace("**", "")
    m = PRICE_RE.search(clean)
    if not m:
        nums = list(re.finditer(r"\b(\d{1,3}[.\s]\d{3}|\d{5,6})\b", clean))
        if not nums:
            return line.strip(), None
        m = nums[-1]
    price = parse_price_token(m.group(1))
    model_part = clean[: m.start()].strip(" —–-|")
    model_part = re.sub(r"[\U0001F1E0-\U0001F1FF]{2}", "", model_part)
    model_part = re.sub(r"\s*\+\s*$", "", model_part)
    model_part = re.sub(r"\s+", " ", model_part).strip(" +")
    return model_part, price


def normalize_channel_model_name(section: str, fragment: str) -> str:
    section = re.sub(r"^\*\*|\*\*$", "", section).strip()
    fragment = fragment.strip(" -—|")
    fragment = re.sub(r"^iPhone\s+", "", fragment, flags=re.I)
    if not fragment:
        return section
    if re.match(r"^iPhone\b", fragment, re.I):
        return fragment
    if re.match(r"^\d", fragment):
        return f"iPhone {fragment}"
    base = re.sub(r"^iPhone\s+", "", section, flags=re.I)
    if fragment.lower().startswith(base.lower()):
        return f"iPhone {fragment}"
    return f"{section} {fragment}".replace("  ", " ").strip()



def expand_iphone18_name(name: str) -> str:
    """Normalize iPhone 18 color naming for the site catalog."""
    if re.search(r"\b18\s+Pro\b", name, re.I):
        name = re.sub(r"\bBurg\b", "Burgundy", name, flags=re.I)
        name = re.sub(r"\bburgundy\b", "Burgundy", name, flags=re.I)
    name = re.sub(r"\b(\d+)\s*tb\b", lambda m: f"{m.group(1)}TB", name, flags=re.I)
    name = re.sub(r"\b(\d+)\s*gb\b", lambda m: f"{m.group(1)}GB", name, flags=re.I)
    return name


def sim_display_suffix(sim: str) -> str:
    if sim == "esim":
        return " eSim"
    if sim == "dualsim":
        return " dualSim"
    return ""


def is_iphone18_item(name: str) -> bool:
    return bool(re.search(r"\biphone\s+18\b", name or "", re.I))


def make_create_sku(match_key: str) -> str:
    import hashlib
    model, sim = (match_key.split("|", 1) + [""])[:2]
    clean = re.sub(r"[^a-z0-9]+", "-", f"{model}-{sim}".lower()).strip("-")
    sku = f"iphone-{clean}"
    if len(sku) > 58:
        suffix = hashlib.md5(match_key.encode()).hexdigest()[:6]
        sku = f"{sku[:50]}-{suffix}"
    return sku


IPHONE18_DESC = (
    "iPhone 18 — новейшая линейка Apple.\n\n"
    "• Оригинальная техника Apple\n"
    "• Официальная гарантия\n"
    "• Доставка по России\n"
    "• Цена обновляется автоматически\n\n"
    "Заказ: @deviceme_ru"
)


def parse_channel_post(text: str) -> list[dict]:
    items: list[dict] = []
    section = ""
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or SKIP_RE.match(line):
            continue
        if HEADER_RE.match(line):
            section = re.sub(r"^\*\*|\*\*$", "", line).strip()
            continue
        if not section:
            continue
        model_part, price = strip_price_from_line(line)
        if price is None:
            continue
        if not model_part:
            model_part = section
        name = normalize_channel_model_name(section, model_part)
        name = expand_iphone18_name(name)
        if "iphone" not in name.lower():
            continue
        sim = infer_channel_sim(line)
        display_name = name + sim_display_suffix(sim)
        # Avoid double eSim if already in fragment
        if sim == "esim" and re.search(r"\besim\b", name, re.I):
            display_name = name
        key = iphone_match_key(display_name, sim)
        items.append(
            {
                "name": display_name,
                "price": price,
                "sim": sim,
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
        if not cur:
            catalog[key] = item
            continue
        if item["price"] < cur["price"]:
            catalog[key] = item
        elif item["price"] == cur["price"] and sim_priority(item["sim"]) < sim_priority(
            cur["sim"]
        ):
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


def get_wp_iphone_products() -> list[dict]:
    php = SCRIPT_DIR / "wp_products_iphone.php"
    subprocess.run(
        ["docker", "cp", str(php), f"{WP_DOCKER}:/tmp/wp_products_iphone.php"],
        check=True,
        timeout=30,
    )
    out = docker_exec("wp eval-file /tmp/wp_products_iphone.php --allow-root")
    return json.loads(out)


def apply_sync(payload: dict, dry_run: bool) -> dict:
    local_path = SCRIPT_DIR / "iphone_sync_payload.json"
    local_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    if dry_run:
        return {
            "dry_run": True,
            "created": len(payload.get("create", [])),
            "updated": len(payload.get("update", [])),
            "outofstock": len(payload.get("outofstock", [])),
        }
    payload_path = "/tmp/iphone_sync_payload.json"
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


def build_sync_plan(catalog: dict[str, dict], wp_products: list[dict]) -> dict:
    wp_by_key: dict[str, list[dict]] = {}
    for p in wp_products:
        key = iphone_match_key(p["name"])
        wp_by_key.setdefault(key, []).append(p)

    matched_wp_ids: set[int] = set()
    matched_catalog_keys: set[str] = set()
    update_by_id: dict[int, dict] = {}

    # Pass 1: exact match_key only
    unmatched_catalog: list[tuple[str, dict]] = []
    for key, item in catalog.items():
        candidates = [p for p in wp_by_key.get(key, []) if p["id"] not in matched_wp_ids]
        if not candidates:
            unmatched_catalog.append((key, item))
            continue
        wp = sorted(candidates, key=lambda x: x["id"])[0]
        matched_wp_ids.add(wp["id"])
        matched_catalog_keys.add(key)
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

    # Pass 2: soft fallback for leftover catalog rows → leftover WP cards
    create_candidates: list[tuple[str, dict]] = []
    for key, item in unmatched_catalog:
        model = key.split("|", 1)[0]
        sim = key.split("|", 1)[1] if "|" in key else ""
        candidates = []
        for wp_key, rows in wp_by_key.items():
            if not wp_key.startswith(model + "|"):
                continue
            wp_sim = wp_key.split("|", 1)[1]
            if sim and wp_sim and sim != wp_sim:
                continue
            for row in rows:
                if row["id"] not in matched_wp_ids:
                    candidates.append(row)
        if not candidates:
            create_candidates.append((key, item))
            continue
        wp = sorted(candidates, key=lambda x: x["id"])[0]
        matched_wp_ids.add(wp["id"])
        matched_catalog_keys.add(key)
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

    update = [update_by_id[pid] for pid in sorted(update_by_id)]

    # Auto-create missing iPhone 18 cards from the retail channel post.
    create = []
    for key, item in create_candidates:
        if key in matched_catalog_keys:
            continue
        if not is_iphone18_item(item["name"]):
            log.warning("No WP match for %s (%s)", key, item["source_line"][:80])
            continue
        price = int(item["price"])
        name = item["name"]
        row = {
            "name": name,
            "sku": make_create_sku(key),
            "price": price,
            "short_description": (
                f"{name}. Оригинал Apple, гарантия, доставка по РФ."
            ),
            "description": IPHONE18_DESC,
            "stock_status": "instock",
            "match_key": key,
            "attributes": build_attributes(name, {}),
        }
        create.append(row)

    # Site cards without a matching line in Telegram price channel → out of stock.
    outofstock: list[int] = []
    for p in wp_products:
        if p["id"] in matched_wp_ids:
            continue
        name = (p.get("name") or "").lower()
        if "iphone" not in name:
            continue
        if p.get("stock_status") == "outofstock":
            continue
        outofstock.append(p["id"])
        log.info("OOS (not in channel): #%s %s", p["id"], (p.get("name") or "")[:70])

    return {
        "category_id": IPHONE_CATEGORY_ID,
        "create": create,
        "update": update,
        "outofstock": outofstock,
    }

def fetch_texts(token: str) -> list[str]:
    texts: list[str] = []
    tried: set[int] = set()
    for mid in [
        MSG_IPHONE_18,
        MSG_IPHONE_17,
        MSG_IPHONE_16,
        MSG_IPHONE_15,
        MSG_IPHONE_13_14,
        *MSG_IPHONE_IDS,
    ]:
        if mid in tried:
            continue
        tried.add(mid)
        try:
            text = fetch_channel_message_text(token, DEST_ID, mid)
        except SystemExit as e:
            if "Protect Content" in str(e):
                raise
            log.warning("skip msg %s: %s", mid, e)
            continue
        except Exception as e:
            err = str(e)
            if "protected content" in err.lower():
                raise SystemExit(
                    "Channel has Protect Content enabled. "
                    "In Telegram: Deviceme.ru_ price → Manage → "
                    "Restrict saving content / Запрет копирования → OFF, "
                    "then write «снял» — re-run sync."
                ) from e
            log.warning("skip msg %s: %s", mid, e)
            continue
        head = (text.split("\n", 1)[0] if text else "").lower()
        if "iphone 18" in head or "iphone 17" in head or "iphone 16" in head or "iphone" in text[:200].lower():
            texts.append(text)
            log.info("fetched msg %s chars=%s head=%s", mid, len(text), head[:60])
    # dedupe identical bodies
    uniq: list[str] = []
    seen: set[str] = set()
    for t in texts:
        key = t[:200]
        if key in seen:
            continue
        seen.add(key)
        uniq.append(t)
    return uniq


def run(dry_run: bool) -> dict:
    token = load_bot_token()
    me = tg_api(token, "getMe")
    if not me.get("ok"):
        raise SystemExit(f"getMe failed: {me}")
    log.info("bot @%s", (me.get("result") or {}).get("username"))

    chat = tg_api(token, "getChat", chat_id=DEST_ID)
    if not chat.get("ok"):
        raise SystemExit(f"getChat failed: {chat.get('description')}")
    log.info("channel: %s", (chat.get("result") or {}).get("title"))

    texts = fetch_texts(token)
    if not texts:
        raise SystemExit("No iPhone price posts readable")

    items: list[dict] = []
    for text in texts:
        items.extend(parse_channel_post(text))
    catalog = merge_catalog(items)
    log.info("Channel items parsed: %d unique keys", len(catalog))

    wp_products = get_wp_iphone_products()
    payload = build_sync_plan(catalog, wp_products)

    try:
        stats = enrich_iphone_catalog_payload(
            payload, wp_products, only_iphone18=True
        )
        log.info("iPhone 18 Pro catalog backfill: %s", stats)
    except Exception as e:
        log.warning("iPhone catalog backfill: %s", e)

    # Attach subcategory / attributes for newly created iPhone 18 products
    if payload.get("create"):
        sys.path.insert(0, "/root/price_bot")
        from taxonomy_sync import enrich_sync_items  # noqa: WPS433
        import json as _json
        import subprocess as _sp

        def _local_subcat_map() -> dict:
            php = "/root/price_bot/wp_subcategory_map.php"
            _sp.run(
                ["docker", "cp", php, f"{WP_DOCKER}:/tmp/wp_subcategory_map.php"],
                check=True,
                timeout=30,
            )
            out = docker_exec("wp eval-file /tmp/wp_subcategory_map.php --allow-root")
            return _json.loads(out)

        try:
            subcat_map = _local_subcat_map()
            enrich_sync_items(
                payload["create"], payload.get("update") or [], "iphone", IPHONE_CATEGORY_ID, subcat_map
            )
        except Exception as e:
            log.warning("taxonomy enrich failed: %s", e)

    log.info(
        "Plan: create=%d update=%d outofstock=%d",
        len(payload.get("create") or []),
        len(payload["update"]),
        len(payload["outofstock"]),
    )
    for row in (payload.get("create") or [])[:20]:
        log.info("  NEW %s | %s", row.get("name", "")[:60], row.get("price"))
    for row in payload["update"][:20]:
        if "price" in row:
            log.info("  UPD #%s -> %s", row["id"], row["price"])
        else:
            log.info("  UPD #%s fields=%s", row["id"], list(row.keys()))

    # Highlight Orange eSIM #12 if present
    for row in payload["update"]:
        if row["id"] == 12 and "price" in row:
            log.info("Orange eSIM #12 will become %s", row["price"])

    result = apply_sync(payload, dry_run=dry_run)
    log.info("Apply result: %s", result)

    # After creating iPhone 18 cards — pull images from pitergsm.ru
    created_ids = result.get("created_ids") or []
    if (not dry_run) and created_ids:
        try:
            import subprocess as _sp

            log.info("Enriching %d new products with pitergsm images...", len(created_ids))
            cmd = [
                "/root/price_bot/venv/bin/python",
                "/root/price_bot/enrich_iphone_from_pitergsm.py",
                "--edit-images",
                "--name-contains",
                "iPhone 18",
            ]
            # Script has no multi-id filter; name-contains covers new gen cards.
            env = dict(**__import__("os").environ)
            env["WP_LOCAL_DOCKER"] = "1"
            r = _sp.run(cmd, capture_output=True, text=True, timeout=1800, env=env)
            if r.returncode != 0:
                log.warning("pitergsm enrich failed: %s", (r.stderr or r.stdout)[-500:])
            else:
                log.info("pitergsm enrich done: %s", (r.stdout or "")[-300:])
        except Exception as e:
            log.warning("pitergsm enrich hook error: %s", e)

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
