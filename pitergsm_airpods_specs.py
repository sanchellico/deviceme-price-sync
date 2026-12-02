"""Parse AirPods specs from pitergsm.ru."""
from __future__ import annotations

import html
import logging

from airpods_descriptions import merge_variant_into_specs, normalize_airpods_specs
from airpods_matching import airpods_match_key, fallback_model_key, model_key_from_match_key
from pitergsm_shared import build_specs_index, load_catalog_cache, save_catalog_cache, scrape_catalog_pages

log = logging.getLogger("pitergsm")

AIRPODS_CATALOGS = ("https://pitergsm.ru/catalog/audio/naushniki/airpods/",)


def parse_pitergsm_airpods(name: str) -> dict:
    raw = html.unescape(name)
    low = raw.lower()
    if "airpods" not in low:
        return {"wp_name": "", "match_key": ""}
    from airpods_matching import normalize_airpods_model

    model = normalize_airpods_model(raw)
    wp_name = model.replace("airpods", "AirPods").title()
    return {"wp_name": wp_name, "match_key": airpods_match_key(wp_name)}


def scrape_catalog() -> list[dict]:
    cached = load_catalog_cache("airpods")
    if cached:
        log.info("Using cached AirPods catalog (%d items)", len(cached))
        return cached
    catalog = scrape_catalog_pages(
        AIRPODS_CATALOGS,
        parse_pitergsm_airpods,
        name_filter=lambda name: "airpods" in name.lower(),
    )
    if catalog:
        save_catalog_cache("airpods", catalog)
    return catalog


def pick_catalog_item(wp_name: str, by_key: dict[str, dict], by_model: dict[str, list[dict]]) -> dict | None:
    mk = airpods_match_key(wp_name)
    if mk in by_key:
        return by_key[mk]
    fb = fallback_model_key(mk)
    if fb in by_key:
        return by_key[fb]
    if by_model.get(mk):
        return by_model[mk][0]
    if by_model.get(fb):
        return by_model[fb][0]
    return None


def build_airpods_specs_index(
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
        normalize_airpods_specs,
    )
