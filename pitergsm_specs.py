"""Parse iPhone specs from pitergsm.ru product pages."""
from __future__ import annotations

import html
import json
import logging
import re
import time
from html import unescape
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from iphone_matching import (
    infer_wp_sim,
    iphone_match_key,
    model_key_from_match_key,
    sim_priority,
)
from product_descriptions import merge_variant_into_specs

log = logging.getLogger("pitergsm")

PITERGSM_CATALOG = "https://pitergsm.ru/catalog/phones/iphone/"
PITERGSM_PAGES = 27

COLOR_RU = {
    "белый": "White",
    "чёрный": "Black",
    "черный": "Black",
    "красный": "Red",
    "синий": "Blue",
    "жёлтый": "Yellow",
    "желтый": "Yellow",
    "зелёный": "Green",
    "зеленый": "Green",
    "голубой": "Blue",
    "синий": "Blue",
    "оранжевый": "Orange",
    "фиолетовый": "Purple",
    "розовый": "Pink",
    "красный": "Red",
    "жёлтый": "Yellow",
    "желтый": "Yellow",
    "серебристый": "Silver",
    "золотистый": "Gold",
    "золото": "Gold",
    "серый": "Gray",
    "бронзовый": "Desert Titanium",
    "натуральный": "Natural Titanium",
    "титановый черный": "Black Titanium",
    "титановый белый": "White Titanium",
}

PSPECS_RE = re.compile(
    r'<div class="pspecs__name"[^>]*>\s*([^<]+?)\s*</div>\s*'
    r'<div class="pspecs__val"[^>]*>\s*([^<]+?)\s*</div>',
    re.S,
)
SPECS_RE = re.compile(
    r'<div class="specs__name"[^>]*>\s*([^<]+?)\s*</div>\s*'
    r'<div class="specs__val"[^>]*>\s*([^<]+?)\s*</div>',
    re.S,
)

KEY_MAP = {
    "Диагональ экрана, дюйм": "Диагональ дисплея",
    "ОС телефоны": "Версия OS",
    "Технология экрана": "Тип экрана",
    "Плотность пикселей, ppi": "Число пикселей на дюйм(PPI)",
    "Емкость аккумулятора, mAh": "Ёмкость аккумулятора",
    "Габариты (ШxВxГ), мм": "Размеры",
    "Вес, г": "Вес",
    "Интерфейсы": "Разъёмы",
    "Стандарт Wi-Fi": "Беспроводные интерфейсы",
    "Bluetooth": "Bluetooth",
    "Версия Bluetooth": "Версия Bluetooth",
}


def fetch_url(url: str, *, retries: int = 5) -> str:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
    }
    last_exc: Exception | None = None
    for attempt in range(retries):
        req = Request(url, headers=headers)
        try:
            with urlopen(req, timeout=45) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except HTTPError as exc:
            last_exc = exc
            if exc.code in (403, 429, 503) and attempt + 1 < retries:
                time.sleep(2.5 * (attempt + 1))
                continue
            raise
        except URLError as exc:
            last_exc = exc
            if attempt + 1 < retries:
                time.sleep(1.0)
                continue
            raise
    if last_exc:
        raise last_exc
    raise RuntimeError(f"fetch failed: {url}")


def clean_spec_key(name: str) -> str:
    return re.sub(r"\s+:\s*$", "", re.sub(r"\s+", " ", name.strip()))


def normalize_color_token(color: str) -> str:
    c = color.strip()
    low = c.lower()
    if "titanium" in low or "cosmic" in low or "mist" in low or "deep" in low:
        return c.title() if c.islower() else c
    mapping = {
        "desert": "Desert Titanium",
        "black": "Black",
        "white": "White",
        "natural": "Natural Titanium",
        "orange": "Cosmic Orange",
        "blue": "Deep Blue",
        "silver": "Silver",
        "gold": "Gold",
        "pink": "Pink",
        "green": "Green",
        "purple": "Purple",
        "yellow": "Yellow",
        "gray": "Gray",
        "grey": "Gray",
    }
    return mapping.get(low, c.title())


def parse_pitergsm_sim(text: str) -> str:
    low = text.lower()
    if "dual sim" in low or "dualsim" in low or "2 sim" in low:
        return "dualsim"
    if re.search(r"\besim\b", low) and "sim+" not in low and "nano" not in low:
        return "esim"
    if "nano" in low and "esim" in low:
        return "sim+esim"
    if "sim+esim" in low or "sim + esim" in low:
        return "sim+esim"
    return "sim+esim"


def parse_pitergsm_color(raw: str) -> str:
    t = raw.lower()
    m = re.search(r",\s*([^(]+?)(?:\s*\(|$)", raw)
    if m:
        token = m.group(1).strip()
        for ru, en in COLOR_RU.items():
            if ru in token.lower():
                return en
        return normalize_color_token(token)
    m = re.search(r"\(([^)]+)\)", raw)
    if m:
        ru = m.group(1).strip().lower()
        return COLOR_RU.get(ru, normalize_color_token(ru))
    return ""


def parse_pitergsm_iphone(name: str) -> dict:
    raw = html.unescape(name)
    t = raw.lower()
    t = re.sub(r"^смартфон\s+", "", t)
    t = re.sub(r"^apple\s+", "", t)
    sim = parse_pitergsm_sim(t)
    color = parse_pitergsm_color(raw)
    work = t
    work = re.sub(r"\([^)]*\)", "", work)
    work = re.sub(r"\bdual\s*sim\b", "", work)
    work = re.sub(r"\besim\b", "", work)
    work = re.sub(r",\s*[^,]+$", "", work)
    work = re.sub(r"\s+", " ", work).strip()

    parts = ["iPhone"]
    if re.search(r"\biphone\s+air\b", work) and not re.search(r"\biphone\s+17\s+air\b", work):
        parts.append("17 Air")
        m = re.search(r"(\d+)\s*(gb|tb)\b", work, re.I)
        if m:
            storage = m.group(1) + m.group(2).upper()
            if storage == "1024GB":
                storage = "1TB"
            parts.append(storage)
    else:
        m = re.search(
            r"iphone\s+(\d+e?)\s*(plus|pro\s+max|pro|max)?\s*(\d+\s*(?:gb|tb))?",
            work,
            re.I,
        )
        if m:
            gen = m.group(1)
            if gen.lower().endswith("e"):
                gen = gen[:-1] + "e"
            variant = (m.group(2) or "").strip()
            storage = (m.group(3) or "").replace(" ", "").upper()
            label = gen
            if variant:
                label = f"{gen} {variant.title()}"
            parts.append(label)
            if storage:
                if storage == "1024GB":
                    storage = "1TB"
                parts.append(storage)

    if color:
        if color.endswith("Titanium") or color in ("Cosmic Orange", "Deep Blue", "Mist Blue"):
            parts.append(color)
        else:
            parts.append(color)

    wp_name = " ".join(parts)
    if sim == "esim":
        wp_name += " eSim"
    elif sim == "dualsim":
        wp_name += " dualSim"

    return {
        "wp_name": wp_name,
        "sim": sim,
        "match_key": iphone_match_key(wp_name, sim),
        "color": color,
    }


def normalize_pitergsm_specs(raw: dict[str, str]) -> dict[str, str]:
    specs: dict[str, str] = {}
    for key, value in raw.items():
        clean_key = KEY_MAP.get(key, key)
        val = unescape(value.strip())
        if clean_key == "Диагональ дисплея" and val and not val.endswith('"'):
            val = f'{val}"'
        if clean_key == "Процессор" and val and not val.lower().startswith("apple"):
            val = f"Apple {val}"
        specs[clean_key] = val
    if "Bluetooth" in specs and "Беспроводные интерфейсы" in specs:
        specs["Беспроводные интерфейсы"] += f", Bluetooth {specs.pop('Версия Bluetooth', specs.get('Bluetooth', ''))}"
    elif specs.get("Стандарт Wi-Fi"):
        wifi = specs.pop("Стандарт Wi-Fi", "")
        bt = specs.pop("Версия Bluetooth", specs.get("Bluetooth", ""))
        specs["Беспроводные интерфейсы"] = ", ".join(x for x in [f"Wi‑Fi {wifi}", f"Bluetooth {bt}" if bt else ""] if x)
    return specs


def parse_product_page(url: str, page_html: str | None = None) -> dict[str, str]:
    page = page_html or fetch_url(url)
    raw: dict[str, str] = {}
    for name, value in PSPECS_RE.findall(page):
        raw[clean_spec_key(name)] = value
    for name, value in SPECS_RE.findall(page):
        raw[clean_spec_key(name)] = value
    return normalize_pitergsm_specs(raw)


def scrape_catalog() -> list[dict]:
    products: list[dict] = []
    seen_keys: set[str] = set()

    for page_num in range(1, PITERGSM_PAGES + 1):
        url = PITERGSM_CATALOG if page_num == 1 else f"{PITERGSM_CATALOG}?PAGEN_2={page_num}"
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
                name = item.get("name", "").strip()
                source_url = item.get("url", "")
                if not name or not source_url:
                    continue
                if not source_url.startswith("http"):
                    source_url = f"https://pitergsm.ru{source_url}"
                parsed = parse_pitergsm_iphone(name)
                if parsed["match_key"] in seen_keys:
                    continue
                seen_keys.add(parsed["match_key"])
                products.append(
                    {
                        "name": html.unescape(name),
                        "wp_name": parsed["wp_name"],
                        "match_key": parsed["match_key"],
                        "sim": parsed["sim"],
                        "url": source_url,
                    }
                )
                page_items += 1

        log.info("Page %d: %d new items (total %d)", page_num, page_items, len(products))
        if page_items == 0 and page_num > 1:
            break
        time.sleep(0.35)

    log.info("Catalog: %d unique iPhone variants", len(products))
    return products


def pick_catalog_item(wp_name: str, by_key: dict[str, dict], by_model: dict[str, list[dict]]) -> dict | None:
    mk = iphone_match_key(wp_name)
    if mk in by_key:
        return by_key[mk]

    model = model_key_from_match_key(mk)
    pool = by_model.get(model, [])
    if not pool:
        return None

    wp_sim = infer_wp_sim(wp_name)
    if wp_sim == "esim":
        esim = [p for p in pool if p["sim"] == "esim"]
        if esim:
            return min(esim, key=lambda p: p["name"])
    if wp_sim in ("sim+esim", "dualsim", ""):
        physical = [p for p in pool if p["sim"] in ("sim+esim", "dualsim")]
        if physical:
            return min(physical, key=lambda p: (sim_priority(p["sim"]), p["name"]))
    return min(pool, key=lambda p: (sim_priority(p["sim"]), p["name"]))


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
                specs_by_url[url] = parse_product_page(url)
            except (HTTPError, URLError) as exc:
                log.warning("Failed specs %s: %s", url, exc)
                continue
            time.sleep(delay)

        specs = merge_variant_into_specs(wp_name or cat_item["wp_name"], specs_by_url[url])
        index[key] = {
            "url": url,
            "wp_name": wp_name or cat_item["wp_name"],
            "match_key": key,
            "specs": specs,
        }

    log.info("Specs index: %d products", len(index))
    return index
