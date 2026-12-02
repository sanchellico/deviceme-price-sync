"""Parse iPad specs from pitergsm.ru product pages."""
from __future__ import annotations

import html
import json
import logging
import re
import time
from urllib.error import HTTPError, URLError

from ipad_matching import (
    GENERATION_YEAR_MAP,
    connectivity_priority,
    extract_generation_year,
    infer_ipad_connectivity,
    ipad_match_key,
    model_key_from_match_key,
    normalize_connectivity,
    normalize_wp_ipad_name,
)
from ipad_descriptions import merge_variant_into_specs
from pitergsm_specs import COLOR_RU, fetch_url, normalize_pitergsm_specs, parse_product_page

log = logging.getLogger("pitergsm_ipad")

IPAD_CATALOGS = (
    "https://pitergsm.ru/catalog/tablets/ipad/ipad-pro/",
    "https://pitergsm.ru/catalog/tablets/ipad/ipad-air/",
    "https://pitergsm.ru/catalog/tablets/ipad/ipad-mini/",
    "https://pitergsm.ru/catalog/tablets/ipad/ipad/",
)


def parse_pitergsm_color(raw: str) -> str:
    m = re.search(r"\(([^)]+)\)", raw)
    if m:
        token = m.group(1).strip()
        if not re.fullmatch(r"20\d{2}", token):
            low = token.lower()
            if low == "space black":
                return "Space Black"
            if low in ("space gray", "space grey"):
                return "Space Gray"
            return COLOR_RU.get(low, token.title())

    m = re.search(r",\s*([^,(]+?)(?:\s*\(|$)", raw)
    if m:
        token = m.group(1).strip().lower()
        if re.fullmatch(r"20\d{2}", token):
            return ""
        for ru, en in COLOR_RU.items():
            if ru in token:
                return en
        if "space black" in token:
            return "Space Black"
        if "space gray" in token or "space grey" in token or "серый космос" in token:
            return "Space Gray"
        if "серебрист" in token:
            return "Silver"
        if "сияющая звезда" in token:
            return "Starlight"
    return ""


def parse_pitergsm_ipad(name: str) -> dict:
    raw = html.unescape(name)
    low = raw.lower()
    year = extract_generation_year(raw)
    connectivity = "lte" if ("cellular" in low or "lte" in low) else "wifi"
    color = parse_pitergsm_color(raw)

    parts: list[str] = []
    if re.search(r"ipad\s+pro\s+(\d{2})\s+m(\d)", low, re.I):
        m = re.search(r"ipad\s+pro\s+(\d{2})\s+m(\d)", low, re.I)
        parts = ["iPad", "Pro", m.group(1), f"M{m.group(2)}"]
    elif re.search(r"ipad\s+air\s+(\d{2})\s+m(\d)", low, re.I):
        m = re.search(r"ipad\s+air\s+(\d{2})\s+m(\d)", low, re.I)
        parts = ["iPad", "Air", m.group(1), f"M{m.group(2)}"]
    elif re.search(r"ipad\s+mini\s+(\d+)\b", low, re.I):
        m = re.search(r"ipad\s+mini\s+(\d+)\b", low, re.I)
        parts = ["iPad", "mini", m.group(1)]
    elif re.search(r"ipad\s+mini\b", low, re.I) and year:
        gen = GENERATION_YEAR_MAP.get(("mini", year))
        if gen:
            parts = ["iPad", "mini", gen]
    elif re.search(r"ipad\s+air\s+(\d{2})", low, re.I):
        m = re.search(r"ipad\s+air\s+(\d{2})", low, re.I)
        parts = ["iPad", "Air", m.group(1)]
    elif re.search(r"ipad\s+pro\s+(\d{2})", low, re.I):
        m = re.search(r"ipad\s+pro\s+(\d{2})", low, re.I)
        parts = ["iPad", "Pro", m.group(1)]
    elif year and re.search(r"\bipad\b", low, re.I) and not re.search(r"\b(?:pro|air|mini)\b", low, re.I):
        gen = GENERATION_YEAR_MAP.get(("base", year))
        if gen:
            parts = ["iPad", gen]

    storage_m = re.search(r"(\d+)\s*(gb|tb)\b", raw, re.I)
    if storage_m:
        storage = storage_m.group(1) + storage_m.group(2).upper()
        if storage == "1024GB":
            storage = "1TB"
        parts.append(storage)

    if color:
        parts.append(color)

    wp_name = " ".join(parts)
    if connectivity == "lte":
        wp_name += " LTE"
    else:
        wp_name += " Wi-Fi"

    return {
        "wp_name": wp_name,
        "connectivity": connectivity,
        "match_key": ipad_match_key(wp_name, connectivity),
        "color": color,
    }


def scrape_catalog_page(url: str) -> list[dict]:
    page = fetch_url(url)
    items: list[dict] = []
    for block in re.findall(
        r'<script type="application/ld\+json">\s*(\{.*?\})\s*</script>',
        page,
        re.S,
    ):
        try:
            data = json.loads(block)
        except json.JSONDecodeError:
            continue
        for entry in data.get("mainEntity", {}).get("itemListElement", []):
            item = entry.get("item", {})
            name = item.get("name", "").strip()
            source_url = item.get("url", "")
            if not name or not source_url:
                continue
            if "ipad" not in name.lower():
                continue
            if not source_url.startswith("http"):
                source_url = f"https://pitergsm.ru{source_url}"
            parsed = parse_pitergsm_ipad(name)
            items.append(
                {
                    "name": html.unescape(name),
                    "wp_name": parsed["wp_name"],
                    "match_key": parsed["match_key"],
                    "connectivity": parsed["connectivity"],
                    "url": source_url,
                }
            )
    return items


def scrape_catalog() -> list[dict]:
    products: list[dict] = []
    seen_keys: set[str] = set()

    for base_url in IPAD_CATALOGS:
        page_num = 1
        while page_num <= 12:
            url = base_url if page_num == 1 else f"{base_url}?PAGEN_2={page_num}"
            log.info("Fetching %s", url)
            try:
                page_items = scrape_catalog_page(url)
            except (HTTPError, URLError) as exc:
                log.error("Failed %s: %s", url, exc)
                break

            new_items = 0
            for item in page_items:
                if item["match_key"] in seen_keys:
                    continue
                seen_keys.add(item["match_key"])
                products.append(item)
                new_items += 1

            log.info("%s page %d: %d new (total %d)", base_url, page_num, new_items, len(products))
            if new_items == 0 and page_num > 1:
                break
            page_num += 1
            time.sleep(0.35)

    log.info("Catalog: %d unique iPad variants", len(products))
    return products


def pick_catalog_item(wp_name: str, by_key: dict[str, dict], by_model: dict[str, list[dict]]) -> dict | None:
    mk = ipad_match_key(wp_name)
    if mk in by_key:
        return by_key[mk]

    model = model_key_from_match_key(mk)
    pool = by_model.get(model, [])
    if not pool:
        return None

    chip_match = re.search(r"\bm([2345])\b", wp_name.lower())
    if chip_match:
        chip = chip_match.group(1)
        chip_pool = [
            p
            for p in pool
            if re.search(rf"\bm{chip}\b", p.get("name", "").lower())
            or f"m{chip}" in p.get("url", "").lower()
        ]
        if chip_pool:
            pool = chip_pool

    wp_conn = infer_ipad_connectivity(wp_name)
    same = [p for p in pool if p["connectivity"] == wp_conn]
    if same:
        return min(same, key=lambda p: (connectivity_priority(p["connectivity"]), p["name"]))
    return min(pool, key=lambda p: (connectivity_priority(p["connectivity"]), p["name"]))


def build_specs_index(
    catalog: list[dict],
    needed_keys: set[str],
    wp_names_by_key: dict[str, str],
    delay: float = 0.3,
) -> dict[str, dict]:
    by_key = {item["match_key"]: item for item in catalog}
    by_model: dict[str, list[dict]] = {}
    for item in catalog:
        model = model_key_from_match_key(item["match_key"])
        by_model.setdefault(model, []).append(item)

    index: dict[str, dict] = {}
    specs_by_url: dict[str, dict[str, str]] = {}

    for key in sorted(needed_keys):
        wp_name = wp_names_by_key.get(key, "")
        cat_item = by_key.get(key)
        if not cat_item and wp_name:
            cat_item = pick_catalog_item(wp_name, by_key, by_model)
        if not cat_item:
            log.warning("No pitergsm catalog match for %s", wp_name or key)
            continue

        url = cat_item["url"]
        if url not in specs_by_url:
            try:
                raw_specs = parse_product_page(url)
                specs_by_url[url] = normalize_pitergsm_specs(raw_specs)
            except (HTTPError, URLError) as exc:
                log.warning("Failed specs %s: %s", url, exc)
                continue
            time.sleep(delay)

        merged_name = normalize_wp_ipad_name(wp_name or cat_item["wp_name"])
        specs = merge_variant_into_specs(merged_name, specs_by_url[url])
        index[key] = {
            "url": url,
            "wp_name": merged_name or cat_item["wp_name"],
            "match_key": key,
            "specs": specs,
        }

    log.info("Specs index: %d products", len(index))
    return index
