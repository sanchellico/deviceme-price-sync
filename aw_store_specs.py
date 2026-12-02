"""Parse iPhone catalog and specs from aw-store.ru."""
from __future__ import annotations

import logging
import re
import time
from html import unescape
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from iphone_matching import iphone_match_key

log = logging.getLogger("aw_store")

BASE = "https://aw-store.ru"
IPHONE_SLUGS = [
    "iphone_air",
    "iphone_17e",
    "iphone_17",
    "iphone_17_pro_",
    "iphone_17_pro_max",
    "iphone_16_plus",
    "iphone_16",
    "iphone_15",
]

CHAR_RE = re.compile(
    r'class="char_name"[^>]*>.*?<span[^>]*>([^<]+)</span>.*?'
    r'class="char_value"[^>]*>.*?<span[^>]*>([^<]+)</span>',
    re.S,
)


def fetch_url(url: str) -> str:
    req = Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; DeviceMeBot/1.0)"})
    with urlopen(req, timeout=45) as resp:
        return resp.read().decode("utf-8", errors="replace")


def aw_store_title_to_wp_name(title: str) -> str:
    t = title.strip()
    t = re.sub(r"^Apple\s+", "", t, flags=re.I)
    sim_suffix = ""
    if re.search(r"\(e\s*sim\)", t, re.I):
        sim_suffix = " eSim"
        t = re.sub(r"\s*\([^)]*e\s*sim[^)]*\)\s*", " ", t, flags=re.I)
    elif re.search(r"\(sim\s*\+\s*e\s*sim\)", t, re.I):
        t = re.sub(r"\s*\([^)]*sim\s*\+\s*e\s*sim[^)]*\)\s*", " ", t, flags=re.I)
    else:
        t = re.sub(r"\s*\([^)]+\)\s*", " ", t)
    t = re.sub(r"(\d+)\s*Gb\b", lambda m: f"{m.group(1)}GB", t, flags=re.I)
    t = re.sub(r"(\d+)\s*Tb\b", lambda m: f"{m.group(1)}TB", t, flags=re.I)
    t = re.sub(r"\s+", " ", t).strip()
    return f"{t}{sim_suffix}"


def infer_sim_from_aw_title(title: str) -> str:
    if re.search(r"\(e\s*sim\)", title, re.I):
        return "esim"
    if re.search(r"\(sim\s*\+\s*e\s*sim\)", title, re.I):
        return "sim+esim"
    return ""


def scrape_category(slug: str, max_pages: int = 8) -> list[dict]:
    items: list[dict] = []
    seen_urls: set[str] = set()

    for page in range(1, max_pages + 1):
        url = f"{BASE}/catalog/iphone/{slug}/"
        if page > 1:
            url += f"?PAGEN_1={page}"
        try:
            page_html = fetch_url(url)
        except (HTTPError, URLError) as exc:
            log.error("Failed %s: %s", url, exc)
            break

        cards = re.findall(
            r'<div class="item-title".*?href="([^"]+)".*?<span[^>]*>([^<]+)</span>',
            page_html,
            re.S,
        )
        if not cards:
            ids = sorted(set(re.findall(rf"/catalog/iphone/{re.escape(slug)}/(\d+)/", page_html)))
            cards = [(f"/catalog/iphone/{slug}/{pid}/", "") for pid in ids]

        new = 0
        for href, raw_name in cards:
            if not re.search(r"/\d+/?$", href):
                continue
            full_url = href if href.startswith("http") else f"{BASE}{href}"
            if full_url in seen_urls:
                continue
            seen_urls.add(full_url)
            title = unescape(raw_name.strip()) or ""
            if not title:
                try:
                    detail = fetch_url(full_url)
                    m = re.search(r"<h1[^>]*>([^<]+)</h1>", detail)
                    title = unescape(m.group(1).strip()) if m else ""
                except (HTTPError, URLError):
                    continue
            wp_name = aw_store_title_to_wp_name(title)
            sim = infer_sim_from_aw_title(title)
            items.append(
                {
                    "url": full_url,
                    "title": title,
                    "wp_name": wp_name,
                    "match_key": iphone_match_key(wp_name, sim),
                }
            )
            new += 1

        log.info("%s page %d: %d new (total %d)", slug, page, new, len(items))
        if new == 0 and page > 1:
            break
        time.sleep(0.35)

    return items


def parse_product_specs(url: str, html: str | None = None) -> dict:
    page = html or fetch_url(url)
    specs: dict[str, str] = {}
    for key, value in CHAR_RE.findall(page):
        specs[unescape(key.strip())] = unescape(value.strip())

    m = re.search(r"<h1[^>]*>([^<]+)</h1>", page)
    title = unescape(m.group(1).strip()) if m else ""
    wp_name = aw_store_title_to_wp_name(title) if title else ""

    return {
        "url": url,
        "title": title,
        "wp_name": wp_name,
        "specs": specs,
        "match_key": iphone_match_key(wp_name, infer_sim_from_aw_title(title)) if wp_name else "",
    }


def scrape_iphone_catalog() -> list[dict]:
    catalog: list[dict] = []
    seen_keys: set[str] = set()
    for slug in IPHONE_SLUGS:
        for item in scrape_category(slug):
            if item["match_key"] in seen_keys:
                continue
            seen_keys.add(item["match_key"])
            catalog.append(item)
    log.info("Catalog: %d unique iPhone variants", len(catalog))
    return catalog


def build_specs_index(catalog: list[dict], delay: float = 0.25) -> dict[str, dict]:
    """Fetch product pages and index by match_key."""
    index: dict[str, dict] = {}
    for i, item in enumerate(catalog, 1):
        key = item["match_key"]
        if key in index:
            continue
        try:
            parsed = parse_product_specs(item["url"])
        except (HTTPError, URLError) as exc:
            log.warning("Specs failed %s: %s", item["url"], exc)
            continue
        parsed["catalog_title"] = item.get("title", "")
        index[key] = parsed
        if i % 10 == 0:
            log.info("Fetched specs %d/%d", i, len(catalog))
        time.sleep(delay)
    log.info("Specs index: %d products", len(index))
    return index
