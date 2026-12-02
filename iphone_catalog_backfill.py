"""Backfill iPhone cards: photos from color/siblings, pa_* for model filter, catalog stock."""
from __future__ import annotations

import re
from typing import Any

from iphone_matching import infer_wp_sim
from product_descriptions import build_attributes, parse_variant_fields

IPHONE18_RE = re.compile(r"\biphone\s+18\s+pro\b", re.I)


def _norm_color(color: str) -> str:
    c = (color or "").strip().lower()
    if "star white" in c or c == "white":
        return "star white"
    if "night" in c:
        return "night sky"
    if c in ("burg", "burgundy"):
        return "burgundy"
    if c in ("glacier", "blue", "sky blue"):
        return "blue"
    if c in ("silver", "white", "starlight"):
        return c or "silver"
    if c in ("black", "midnight", "space black"):
        return "black"
    return c


def iphone_visual_key(name: str) -> str:
    """Same model + color + SIM, any storage (for image donors)."""
    variant = parse_variant_fields(name)
    low = name.lower()
    if "iphone duo" in low or re.match(r"^iphone\s+duo\b", low):
        model = "iphone duo"
    else:
        model = "iphone 18 pro max" if "18 pro max" in low else "iphone 18 pro" if "18 pro" in low else ""
    if not model:
        m = re.search(
            r"\b(iphone\s+(?:\d+\s+)?(?:pro\s+max|pro|plus|air|se|\d+))\b",
            low,
        )
        model = m.group(1) if m else low.split(" gb")[0].split(" tb")[0].strip()
    color = _norm_color(variant.get("color") or "")
    if not color:
        for hint in (
            "star white",
            "night sky",
            "burgundy",
            "burg",
            "glacier",
            "black",
            "silver",
            "blue",
            "white",
        ):
            if re.search(rf"\b{re.escape(hint)}\b", low, re.I):
                color = _norm_color(hint)
                break
    sim = infer_wp_sim(name) or "sim+esim"
    return f"{model}|{color}|{sim}"


def is_iphone18_pro_line(name: str) -> bool:
    return bool(IPHONE18_RE.search(name or ""))


def _remember_donor(bucket: dict[str, dict], key: str, payload: dict) -> None:
    prev = bucket.get(key)
    if prev and prev.get("stock_status") == "instock" and payload.get("stock_status") != "instock":
        return
    bucket[key] = payload


def build_iphone_image_donors(wp_products: list[dict]) -> dict[str, dict]:
    donors: dict[str, dict] = {}
    for p in wp_products:
        img = int(p.get("image_id") or 0)
        if not img:
            continue
        name = p.get("name") or ""
        if "iphone" not in name.lower():
            continue
        payload = {
            "image_id": img,
            "gallery_image_ids": list(p.get("gallery_image_ids") or []),
            "stock_status": p.get("stock_status"),
            "donor_id": p["id"],
            "donor_name": name,
        }
        _remember_donor(donors, iphone_visual_key(name), payload)
    return donors


def find_iphone_image_donor(name: str, donors: dict[str, dict]) -> dict | None:
    key = iphone_visual_key(name)
    if key in donors:
        return donors[key]
    # Same model + color, any SIM (storage already ignored).
    variant = parse_variant_fields(name)
    low = name.lower()
    if "iphone duo" in low or re.match(r"^iphone\s+duo\b", low):
        model = "iphone duo"
    else:
        model = "iphone 18 pro max" if "18 pro max" in low else "iphone 18 pro" if "18 pro" in low else ""
    if not model:
        m = re.search(
            r"\b(iphone\s+(?:\d+\s+)?(?:pro\s+max|pro|plus|air|se|\d+))\b",
            low,
        )
        model = m.group(1) if m else ""
    color = _norm_color(variant.get("color") or "")
    if not color:
        for hint in ("burgundy", "burg", "glacier", "black", "silver", "blue", "white"):
            if re.search(rf"\b{hint}\b", low, re.I):
                color = _norm_color(hint)
                break
    prefix = f"{model}|{color}|"
    for dk, donor in donors.items():
        if dk.startswith(prefix):
            return donor
    for dk, donor in donors.items():
        if dk.startswith(f"{model}|"):
            return donor
    return None


def collect_iphone_image_backfill(
    wp_products: list[dict], donors: dict[str, dict], *, only_iphone18: bool = False
) -> list[dict]:
    updates: list[dict] = []
    for p in wp_products:
        if int(p.get("image_id") or 0):
            continue
        name = p.get("name") or ""
        if "iphone" not in name.lower():
            continue
        if only_iphone18 and not is_iphone18_pro_line(name):
            continue
        donor = find_iphone_image_donor(name, donors)
        if not donor or donor.get("donor_id") == p["id"]:
            continue
        updates.append(
            {
                "id": p["id"],
                "image_id": donor["image_id"],
                "gallery_image_ids": list(donor.get("gallery_image_ids") or []),
            }
        )
    return updates


def collect_iphone_attr_backfill(
    wp_products: list[dict], *, only_iphone18: bool = False
) -> list[dict]:
    """pa_model/color/storage/sim — needed for dm_model chip filter."""
    updates: list[dict] = []
    for p in wp_products:
        name = p.get("name") or ""
        if "iphone" not in name.lower():
            continue
        if only_iphone18 and not is_iphone18_pro_line(name):
            continue
        attrs = build_attributes(name, {})
        if not attrs.get("model"):
            continue
        if (p.get("pa_model") or "").strip() == attrs["model"]:
            continue
        updates.append({"id": p["id"], "attributes": attrs})
    return updates


def collect_iphone_catalog_stock_backfill(
    wp_products: list[dict], *, only_iphone18: bool = False
) -> list[dict]:
    """Priced cards stuck OOS (qty 0) — show as in stock like other iPhones."""
    updates: list[dict] = []
    for p in wp_products:
        name = p.get("name") or ""
        if "iphone" not in name.lower():
            continue
        if only_iphone18 and not is_iphone18_pro_line(name):
            continue
        price = int(p.get("price") or 0)
        if price <= 0:
            continue
        if p.get("stock_status") == "instock":
            continue
        updates.append(
            {
                "id": p["id"],
                "stock_status": "instock",
                "restock": True,
            }
        )
    return updates


def merge_payload_updates(payload: dict[str, Any], extra: list[dict]) -> int:
    if not extra:
        return 0
    by_id = {int(u["id"]): dict(u) for u in payload.get("update") or []}
    for u in extra:
        uid = int(u["id"])
        if uid in by_id:
            by_id[uid].update(u)
        else:
            by_id[uid] = dict(u)
    payload["update"] = sorted(by_id.values(), key=lambda x: int(x["id"]))
    return len(extra)


def attach_create_item_images(item: dict, donors: dict[str, dict]) -> None:
    donor = find_iphone_image_donor(item.get("name", ""), donors)
    if not donor:
        return
    item["image_id"] = donor["image_id"]
    if donor.get("gallery_image_ids"):
        item["gallery_image_ids"] = list(donor["gallery_image_ids"])


def enrich_iphone_catalog_payload(
    payload: dict[str, Any],
    wp_products: list[dict],
    *,
    only_iphone18: bool = False,
) -> dict[str, int]:
    donors = build_iphone_image_donors(wp_products)
    img = collect_iphone_image_backfill(wp_products, donors, only_iphone18=only_iphone18)
    attrs = collect_iphone_attr_backfill(wp_products, only_iphone18=only_iphone18)
    stock = collect_iphone_catalog_stock_backfill(wp_products, only_iphone18=only_iphone18)
    stats = {
        "donors": len(donors),
        "image": merge_payload_updates(payload, img),
        "attributes": merge_payload_updates(payload, attrs),
        "stock": merge_payload_updates(payload, stock),
    }
    return stats