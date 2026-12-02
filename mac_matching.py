"""Match keys for Mac WooCommerce products."""
from __future__ import annotations

import re

COLOR_TOKENS = (
    "space black",
    "space gray",
    "space grey",
    "silver",
    "starlight",
    "midnight",
    "sky blue",
    "indigo",
    "citrus",
    "blush",
    "black",
    "gray",
    "grey",
)


def normalize_wp_mac_name(name: str) -> str:
    n = name.strip()
    n = re.sub(r"[\U0001F1E0-\U0001F1FF]{2}", "", n).strip()
    n = re.sub(r"\bChip\b", "", n, flags=re.I)
    n = re.sub(r"\bMAX\b", "Max", n)
    n = re.sub(r"\s+", " ", n).strip()
    return n


def extract_chip(text: str) -> str:
    low = text.lower()
    if re.search(r"\ba18\b", low):
        return "a18"
    m = re.search(r"\bm(\d)\s*max\b", low, re.I)
    if m:
        return f"m{m.group(1)} max"
    m = re.search(r"\bm(\d)\s*pro\b", low, re.I)
    if m:
        return f"m{m.group(1)} pro"
    m = re.search(r"\bm(\d)\b", low, re.I)
    if m:
        return f"m{m.group(1)}"
    return ""


def normalize_mac_model(text: str) -> str:
    t = normalize_wp_mac_name(text).lower()
    t = re.sub(r"^ноутбук\s+", "", t)
    t = re.sub(r"^apple\s+", "", t)

    chip = extract_chip(t)
    if "mac mini" in t:
        return f"mac mini {chip}" if chip else "mac mini"
    if "macbook neo" in t:
        return "macbook neo 13"
    m = re.search(r"macbook\s+(pro|air)\s+(\d+)", t, re.I)
    if m:
        line = f"macbook {m.group(1)} {m.group(2)}"
        return f"{line} {chip}".strip() if chip else line
    return re.sub(r"\s+", " ", t).strip()


def mac_match_key(text: str) -> str:
    return normalize_mac_model(text)


def model_key_from_match_key(match_key: str) -> str:
    return match_key


def is_enrichable_mac(name: str) -> bool:
    low = normalize_wp_mac_name(name).lower()
    return low.startswith("macbook") or low.startswith("mac mini")


def parse_mac_config(name: str) -> tuple[str, str]:
    """Return (ram_gb, storage) strings like 16GB / 512GB."""
    text = normalize_wp_mac_name(name)
    storage = ""
    ram = ""

    for ram_val, store_val in re.findall(
        r"(\d+)\s*/\s*(\d+\s*(?:GB|TB|tb)|\d+)",
        text,
        re.I,
    ):
        store_raw = store_val.strip()
        if re.search(r"tb|gb", store_raw, re.I):
            storage = re.sub(r"\s+", "", store_raw).upper().replace("TB", "TB").replace("GB", "GB")
        else:
            store_num = int(re.sub(r"\D", "", store_raw) or "0")
            if store_num >= 256:
                storage = f"{store_num}GB" if store_num < 1000 else f"{store_num // 1024}TB"
            else:
                ram = f"{ram_val}GB"
                if store_num >= 256:
                    storage = f"{store_num}GB"

    if not ram:
        m = re.search(r"\b(\d+)\s*/\s*(\d+)", text)
        if m:
            ram = f"{m.group(1)}GB"
            store_num = int(m.group(2))
            if store_num >= 256:
                storage = f"{store_num}GB"
            elif store_num >= 1 and store_num <= 8:
                storage = f"{store_num}TB"

    m = re.search(r"\b(\d+)\s*GB\b", text, re.I)
    if m and not storage:
        storage = f"{m.group(1)}GB"
    return ram, storage


def parse_mac_color(name: str) -> str:
    for pattern, label in (
        (r"\bSpace Black\b", "Space Black"),
        (r"\bSpace Gray\b", "Space Gray"),
        (r"\bSpace Grey\b", "Space Gray"),
        (r"\bStarlight\b", "Starlight"),
        (r"\bMidnight\b", "Midnight"),
        (r"\bSky Blue\b", "Sky Blue"),
        (r"\bIndigo\b", "Indigo"),
        (r"\bCitrus\b", "Citrus"),
        (r"\bBlush\b", "Blush"),
        (r"\bSilver\b", "Silver"),
        (r"\bBlack\b", "Black"),
        (r"\bGray\b", "Gray"),
        (r"\bGrey\b", "Gray"),
    ):
        if re.search(pattern, name, re.I):
            return label
    return ""
