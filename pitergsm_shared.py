"""Shared pitergsm.ru catalog scraping helpers."""
from __future__ import annotations

import html
import json
import logging
import re
import time
from collections.abc import Callable
from pathlib import Path
from urllib.error import HTTPError, URLError

from pitergsm_specs import fetch_url, parse_product_page

log = logging.getLogger("pitergsm")
CACHE_DIR = Path(__file__).resolve().parent / ".pitergsm_cache"


def load_catalog_cache(name: str, max_age_sec: int = 6 * 3600) -> list[dict] | None:
    path = CACHE_DIR / f"{name}.json"
    if not path.exists():
        return None
    if time.time() - path.stat().st_mtime > max_age_sec:
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def save_catalog_cache(name: str, catalog: list[dict]) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / f"{name}.json"
    path.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")


def scrape_catalog_pages(
    base_urls: tuple[str, ...],
    parse_item: Callable[[str], dict],
    *,
    name_filter: Callable[[str], bool] | None = None,
    max_pages: int = 12,
    delay: float = 0.8,
) -> list[dict]:
    products: list[dict] = []
    seen_keys: set[str] = set()

    for base_url in base_urls:
        page_num = 1
        while page_num <= max_pages:
            url = base_url if page_num == 1 else f"{base_url}?PAGEN_2={page_num}"
            log.info("Fetching %s", url)
            try:
                page = fetch_url(url)
            except (HTTPError, URLError) as exc:
                log.error("Failed %s: %s", url, exc)
                break

            page_items = 0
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
                    name = html.unescape(item.get("name", "").strip())
                    source_url = item.get("url", "")
                    if not name or not source_url:
                        continue
                    if name_filter and not name_filter(name):
                        continue
                    if not source_url.startswith("http"):
                        source_url = f"https://pitergsm.ru{source_url}"

                    parsed = parse_item(name)
                    match_key = parsed.get("match_key", "")
                    if not match_key or match_key in seen_keys:
                        continue
                    seen_keys.add(match_key)
                    products.append(
                        {
                            "name": name,
                            "url": source_url,
                            **parsed,
                        }
                    )
                    page_items += 1

            log.info("%s page %d: %d new (total %d)", base_url, page_num, page_items, len(products))
            if page_items == 0 and page_num > 1:
                break
            page_num += 1
            time.sleep(delay)

    return products


def build_specs_index(
    catalog: list[dict],
    needed_keys: set[str],
    wp_names_by_key: dict[str, str],
    pick_item: Callable[[str, dict[str, dict], dict[str, list[dict]]], dict | None],
    merge_specs: Callable[[str, dict[str, str]], dict[str, str]],
    model_key_from_match_key: Callable[[str], str],
    normalize_specs: Callable[[dict[str, str]], dict[str, str]] | None = None,
    delay: float = 0.6,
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
            cat_item = pick_item(wp_name, by_key, by_model)
        if not cat_item:
            log.warning("No pitergsm catalog match for %s", wp_name or key)
            continue

        url = cat_item["url"]
        if url not in specs_by_url:
            try:
                raw = parse_product_page(url)
                specs_by_url[url] = normalize_specs(raw) if normalize_specs else raw
            except (HTTPError, URLError) as exc:
                log.warning("Failed specs %s: %s", url, exc)
                continue
            time.sleep(delay)

        merged_name = wp_name or cat_item.get("wp_name", "")
        specs = merge_specs(merged_name, specs_by_url[url])
        index[key] = {
            "url": url,
            "wp_name": merged_name,
            "match_key": key,
            "specs": specs,
        }

    log.info("Specs index: %d products", len(index))
    return index
