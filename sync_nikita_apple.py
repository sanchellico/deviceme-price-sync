#!/usr/bin/env python3
"""
Sync stock from Telegram channel «Nikita’s Apple» → WooCommerce (deviceme.ru).

- Parse latest «Наличие» post (qty + model + price).
- If a card is missing on the site → create it (sku kind-key, no vendor prefix).
- Matched existing cards → restock (instock).
- Sync-owned cards (state file) absent from today's list → qty 0 / outofstock.

Wholesale Nikita price → site via channel_to_site_price (+4%, round up 100).
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import logging
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from channel_sync_common import apply_product_sync, get_wp_products  # noqa: E402
from iphone_catalog_backfill import (  # noqa: E402
    attach_create_item_images,
    build_iphone_image_donors,
    enrich_iphone_catalog_payload,
)
from iphone_matching import infer_channel_sim, iphone_match_key  # noqa: E402
from product_descriptions import build_attributes  # noqa: E402
from tg_proxy import telethon_proxy  # noqa: E402
from telethon import TelegramClient  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("sync_nikita")

API_ID = 30002618
API_HASH = "c51c73ce98cfa1355b19ef9c0eb6bac0"
SESSION_PATH = "/root/price_bot/price_updater_session"
NIKITA_APPLE_ID = -1002024635839


def channel_to_site_price(channel_price: int) -> int:
    """Wholesale → site: +4%, round up to 100 (same as price_bot.wp_pricing)."""
    import math

    return math.ceil(int(channel_price) * 1.04 / 100) * 100

WP_DOCKER = os.environ.get("WP_DOCKER", "deviceme-wp")
STATE_PATH = SCRIPT_DIR / "state" / "nikita_owned_ids.json"
PAYLOAD_PATH = SCRIPT_DIR / "nikita_sync_payload.json"

CAT_IPHONE = 16
CAT_IPAD = 17
CAT_AIRPODS = 18
CAT_MAC = 19
CAT_WATCH = 20

LINE_RE = re.compile(
    r"^(?P<qty>\d+)\s*шт\.?\s+(?P<body>.+?)\s*[-—–]\s*"
    r"(?P<price>\d{1,3}(?:[.\s]\d{3})+|\d{4,7})\s*₽?",
    re.I,
)

COLOR_MAP = {
    "glacier": "Blue",
    "cosmic orange": "Orange",
    "burgundy": "Burgundy",
    "burg": "Burgundy",
}


GENERIC_DESC = (
    "Оригинальная техника Apple.\n\n"
    "• Официальная гарантия\n"
    "• Доставка по России\n"
    "• Цена и наличие обновляются автоматически\n\n"
    "Заказ: @deviceme_ru"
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
    if 1_000 <= val <= 2_000_000:
        return val
    return None


def _norm_colors(text: str) -> str:
    out = text
    for src, dst in COLOR_MAP.items():
        out = re.sub(rf"\b{re.escape(src)}\b", dst, out, flags=re.I)
    return out


def classify_body(body: str) -> str | None:
    t = body.lower()
    if "airpods" in t:
        return "airpods"
    if re.search(r"\b(aw|apple\s*watch|watch)\b", t) or t.startswith("aw "):
        return "watch"
    if "ipad" in t:
        return "ipad"
    if "macbook" in t or re.search(r"\bmac\s*mini\b", t) or t.startswith("imac"):
        return "mac"
    if re.search(r"\b(1[3-8]|duo)\b", t) or "iphone" in t:
        return "iphone"
    return None


def format_iphone_name(body: str) -> tuple[str, str]:
    t = body
    t = re.sub(
        r"\bLL/A\b|\bZA/A\b|\bQN/A\b|\bHN/A\b|\bJ/\s*|\bJ\b(?=\s|$)",
        "",
        t,
        flags=re.I,
    )
    t = re.sub(r"\bNano\s*Sim\s*\+\s*E-?Sim\b", "nano+esim", t, flags=re.I)
    t = re.sub(r"\bE-?Sim\b", "eSim", t, flags=re.I)
    t = _norm_colors(t)
    t = re.sub(r"\b(\d+)\s*GB\b", lambda m: f"{m.group(1)}GB", t, flags=re.I)
    t = re.sub(r"\b(\d+)\s*TB\b", lambda m: f"{m.group(1)}TB", t, flags=re.I)
    t = re.sub(r"[\U0001F1E0-\U0001F1FF]{2}", "", t)
    t = re.sub(r"\s+", " ", t).strip(" -—")
    if not re.match(r"^iPhone\b", t, re.I):
        t = f"iPhone {t}"
    t = re.sub(r"\bnano\+esim\b", "", t, flags=re.I)
    t = re.sub(r"\s+", " ", t).strip(" /")
    sim = infer_channel_sim(body)
    if sim == "esim" and not re.search(r"\besim\b", t, re.I):
        t = f"{t} eSim"
    elif sim == "sim+esim":
        t = re.sub(r"\s*eSim\b", "", t, flags=re.I).strip()
    key = iphone_match_key(t, sim)
    # Site cards for 15–18 often omit SIM in the title → empty sim key.
    # Treat empty as sim+esim so we don't spawn duplicates.
    model, sim_key = (key.split("|", 1) + [""])[:2]
    if not sim_key:
        sim_key = "sim+esim"
        key = f"{model}|{sim_key}"
    return t, key


def format_airpods_name(body: str) -> tuple[str, str]:
    t = re.sub(r"\bHN/A\b|\bZA/A\b|\bLL/A\b", "", body, flags=re.I)
    t = re.sub(r"[\U0001F1E0-\U0001F1FF]{2}", "", t)
    t = re.sub(r"\s+", " ", t).strip(" -—")
    if not t.lower().startswith("airpods"):
        t = f"AirPods {t}"
    # key compatible with sync_other airpods_price_key
    low = t.lower()
    if re.search(r"airpods\s*5", low):
        if re.search(r"\bwireless\b", low):
            key = "5wireless"
            name = "AirPods 5 Wireless"
        else:
            key = "5"
            name = "AirPods 5"
    elif re.search(r"airpods\s*4", low) and "anc" in low:
        key = "4anc"
        name = "AirPods 4 ANC"
    elif re.search(r"airpods\s*4", low):
        key = "4"
        name = "AirPods 4"
    elif "pro" in low:
        key = "pro3" if "3" in low else "pro2"
        name = t
    else:
        key = "other"
        name = t
    return name, key


def format_watch_name(body: str) -> tuple[str, str]:
    t = body
    t = re.sub(r"^AW\b", "Apple Watch", t, flags=re.I)
    t = re.sub(r"\bSE\s*2025\b", "SE 3 2025", t, flags=re.I)
    t = re.sub(r"\bMM\b", "mm", t)
    t = re.sub(r"\bCase\b", "case", t, flags=re.I)
    t = re.sub(r"\bSport\s+Band\b", "sport band", t, flags=re.I)
    t = re.sub(r"\bLL/A\b|\bZA/A\b", "", t, flags=re.I)
    t = re.sub(r"[\U0001F1E0-\U0001F1FF]{2}", "", t)
    t = re.sub(r"\s+", " ", t).strip(" -—")
    if not t.lower().startswith("apple watch"):
        t = f"Apple Watch {t}"
    # coarse key: model|size|color|band_size
    low = t.lower()
    size = ""
    m = re.search(r"\b(40|41|42|44|45|46|49)\s*mm\b", low)
    if m:
        size = m.group(1)
    color = ""
    for c in ("midnight", "starlight", "black", "silver", "natural", "gold", "rose"):
        if c in low:
            color = c
            break
    band = "s/m" if "s/m" in low else ("m/l" if "m/l" in low else "")
    model = "se3" if "se" in low else ("ultra" if "ultra" in low else "watch")
    key = "|".join(x for x in (model, size, color, band) if x)
    return t, key


def format_ipad_name(body: str) -> tuple[str, str]:
    t = re.sub(r"\bLL/A\b|\bZA/A\b", "", body, flags=re.I)
    t = re.sub(r"[\U0001F1E0-\U0001F1FF]{2}", "", t)
    t = re.sub(r"\b(\d+)\s*GB\b", lambda m: f"{m.group(1)}GB", t, flags=re.I)
    t = re.sub(r"\s+", " ", t).strip(" -—")
    if not t.lower().startswith("ipad"):
        t = f"iPad {t}"
    low = t.lower()
    storage = ""
    m = re.search(r"\b(\d+)gb\b", low)
    if m:
        storage = f"{m.group(1)}gb"
    color = ""
    for c in ("blue", "silver", "pink", "yellow", "starlight", "space gray", "gray"):
        if c in low:
            color = c
            break
    conn = "wifi" if "wi-fi" in low or "wifi" in low else "wifi"
    line = "base11" if "2025" in low else "base"
    key = "|".join(x for x in (line, storage, color, conn) if x)
    # site-friendly name
    name = re.sub(r"\b2025\b", "11 (2025)", t, count=1) if "2025" in t else t
    return name, key


def format_mac_name(body: str) -> tuple[str, str]:
    t = body
    t = t.replace("’’", '"').replace("''", '"').replace("′′", '"')
    t = re.sub(r"(\d+)[\"'′]\s*", r"\1 ", t)
    t = re.sub(r"\b[A-Z]{2,5}\d{1,2}\b", "", t)  # MHFE4 / MGEA4 / …
    t = re.sub(r"\bLL/A\b|\bZA/A\b", "", t, flags=re.I)
    t = re.sub(r"[\U0001F1E0-\U0001F1FF]{2}", "", t)
    t = re.sub(r"\b(\d+)GB/(\d+)GB\b", r"\1/\2GB", t, flags=re.I)
    t = re.sub(r"\b(\d+)GB/(\d+)TB\b", r"\1/\2TB", t, flags=re.I)
    t = re.sub(r"\s+", " ", t).strip(" -—")
    if "neo" in t.lower() and "a18" not in t.lower():
        t = re.sub(r"(MacBook Neo\s+\d+\s+\d{4})", r"\1 A18 Pro", t, flags=re.I)
        if "A18" not in t:
            t = re.sub(r"(MacBook Neo\b)", r"\1 A18 Pro", t, flags=re.I)
    # normalize storage form for site: 8/512GB
    t = re.sub(r"\b8GB/512GB\b", "8/512GB", t, flags=re.I)
    t = re.sub(r"\b8GB/256GB\b", "8/256GB", t, flags=re.I)
    t = re.sub(r"\b24GB/1TB\b", "24/1TB", t, flags=re.I)
    low = t.lower()
    color = ""
    for c in ("indigo", "citrus", "blush", "silver", "space black", "black", "starlight"):
        if c in low:
            color = c
            break
    storage = ""
    m = re.search(r"\b(\d+)\s*/\s*(\d+)\s*(gb|tb)?\b", low)
    if m:
        unit = (m.group(3) or "gb").lower()
        storage = f"{m.group(1)}/{m.group(2)}{unit}"
    line = "neo13" if "neo" in low else ("pro16" if "pro" in low and "16" in low else "mac")
    key = "|".join(x for x in (line, storage, color) if x)
    # Prefer site-like Neo naming
    if "neo" in low:
        name = re.sub(
            r"MacBook Neo\s*(?:13\s*)?(?:’’|\"|'')?\s*(?:2026\s*)?(?:A18 Pro\s*)?",
            "MacBook Neo 13 A18 Pro ",
            t,
            flags=re.I,
        )
        name = re.sub(r"\s+", " ", name).strip()
    else:
        name = t
    return name, key


FORMATTERS = {
    # kind: (formatter, category_id, category_slug)
    "iphone": (format_iphone_name, CAT_IPHONE, "iphone"),
    "airpods": (format_airpods_name, CAT_AIRPODS, "airpods"),
    "watch": (format_watch_name, CAT_WATCH, "aw"),
    "ipad": (format_ipad_name, CAT_IPAD, "ipad"),
    "mac": (format_mac_name, CAT_MAC, "mac"),
}


def parse_nikita_text(text: str) -> list[dict]:
    items: list[dict] = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("от ") or "для заказа" in line.lower():
            continue
        m = LINE_RE.match(line)
        if not m:
            continue
        qty = int(m.group("qty"))
        body = m.group("body").strip()
        price = parse_price_token(m.group("price"))
        if price is None or qty <= 0:
            continue
        kind = classify_body(body)
        if not kind:
            log.info("skip unknown: %s", line[:80])
            continue
        fmt, cat_id, _php = FORMATTERS[kind]
        name, key = fmt(body)
        if not key:
            continue
        site_price = channel_to_site_price(price)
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
                "source_line": line,
            }
        )
    return items


async def fetch_nikita_availability() -> str | None:
    os.environ.setdefault("TG_PROXY", "socks5://127.0.0.1:9050")
    client = TelegramClient(
        SESSION_PATH, API_ID, API_HASH, proxy=telethon_proxy()
    )
    await client.connect()
    try:
        if not await client.is_user_authorized():
            log.error("Nikita sync: Telethon session not authorized")
            return None
        entity = await client.get_entity(NIKITA_APPLE_ID)
        async for msg in client.iter_messages(entity, limit=20):
            text = msg.message or ""
            if re.search(r"наличи", text, re.I) and "шт." in text.lower():
                log.info(
                    "Nikita post #%s date=%s chars=%s",
                    msg.id,
                    msg.date,
                    len(text),
                )
                return text
        log.warning("Nikita sync: no availability post in last 20 messages (skipped)")
        return None
    finally:
        await client.disconnect()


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


def load_wp_products(category_slug: str) -> list[dict]:
    """Load WP products via WP_Query (wc_get_products misses some published cards)."""
    php = f"""<?php
$q = new WP_Query(array(
    'post_type' => 'product',
    'post_status' => 'publish',
    'posts_per_page' => -1,
    'fields' => 'ids',
    'tax_query' => array(array(
        'taxonomy' => 'product_cat',
        'field' => 'slug',
        'terms' => array('{category_slug}'),
        'include_children' => true,
    )),
));
$out = array();
foreach ($q->posts as $id) {{
    $product = wc_get_product($id);
    if (!$product) {{
        continue;
    }}
    $out[] = array(
        'id' => (int) $id,
        'name' => $product->get_name(),
        'sku' => $product->get_sku(),
        'price' => (int) $product->get_price(),
        'stock_status' => $product->get_stock_status(),
        'stock_quantity' => $product->get_stock_quantity(),
    );
}}
echo json_encode($out, JSON_UNESCAPED_UNICODE);
"""
    local = SCRIPT_DIR / f"_nikita_load_{category_slug}.php"
    local.write_text(php, encoding="utf-8")
    remote = f"/tmp/_nikita_load_{category_slug}.php"
    subprocess.run(
        ["docker", "cp", str(local), f"{WP_DOCKER}:{remote}"],
        check=True,
        timeout=30,
    )
    out = docker_exec(f"wp eval-file {remote} --allow-root")
    return json.loads(out)


def product_key(kind: str, name: str) -> str:
    if kind == "iphone":
        key = iphone_match_key(name)
        model, sim_key = (key.split("|", 1) + [""])[:2]
        if not sim_key:
            sim_key = "sim+esim"
            key = f"{model}|{sim_key}"
        return f"{kind}:{key}"
    if kind == "airpods":
        _n, key = format_airpods_name(name)
        return f"{kind}:{key}"
    if kind == "watch":
        _n2, key2 = format_watch_name(name)
        return f"{kind}:{key2}"
    if kind == "ipad":
        _n, key = format_ipad_name(name)
        return f"{kind}:{key}"
    if kind == "mac":
        _n, key = format_mac_name(name)
        return f"{kind}:{key}"
    return f"{kind}:"


def make_sku(kind: str, key: str) -> str:
    clean = re.sub(r"[^a-z0-9]+", "-", f"{kind}-{key}".lower()).strip("-")
    sku = clean
    if len(sku) > 58:
        suffix = hashlib.md5(key.encode()).hexdigest()[:6]
        sku = f"{sku[:50]}-{suffix}"
    return sku


def load_owned_ids() -> set[int]:
    if not STATE_PATH.exists():
        return set()
    try:
        data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        return {int(x) for x in data.get("ids", [])}
    except Exception:
        return set()


def save_owned_ids(ids: set[int]) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(
        json.dumps(
            {
                "ids": sorted(ids),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def build_plans(items: list[dict], tag: str = "nikita") -> tuple[dict[int, dict], set[int]]:
    """Return payloads by category_id and set of matched WP ids (any source)."""
    by_kind: dict[str, list[dict]] = {}
    for it in items:
        by_kind.setdefault(it["kind"], []).append(it)

    payloads: dict[int, dict] = {}
    matched_ids: set[int] = set()
    owned = load_owned_ids()
    newly_owned: set[int] = set()

    for kind, kind_items in by_kind.items():
        _fmt, cat_id, cat_slug = FORMATTERS[kind]
        wp_products = load_wp_products(cat_slug)
        log.info("[%s] WP products loaded: %d", kind, len(wp_products))
        wp_by_key: dict[str, list[dict]] = {}
        for p in wp_products:
            k = product_key(kind, p.get("name") or "")
            if k.endswith(":"):
                continue
            wp_by_key.setdefault(k, []).append(p)

        catalog: dict[str, dict] = {}
        for it in kind_items:
            cur = catalog.get(it["match_key"])
            if not cur or it["price"] < cur["price"]:
                catalog[it["match_key"]] = it

        used: set[int] = set()
        updates: list[dict] = []
        create: list[dict] = []
        iphone_donors: dict[str, dict] = {}
        if kind == "iphone":
            iphone_donors = build_iphone_image_donors(wp_products)

        def soft_iphone_cands(match_key: str) -> list[dict]:
            """Same model, any/empty sim — avoid duplicate iPhone cards."""
            if kind != "iphone":
                return []
            raw = match_key.split(":", 1)[-1]
            model = raw.split("|", 1)[0]
            out = []
            for wp_key, rows in wp_by_key.items():
                wp_raw = wp_key.split(":", 1)[-1]
                wp_model = wp_raw.split("|", 1)[0]
                if wp_model != model:
                    continue
                for row in rows:
                    if row["id"] not in used:
                        out.append(row)
            return out

        for key, it in catalog.items():
            cands = [p for p in wp_by_key.get(key, []) if p["id"] not in used]
            if not cands:
                cands = soft_iphone_cands(key)
            if cands:
                # Prefer sync-owned card, else oldest id
                cands.sort(
                    key=lambda p: (
                        0 if p["id"] in owned else 1,
                        p["id"],
                    )
                )
                wp = cands[0]
                used.add(wp["id"])
                matched_ids.add(wp["id"])
                upd: dict = {"id": wp["id"]}
                changed = False
                is_owned = wp["id"] in owned
                if is_owned:
                    newly_owned.add(wp["id"])
                    if int(wp.get("price") or 0) != it["price"]:
                        upd["price"] = it["price"]
                        changed = True
                    if wp.get("stock_status") != "instock":
                        upd["stock_status"] = "instock"
                        changed = True
                    if int(wp.get("stock_quantity") or -1) != it["qty"]:
                        upd["manage_stock"] = True
                        upd["stock_quantity"] = it["qty"]
                        upd["stock_status"] = "instock"
                        changed = True
                else:
                    new_price = int(it.get("price") or 0)
                    old_price = int(wp.get("price") or 0)
                    if (
                        tag == "spb"
                        and new_price > 0
                        and (old_price <= 0 or new_price < old_price)
                    ):
                        upd["price"] = new_price
                        changed = True
                    if wp.get("stock_status") != "instock":
                        upd["stock_status"] = "instock"
                        changed = True
                if changed:
                    updates.append(upd)
                continue

            # create missing
            create.append(
                {
                    "name": it["name"],
                    "sku": make_sku(kind, it["raw_key"]),
                    "price": it["price"],
                    "short_description": (
                        f"{it['name']}. Оригинал Apple, гарантия, доставка по РФ."
                    ),
                    "description": GENERIC_DESC,
                    "stock_status": "instock",
                    "manage_stock": True,
                    "stock_quantity": it["qty"],
                    "match_key": key,
                }
            )
            if kind == "iphone":
                row = create[-1]
                row["attributes"] = build_attributes(row["name"], {})
                attach_create_item_images(row, iphone_donors)

        # OOS sync-owned products of this category missing today
        outofstock: list[int] = []
        today_keys = set(catalog.keys())
        for p in wp_products:
            pid = p["id"]
            if pid not in owned:
                continue
            pkey = product_key(kind, p.get("name") or "")
            if pkey in today_keys:
                newly_owned.add(pid)
                continue
            if p.get("stock_status") == "outofstock" and int(p.get("stock_quantity") or 0) == 0:
                newly_owned.discard(pid)
                continue
            outofstock.append(pid)
            log.info("OOS sync-owned #%s %s", pid, (p.get("name") or "")[:70])

        payloads[cat_id] = {
            "category_id": cat_id,
            "create": create,
            "update": updates,
            "outofstock": outofstock,
        }
        log.info(
            "[%s] catalog=%d create=%d update=%d oos=%d",
            kind,
            len(catalog),
            len(create),
            len(updates),
            len(outofstock),
        )
        for row in create[:15]:
            log.info("  NEW %s | %s | qty=%s", row["name"][:55], row["price"], row["stock_quantity"])

    # owned ids = previous owned still relevant + matched owned + will add created after apply
    return payloads, newly_owned


def apply_payloads(payloads: dict[int, dict], dry_run: bool, tag: str = "nikita") -> dict:
    summary = {"created": 0, "updated": 0, "outofstock": 0, "created_ids": [], "errors": []}
    for cat_id, payload in payloads.items():
        if not (
            payload.get("create")
            or payload.get("update")
            or payload.get("outofstock")
        ):
            continue
        PAYLOAD_PATH.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        if dry_run:
            summary["created"] += len(payload.get("create") or [])
            summary["updated"] += len(payload.get("update") or [])
            summary["outofstock"] += len(payload.get("outofstock") or [])
            continue
        result = apply_product_sync(payload, dry_run=False, tag=tag)
        summary["created"] += int(result.get("created") or 0)
        summary["updated"] += int(result.get("updated") or 0)
        summary["outofstock"] += int(result.get("outofstock") or 0)
        summary["created_ids"].extend(result.get("created_ids") or [])
        summary["errors"].extend(result.get("errors") or [])
    return summary


def patch_wp_apply_for_qty() -> None:
    """Ensure wp_apply_product_sync.php honors manage_stock + stock_quantity."""
    path = SCRIPT_DIR / "wp_apply_product_sync.php"
    text = path.read_text(encoding="utf-8")
    changed = False

    old_common = """    $touch_stock = !empty($item['price']) || isset($item['stock_status']) || !empty($item['restock']);
    if ($touch_stock) {
        $status = isset($item['stock_status']) ? $item['stock_status'] : 'instock';
        if ($status === 'instock') {
            $product->set_manage_stock(false);
            $product->set_stock_quantity('');
        }
        $product->set_stock_status($status);
    }
"""
    new_common = """    $touch_stock = !empty($item['price']) || isset($item['stock_status']) || !empty($item['restock']) || isset($item['stock_quantity']);
    if ($touch_stock) {
        $status = isset($item['stock_status']) ? $item['stock_status'] : 'instock';
        if (isset($item['stock_quantity']) || !empty($item['manage_stock'])) {
            $product->set_manage_stock(true);
            if (isset($item['stock_quantity'])) {
                $product->set_stock_quantity((int) $item['stock_quantity']);
            }
        } elseif ($status === 'instock') {
            $product->set_manage_stock(false);
            $product->set_stock_quantity('');
        }
        $product->set_stock_status($status);
    }
"""
    if "isset($item['stock_quantity'])" not in text and old_common in text:
        text = text.replace(old_common, new_common, 1)
        changed = True

    old_create = """        $product->set_status('publish');
        $product->set_catalog_visibility('visible');
        $product->set_manage_stock(false);
        dm_apply_categories($product, $item, $default_cat);
"""
    new_create = """        $product->set_status('publish');
        $product->set_catalog_visibility('visible');
        if (!isset($item['stock_quantity']) && empty($item['manage_stock'])) {
            $product->set_manage_stock(false);
        }
        dm_apply_categories($product, $item, $default_cat);
"""
    if old_create in text:
        text = text.replace(old_create, new_create, 1)
        changed = True

    if changed:
        path.write_text(text, encoding="utf-8")
        log.info("Patched wp_apply_product_sync.php for stock_quantity")
    else:
        log.info("wp_apply already supports stock_quantity (or anchors missing)")


def run(dry_run: bool) -> dict:
    patch_wp_apply_for_qty()
    text = asyncio.run(fetch_nikita_availability())
    if not text:
        return {"skipped": True, "created": 0, "updated": 0, "outofstock": 0, "errors": []}
    items = parse_nikita_text(text)
    log.info("Parsed Nikita lines: %d", len(items))
    for it in items:
        log.info(
            "  %s | %s | wh=%s site=%s qty=%s",
            it["kind"],
            it["name"][:55],
            it["wholesale"],
            it["price"],
            it["qty"],
        )

    payloads, owned = build_plans(items)
    try:
        wp_iphone = get_wp_products("wp_products_iphone.php")
        iphone_payload = payloads.get(CAT_IPHONE)
        if iphone_payload:
            stats = enrich_iphone_catalog_payload(
                iphone_payload, wp_iphone, only_iphone18=True
            )
            log.info("iPhone 18 Pro catalog backfill: %s", stats)
    except Exception as e:
        log.warning("iPhone catalog backfill: %s", e)

    result = apply_payloads(payloads, dry_run=dry_run)

    if not dry_run:
        owned |= {int(x) for x in result.get("created_ids") or []}
        # Keep owned ids that still exist as nikita sku after this run
        save_owned_ids(owned)
        try:
            docker_exec("wp cache flush --allow-root", timeout=60)
        except Exception as e:
            log.warning("cache flush: %s", e)

    log.info("Result: %s", result)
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
