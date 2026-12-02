#!/usr/bin/env python3
"""
Sync iPad / AirPods / Mac prices from DeviceMe retail Telegram channel.

Usage:
  ./venv/bin/python sync_other_prices.py --category ipad --dry-run
  ./venv/bin/python sync_other_prices.py --category all --apply
"""
from __future__ import annotations

import argparse
import logging
import re
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from channel_posts import DEST_ID, MSG_AIRPODS, MSG_IPAD, MSG_MAC
from channel_sync_common import (
    apply_product_sync,
    build_price_updates,
    extract_price_from_line,
    fetch_channel_message_text,
    load_bot_token,
    merge_by_key,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("sync_other")

SKIP_RE = re.compile(r"^(➖|▬|#|@|https?://|📋|🆕|меню)", re.I)

IPAD_COLORS = (
    "space black",
    "space gray",
    "space grey",
    "starlight",
    "purple",
    "blue",
    "pink",
    "yellow",
    "silver",
    "black",
    "gray",
    "grey",
)
AIR_COLORS = (
    "midnight",
    "starlight",
    "purple",
    "orange",
    "blue",
    "black",
    "white",
    "silver",
)
MAC_COLORS = (
    "space black",
    "space gray",
    "space grey",
    "sky blue",
    "starlight",
    "midnight",
    "indigo",
    "citrus",
    "blush",
    "silver",
    "white",
    "black",
    "gray",
    "grey",
)

CATEGORIES = {
    "ipad": {
        "msg_ids": [MSG_IPAD],
        "category_id": 17,
        "wp_php": "wp_products_ipad.php",
        "header": re.compile(r"^\*{0,2}\s*iPad\b", re.I),
        "line_hint": re.compile(r"\bipad\b", re.I),
        "stop": re.compile(r"^(Apple Watch|iPhone|AirPods|MacBook|Mac\b)", re.I),
        "min_price": 15000,
    },
    "airpods": {
        "msg_ids": [MSG_AIRPODS],
        "category_id": 18,
        "wp_php": "wp_products_airpods.php",
        "header": re.compile(r"^\*{0,2}\s*AirPods\b", re.I),
        "line_hint": re.compile(r"\bairpods\b", re.I),
        "stop": re.compile(r"^(Apple Watch|iPhone|iPad|MacBook|Mac\b)", re.I),
        "min_price": 3000,
    },
    "mac": {
        "msg_ids": [MSG_MAC],
        "category_id": 19,
        "wp_php": "wp_products_mac.php",
        "header": re.compile(
            r"^\*{0,2}\s*(MacBook|Mac\s*mini|Magic\s*Mouse|iMac)\b", re.I
        ),
        "line_hint": re.compile(
            r"\b(macbook|mac\s*mini|magic\s*mouse|imac)\b", re.I
        ),
        "stop": re.compile(r"^(Apple Watch|iPhone|iPad|AirPods)\b", re.I),
        "min_price": 5000,
    },
}


def _norm_color(text: str, palette: tuple[str, ...]) -> str:
    low = text.lower()
    for c in palette:
        if c in low:
            return c.replace("grey", "gray").replace("space grey", "space gray")
    return ""


def _storage_token(text: str) -> str:
    low = text.lower()
    m = re.search(r"\b(\d+)\s*(tb|gb)\b", low)
    if m:
        return f"{m.group(1)}{m.group(2)}"
    # Channel often writes bare capacity: "M3 128 Starlight"
    m = re.search(r"\b(128|256|512|1024|2048)\b", low)
    if m:
        return f"{m.group(1)}gb"
    m = re.search(r"\b([12])\s*tb\b", low)
    if m:
        return f"{m.group(1)}tb"
    return ""


def ipad_price_key(text: str) -> str:
    t = re.sub(r"[\U0001F1E0-\U0001F1FF]{2}", "", text).lower()
    t = re.sub(r"\s+", " ", t).strip()
    t = t.replace("wifi", "wi-fi").replace("wi‑fi", "wi-fi")

    storage = _storage_token(t)
    chip = ""
    m = re.search(r"\bm([345])\b", t)
    if m:
        chip = f"m{m.group(1)}"

    size = ""
    m = re.search(r"\b(11|13)\b", t)
    if m and ("air" in t or "pro" in t):
        size = m.group(1)

    if "mini" in t:
        gen = re.search(r"mini\s*(\d+)", t)
        line = f"mini{gen.group(1) if gen else '7'}"
    elif "pro" in t:
        line = f"pro{size}"
    elif "air" in t:
        line = f"air{size}"
    else:
        gen = re.search(r"\bipad\s+(\d{1,2})\b", t)
        if gen:
            line = f"base{gen.group(1)}"
        elif "2025" in t:
            line = "base11"
        else:
            line = "base"

    color = _norm_color(t, IPAD_COLORS)
    # Channel "Space Gray" vs WP "Gray"
    if color == "gray":
        color = "space gray"
    conn = "lte" if ("lte" in t or "cellular" in t) else "wifi"
    nano = "nano" if "nano" in t else ""
    return "|".join(x for x in (line, chip, storage, color, conn, nano) if x)


def airpods_price_key(text: str) -> str:
    t = re.sub(r"[\U0001F1E0-\U0001F1FF]{2}", "", text).lower()
    t = re.sub(r"\s+", " ", t)
    # skip earpieces / single buds on site
    if re.search(r"левый|правый|наушник|left|right", t):
        return ""

    if "airpods max" in t:
        model = "max2"
    elif "airpods pro" in t:
        if re.search(r"pro\s*3|\bpro3\b", t):
            model = "pro3"
        else:
            model = "pro2"
    elif re.search(r"airpods\s*4", t):
        model = "4anc" if "anc" in t else "4"
    elif "airpods 3" in t:
        model = "3"
    else:
        model = "other"

    color = _norm_color(t, AIR_COLORS)
    flags = []
    if re.search(r"usb|type\s*-?\s*c", t):
        flags.append("usbc")
    if "anc" in t:
        flags.append("anc")
    return "|".join([model, color, *flags]).strip("|")


def _mac_ram_storage(text: str) -> tuple[str, str]:
    t = text.lower()
    candidates: list[tuple[str, str, int]] = []
    for m in re.finditer(r"(\d+)\s*/\s*(\d+)\s*(tb|gb)?", t):
        a, b = int(m.group(1)), int(m.group(2))
        unit = (m.group(3) or "").lower()
        # Skip GPU-core pairs like 18/32, 15/16 (both small)
        if a <= 40 and b <= 40 and unit != "tb":
            continue
        if unit == "tb":
            # "16/512 TB" in channel is almost always 512GB typo
            storage = f"{b}gb" if b >= 256 else f"{b}tb"
        elif b <= 8:
            storage = f"{b}tb"
        else:
            storage = f"{b}gb"
        ram = f"{a}gb"
        score = b * (1000 if "tb" in storage else 1) + a
        candidates.append((ram, storage, score))
    if candidates:
        best = max(candidates, key=lambda x: x[2])
        return best[0], best[1]

    m = re.search(r"(\d+)\s*gb\s+(\d+)\s*(gb|tb)", t)
    if m:
        return f"{m.group(1)}gb", f"{m.group(2)}{m.group(3)}"

    m = re.search(r"(\d+)\s*(tb|gb)\b", t)
    if m:
        return "", f"{m.group(1)}{m.group(2)}"
    return "", ""


def _mac_line_chip_color(text: str) -> tuple[str, str, str]:
    t = re.sub(r"[\U0001F1E0-\U0001F1FF]{2}", "", text).lower()
    t = re.sub(r"\bchip\b", "", t)
    t = re.sub(r"\s+", " ", t).strip()

    chip = ""
    if re.search(r"\ba18\b", t):
        chip = "a18"
    else:
        m = re.search(r"\bm(\d)\s*max\b", t)
        if m:
            chip = f"m{m.group(1)}max"
        else:
            m = re.search(r"\bm(\d)\s*pro\b", t)
            if m:
                chip = f"m{m.group(1)}pro"
            else:
                m = re.search(r"\bm(\d)\b", t)
                if m:
                    chip = f"m{m.group(1)}"

    if "magic mouse" in t:
        line = "mouse"
    elif "mac mini" in t or "macmini" in t:
        line = "mini"
    elif "neo" in t:
        line = "neo13"
    else:
        m = re.search(r"macbook\s+(pro|air)\s+(\d+)", t)
        if m:
            line = f"{m.group(1)}{m.group(2)}"
        else:
            line = "mac"

    color = _norm_color(t, MAC_COLORS)
    return line, chip, color


def mac_price_key(text: str) -> str:
    line, chip, color = _mac_line_chip_color(text)
    if line == "mouse":
        t = re.sub(r"[\U0001F1E0-\U0001F1FF]{2}", "", text).lower()
        if re.search(r"usb-?\s*c", t):
            conn = "usbc"
        elif "lightning" in t:
            conn = "lightning"
        else:
            conn = ""
        return "|".join(x for x in (line, conn, color) if x)
    ram, storage = _mac_ram_storage(
        re.sub(r"[\U0001F1E0-\U0001F1FF]{2}", "", text).lower()
    )
    return "|".join(x for x in (line, chip, ram, storage, color) if x)


def mac_visual_key(text: str) -> str:
    """Same model/chip/color — ignore RAM/storage (for photo reuse)."""
    line, chip, color = _mac_line_chip_color(text)
    return "|".join(x for x in (line, chip, color) if x)


KEY_FN = {
    "ipad": ipad_price_key,
    "airpods": airpods_price_key,
    "mac": mac_price_key,
}

MAC_DESC = {
    "air": (
        "MacBook Air — лёгкий ноутбук Apple на чипе M-серии. "
        "Подходит для учёбы, работы и повседневных задач.\n\n"
        "• Оригинальная техника Apple\n"
        "• Официальная гарантия\n"
        "• Доставка по России\n"
        "• Цена обновляется автоматически\n"
        "• Цена указана при оплате наличными\n\n"
        "Заказ: @deviceme_ru"
    ),
    "neo": (
        "MacBook Neo — доступная линейка Apple с чипом A18.\n\n"
        "• Оригинальная техника Apple\n"
        "• Официальная гарантия\n"
        "• Доставка по России\n"
        "• Цена указана при оплате наличными\n\n"
        "Заказ: @deviceme_ru"
    ),
    "pro": (
        "MacBook Pro — профессиональный Mac с максимальной производительностью.\n\n"
        "• Оригинальная техника Apple\n"
        "• Официальная гарантия\n"
        "• Доставка по России\n"
        "• Цена указана при оплате наличными\n\n"
        "Заказ: @deviceme_ru"
    ),
    "mini": (
        "Mac mini — компактный настольный компьютер Apple на чипе M-серии.\n\n"
        "• Оригинальная техника Apple\n"
        "• Официальная гарантия\n"
        "• Доставка по России\n"
        "• Цена указана при оплате наличными\n\n"
        "Заказ: @deviceme_ru"
    ),
    "mouse": (
        "Magic Mouse — беспроводная мышь Apple с мультитач-поверхностью.\n\n"
        "• Оригинальный аксессуар Apple\n"
        "• Официальная гарантия\n"
        "• Доставка по России\n"
        "• Цена указана при оплате наличными\n\n"
        "Заказ: @deviceme_ru"
    ),
}


# Magic Mouse is parsed from the Mac Telegram post but lives in Аксессуары on site.
ACCESSORIES_CATEGORY_ID = 21


def is_macbook_key(key: str) -> bool:
    """Mac computers only (photos/attrs): Air / Pro / Neo / mini."""
    if not key:
        return False
    line = key.split("|", 1)[0]
    return line.startswith(("air", "pro", "neo", "mini"))


def is_mac_managed_key(key: str) -> bool:
    """Create/OOS scope: Mac computers + Magic Mouse (mouse → accessories)."""
    if not key:
        return False
    line = key.split("|", 1)[0]
    return line.startswith(("air", "pro", "neo", "mini", "mouse"))


def format_macbook_wp_name(name: str) -> str:
    t = re.sub(r"[\U0001F1E0-\U0001F1FF]+", "", name)
    t = re.sub(r"\s+", " ", t).strip()
    # "16GB 512GB" / "16GB 1TB" → "16/512GB" / "16/1TB"
    t = re.sub(r"\b(\d+)\s*GB\s+(\d+)\s*GB\b", r"\1/\2GB", t, flags=re.I)
    t = re.sub(r"\b(\d+)\s*GB\s+(\d+)\s*TB\b", r"\1/\2TB", t, flags=re.I)
    # Channel "16/512" → site-style "16/512GB"
    t = re.sub(
        r"\b(\d+)\s*/\s*(\d{3,4})\b(?!\s*(?:GB|TB))",
        r"\1/\2GB",
        t,
        flags=re.I,
    )
    t = re.sub(
        r"\b(\d+)\s*/\s*([12])\b(?!\s*(?:GB|TB|/))",
        r"\1/\2TB",
        t,
        flags=re.I,
    )
    return t


def mac_sku_from_key(key: str) -> str:
    import hashlib

    slug = re.sub(r"[^a-z0-9]+", "-", key.lower()).strip("-")
    sku = f"mac-{slug}"
    if len(sku) > 58:
        suffix = hashlib.md5(key.encode()).hexdigest()[:6]
        sku = f"mac-{slug[:45]}-{suffix}"
    return sku


def mac_family_from_line(line: str) -> str:
    if line.startswith("air"):
        return "air"
    if line.startswith("pro"):
        return "pro"
    if line.startswith("neo"):
        return "neo"
    if line.startswith("mini"):
        return "mini"
    if line.startswith("mouse"):
        return "mouse"
    return ""


def mac_image_lookup_keys(name: str) -> list[str]:
    """Ordered keys for photo donor search (strict → soft)."""
    line, chip, color = _mac_line_chip_color(name)
    if not color:
        # Without color we only allow exact visual match to avoid wrong photos.
        vk = "|".join(x for x in (line, chip, color) if x)
        return [vk] if vk else []
    keys: list[str] = []
    exact = "|".join(x for x in (line, chip, color) if x)
    soft_line = "|".join(x for x in (line, color) if x)  # ignore chip
    family = mac_family_from_line(line)
    soft_family = f"{family}|{color}" if family else ""
    for k in (exact, soft_line, soft_family):
        if k and k not in keys:
            keys.append(k)
    return keys


def _remember_donor(bucket: dict[str, dict], key: str, payload: dict) -> None:
    prev = bucket.get(key)
    if prev and prev.get("stock_status") == "instock" and payload.get("stock_status") != "instock":
        return
    bucket[key] = payload


def build_mac_image_donors(wp_products: list[dict]) -> dict[str, dict]:
    """Lookup keys → {image_id, gallery...} from cards that already have photos."""
    donors: dict[str, dict] = {}
    for p in wp_products:
        img = int(p.get("image_id") or 0)
        if not img:
            continue
        if not is_macbook_key(mac_price_key(p["name"])):
            continue
        payload = {
            "image_id": img,
            "gallery_image_ids": list(p.get("gallery_image_ids") or []),
            "stock_status": p.get("stock_status"),
            "donor_id": p["id"],
            "donor_name": p["name"],
        }
        for key in mac_image_lookup_keys(p["name"]):
            _remember_donor(donors, key, payload)
    return donors


def find_mac_image_donor(name: str, donors: dict[str, dict]) -> dict | None:
    for key in mac_image_lookup_keys(name):
        donor = donors.get(key)
        if donor:
            return donor
    return None


def attach_mac_images(item: dict, donors: dict[str, dict], name: str | None = None) -> dict:
    """Copy featured/gallery from sibling: same color, prefer same size/chip."""
    donor = find_mac_image_donor(name or item.get("name", ""), donors)
    if not donor:
        return item
    item = dict(item)
    item["image_id"] = donor["image_id"]
    if donor.get("gallery_image_ids"):
        item["gallery_image_ids"] = donor["gallery_image_ids"]
    item["_image_donor"] = donor.get("donor_id")
    return item


def mac_build_attributes(name: str, section: str) -> dict:
    """pa_model/color/size/storage for a Mac item. Special-cases Magic Mouse,
    whose naming doesn't fit the MacBook/Mac mini model-config-color pattern
    that mac_descriptions.build_attributes expects."""
    if section == "mouse":
        color = _norm_color(name.lower(), MAC_COLORS)
        attrs = {"model": "Magic Mouse"}
        if color:
            attrs["color"] = color.title()
        return attrs
    from mac_descriptions import build_attributes

    return build_attributes(name, {})


def format_mac_create_item(item: dict, donors: dict[str, dict] | None = None) -> dict:
    name = format_macbook_wp_name(item["name"])
    key = item["match_key"]
    line = key.split("|", 1)[0]
    if line.startswith("air"):
        section = "air"
    elif line.startswith("neo"):
        section = "neo"
    elif line.startswith("mini"):
        section = "mini"
    elif line.startswith("mouse"):
        section = "mouse"
    else:
        section = "pro"
    price = int(item["price"])
    price_fmt = f"{price:,}".replace(",", ".")

    created = {
        "name": name,
        "sku": mac_sku_from_key(key),
        "price": price,
        "short_description": (
            f"{name}. Актуальная цена {price_fmt} ₽. "
            "Оригинал Apple, гарантия, доставка по РФ. "
            "Цена указана при оплате наличными."
        ),
        "description": MAC_DESC[section],
        "attributes": mac_build_attributes(name, section),
    }
    if section == "mouse":
        # Site: Аксессуары. Telegram Mac post stays unchanged.
        created["category_ids"] = [ACCESSORIES_CATEGORY_ID]
    elif donors:
        created = attach_mac_images(created, donors, name=name)
    return created


def collect_mac_image_backfill(
    wp_products: list[dict], donors: dict[str, dict]
) -> list[dict]:
    """Fill missing photos on existing MacBook cards from same-color siblings."""
    updates: list[dict] = []
    for p in wp_products:
        if int(p.get("image_id") or 0):
            continue
        key = mac_price_key(p["name"])
        if not is_macbook_key(key):
            continue
        donor = find_mac_image_donor(p["name"], donors)
        if not donor:
            continue
        if donor.get("donor_id") == p["id"]:
            continue
        updates.append(
            {
                "id": p["id"],
                "image_id": donor["image_id"],
                "gallery_image_ids": list(donor.get("gallery_image_ids") or []),
            }
        )
    return updates


def collect_mac_attr_backfill(wp_products: list[dict]) -> list[dict]:
    """Fill pa_model/color/size/storage so Mac filters (dm_model) see new cards."""
    updates: list[dict] = []
    for p in wp_products:
        key = mac_price_key(p["name"])
        if not is_macbook_key(key):
            continue
        line = key.split("|", 1)[0]
        section = "mouse" if line.startswith("mouse") else "other"
        attrs = mac_build_attributes(p["name"], section)
        if not attrs.get("model"):
            continue
        if (p.get("pa_model") or "") == attrs["model"]:
            # Still refresh color/storage/size if model already set? skip if model ok
            continue
        updates.append({"id": p["id"], "attributes": attrs})
    return updates


def parse_category_post(text: str, cat: str) -> list[dict]:
    cfg = CATEGORIES[cat]
    key_fn = KEY_FN[cat]
    items: list[dict] = []
    in_sec = False
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or SKIP_RE.match(line):
            continue

        model, price = extract_price_from_line(line)

        # Section headers are short titles without a price (e.g. "iPad Air", "AirPods Max")
        if cfg["header"].match(line) and price is None:
            in_sec = True
            continue
        if cfg["stop"].match(line) and price is None:
            in_sec = False
            continue
        if not in_sec and not cfg["line_hint"].search(line):
            continue
        in_sec = True

        if price is None or price < cfg["min_price"]:
            continue
        if not model:
            continue
        key = key_fn(model)
        if not key:
            continue
        items.append(
            {
                "name": model,
                "price": price,
                "match_key": key,
                "source_line": line,
            }
        )
    return items


def run_category(cat: str, dry_run: bool) -> dict:
    cfg = CATEGORIES[cat]
    token = load_bot_token()
    texts: list[str] = []
    for mid in cfg["msg_ids"]:
        try:
            text = fetch_channel_message_text(token, DEST_ID, mid)
            texts.append(text)
            log.info("[%s] fetched msg %s chars=%s", cat, mid, len(text))
        except Exception as e:
            err = str(e)
            if "protected content" in err.lower():
                raise
            log.warning("[%s] skip msg %s: %s", cat, mid, e)
    if not texts:
        raise SystemExit(f"No posts for {cat}")

    items: list[dict] = []
    for text in texts:
        items.extend(parse_category_post(text, cat))
    catalog = merge_by_key(items)
    log.info("[%s] channel unique keys=%d", cat, len(catalog))

    from channel_sync_common import get_wp_products

    wp_products = get_wp_products(cfg["wp_php"])
    # ensure price field
    for p in wp_products:
        if "price" not in p:
            p["price"] = 0

    payload_kwargs = {}
    image_donors: dict = {}
    if cat in ("ipad", "airpods"):
        # Cards without a channel line → qty 0 / outofstock
        payload_kwargs = {"outofstock_missing": True}
    if cat == "mac":
        image_donors = build_mac_image_donors(wp_products)
        log.info("[%s] image donors by visual key: %d", cat, len(image_donors))
        # Mac computers + Magic Mouse (mouse cards go to Аксессуары).
        payload_kwargs = {
            "create_missing": True,
            "outofstock_missing": True,
            "managed_key_fn": is_mac_managed_key,
            "format_create_item": lambda item: format_mac_create_item(item, image_donors),
        }

    payload = build_price_updates(
        catalog, wp_products, KEY_FN[cat], cfg["category_id"], **payload_kwargs
    )

    if cat == "mac" and image_donors:
        img_updates = collect_mac_image_backfill(wp_products, image_donors)
        if img_updates:
            by_id = {u["id"]: u for u in payload["update"]}
            for u in img_updates:
                if u["id"] in by_id:
                    by_id[u["id"]].update(
                        {
                            "image_id": u["image_id"],
                            "gallery_image_ids": u.get("gallery_image_ids") or [],
                        }
                    )
                else:
                    by_id[u["id"]] = u
            payload["update"] = sorted(by_id.values(), key=lambda x: x["id"])
            log.info("[%s] image backfill updates=%d", cat, len(img_updates))

    if cat == "mac":
        attr_updates = collect_mac_attr_backfill(wp_products)
        if attr_updates:
            by_id = {u["id"]: u for u in payload["update"]}
            for u in attr_updates:
                if u["id"] in by_id:
                    by_id[u["id"]]["attributes"] = u["attributes"]
                else:
                    by_id[u["id"]] = u
            payload["update"] = sorted(by_id.values(), key=lambda x: x["id"])
            log.info("[%s] attribute backfill updates=%d", cat, len(attr_updates))
            for u in attr_updates[:8]:
                log.info(
                    "  ATTR #%s -> %s",
                    u["id"],
                    u["attributes"].get("model"),
                )

    log.info(
        "[%s] plan create=%d update=%d outofstock=%d",
        cat,
        len(payload["create"]),
        len(payload["update"]),
        len(payload["outofstock"]),
    )
    for row in payload["create"][:12]:
        donor = row.get("_image_donor")
        log.info(
            "  NEW  %s | %s%s",
            row["name"][:58],
            row.get("price"),
            f" | photo←#{donor}" if donor else " | no photo donor",
        )
    if len(payload["create"]) > 12:
        log.info("  ... and %d more create", len(payload["create"]) - 12)
    for row in payload["update"][:12]:
        bits = []
        if "price" in row:
            bits.append(f"price={row['price']}")
        if "stock_status" in row:
            bits.append(f"stock={row['stock_status']}")
        if row.get("image_id"):
            bits.append(f"img={row['image_id']}")
        log.info("  UPD #%s -> %s", row["id"], ", ".join(bits) or row)
    for pid in payload["outofstock"][:12]:
        log.info("  OOS  #%s", pid)
    if len(payload["outofstock"]) > 12:
        log.info("  ... and %d more outofstock", len(payload["outofstock"]) - 12)

    # Strip internal keys before WP apply
    for row in payload.get("create", []):
        row.pop("_image_donor", None)

    result = apply_product_sync(payload, dry_run=dry_run, tag=cat)
    log.info("[%s] apply: %s", cat, result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--category",
        required=True,
        choices=["ipad", "airpods", "mac", "all"],
    )
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if not args.dry_run and not args.apply:
        parser.error("Use --dry-run or --apply")

    cats = ["ipad", "airpods", "mac"] if args.category == "all" else [args.category]
    for cat in cats:
        run_category(cat, dry_run=args.dry_run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
