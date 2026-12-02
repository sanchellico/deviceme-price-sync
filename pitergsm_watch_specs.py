"""Parse Apple Watch specs from pitergsm.ru."""
from __future__ import annotations

import html
import logging

from pitergsm_shared import build_specs_index, load_catalog_cache, save_catalog_cache, scrape_catalog_pages
from watch_descriptions import merge_variant_into_specs, normalize_watch_specs
from watch_matching import extract_watch_size, model_key_from_match_key, normalize_watch_model, watch_match_key

log = logging.getLogger("pitergsm")

WATCH_CATALOGS = ("https://pitergsm.ru/catalog/watch/apple-watch/",)


def parse_pitergsm_watch(name: str) -> dict:
    raw = html.unescape(name)
    low = raw.lower()
    if "apple watch" not in low and "умные часы" not in low:
        return {"wp_name": "", "match_key": ""}

    wp = normalize_watch_model(raw).title().replace("Se", "SE")
    size = extract_watch_size(raw)
    wp_name = wp
    if size:
        wp_name += f" {size}"

    return {
        "wp_name": wp_name,
        "match_key": watch_match_key(wp_name),
    }


def scrape_catalog() -> list[dict]:
    cached = load_catalog_cache("watch")
    if cached:
        log.info("Using cached Watch catalog (%d items)", len(cached))
        return cached
    catalog = scrape_catalog_pages(
        WATCH_CATALOGS,
        parse_pitergsm_watch,
        name_filter=lambda name: "apple watch" in name.lower() or "умные часы" in name.lower(),
    )
    if catalog:
        save_catalog_cache("watch", catalog)
    return catalog


def pick_catalog_item(wp_name: str, by_key: dict[str, dict], by_model: dict[str, list[dict]]) -> dict | None:
    mk = watch_match_key(wp_name)
    if mk in by_key:
        return by_key[mk]
    model = model_key_from_match_key(mk)
    size = extract_watch_size(wp_name)
    pool = by_model.get(model, [])
    if size:
        sized = [p for p in pool if p["match_key"].endswith(f"|{size}")]
        if sized:
            return sized[0]
    if pool:
        return pool[0]
    from watch_matching import fallback_model_key

    fb = fallback_model_key(model)
    pool = by_model.get(fb, [])
    if size:
        sized = [p for p in pool if p["match_key"].endswith(f"|{size}")]
        if sized:
            return sized[0]
    return pool[0] if pool else None


def build_watch_specs_index(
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
        normalize_watch_specs,
    )
