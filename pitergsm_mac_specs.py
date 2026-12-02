"""Parse Mac specs from pitergsm.ru."""
from __future__ import annotations

import html
import logging
import re

from mac_descriptions import merge_variant_into_specs, normalize_mac_specs
from mac_matching import extract_chip, mac_match_key, model_key_from_match_key, normalize_mac_model
from pitergsm_shared import build_specs_index, load_catalog_cache, save_catalog_cache, scrape_catalog_pages
from pitergsm_specs import COLOR_RU

log = logging.getLogger("pitergsm")

MAC_CATALOGS = (
    "https://pitergsm.ru/catalog/mac/macbook-pro/",
    "https://pitergsm.ru/catalog/mac/macbook-air/",
    "https://pitergsm.ru/catalog/mac/macbook-neo/",
    "https://pitergsm.ru/catalog/mac/mac-mini/",
)


def parse_pitergsm_mac(name: str) -> dict:
    raw = html.unescape(name)
    low = raw.lower()
    wp = normalize_mac_model(raw)

    ram = ""
    storage = ""
    m = re.search(r"(\d+)\s*гб,\s*(\d+)\s*гб", low)
    if m:
        ram = f"{m.group(1)}GB"
        storage = f"{m.group(2)}GB"
    else:
        m = re.search(r"(\d+)\s*гб,\s*(\d+)\s*тб", low)
        if m:
            ram = f"{m.group(1)}GB"
            storage = f"{m.group(2)}TB"

    color = ""
    for ru, en in COLOR_RU.items():
        if ru in low:
            color = en
            break
    if "space black" in low or "чёрный космос" in low or "черный космос" in low:
        color = "Space Black"
    if "серебрист" in low:
        color = "Silver"

    wp_name = wp.title().replace("Macbook", "MacBook")
    if ram:
        wp_name += f" {ram}/{storage}" if storage else f" {ram}"
    if color:
        wp_name += f" {color}"

    return {
        "wp_name": wp_name,
        "match_key": mac_match_key(wp_name or raw),
    }


def scrape_catalog() -> list[dict]:
    cached = load_catalog_cache("mac")
    if cached:
        log.info("Using cached Mac catalog (%d items)", len(cached))
        return cached
    catalog = scrape_catalog_pages(
        MAC_CATALOGS,
        parse_pitergsm_mac,
        name_filter=lambda name: "macbook" in name.lower() or "mac mini" in name.lower(),
    )
    if catalog:
        save_catalog_cache("mac", catalog)
    return catalog


def pick_catalog_item(wp_name: str, by_key: dict[str, dict], by_model: dict[str, list[dict]]) -> dict | None:
    mk = mac_match_key(wp_name)
    if mk in by_key:
        return by_key[mk]
    model = model_key_from_match_key(mk)
    pool = by_model.get(model, [])
    if not pool:
        m = re.search(r"macbook\s+(pro|air)\s+(\d+)", model)
        if m:
            prefix = f"macbook {m.group(1)} {m.group(2)}"
            pool = [item for items in by_model.values() for item in items if item["match_key"].startswith(prefix)]
    if not pool:
        return None
    chip = extract_chip(wp_name)
    if chip:
        chip_pool = [p for p in pool if chip in p.get("match_key", "")]
        if chip_pool:
            pool = chip_pool
    return pool[0]


def build_mac_specs_index(
    catalog: list[dict],
    needed_keys: set[str],
    wp_names_by_key: dict[str, str],
) -> dict[str, dict]:
    return build_specs_index(
        catalog,
        needed_keys,
        wp_names_by_key,
        pick_catalog_item,
        merge_variant_into_specs,
        model_key_from_match_key,
        normalize_mac_specs,
    )
