"""Match keys for iPad WooCommerce products."""
from __future__ import annotations

import re

COLOR_TOKENS = (
    "space black",
    "space gray",
    "space grey",
    "silver",
    "starlight",
    "purple",
    "blue",
    "pink",
    "yellow",
    "black",
    "gray",
    "grey",
)


GENERATION_YEAR_MAP = {
    ("mini", 2024): "7",
    ("mini", 2021): "6",
    ("base", 2025): "11",
    ("base", 2022): "10",
    ("base", 2021): "9",
}


def extract_generation_year(text: str) -> int | None:
    match = re.search(r"\((20\d{2})\)", text)
    return int(match.group(1)) if match else None


def normalize_wp_ipad_name(name: str) -> str:
    n = name.strip()
    n = re.sub(r"[\U0001F1E0-\U0001F1FF]{2}", "", n).strip()
    n = re.sub(r"^ipad\b", "iPad", n, flags=re.I)
    n = re.sub(r"\bIpad\b", "iPad", n)
    n = re.sub(r"\biPad\s+2025\b", "iPad 11", n, flags=re.I)
    n = re.sub(r"\b(\d+)\s*GB\b", r"\1GB", n, flags=re.I)
    n = re.sub(r"\b(\d+)\s*TB\b", r"\1TB", n, flags=re.I)
    n = re.sub(r"\bWiFi\b", "Wi-Fi", n, flags=re.I)
    n = re.sub(r"\bWIFI\b", "Wi-Fi", n)
    return re.sub(r"\s+", " ", n).strip()


def infer_ipad_connectivity(name: str) -> str:
    low = name.lower()
    if "lte" in low or "cellular" in low or "+ cellular" in low:
        return "lte"
    return "wifi"


def normalize_connectivity(value: str) -> str:
    low = value.lower()
    if "cellular" in low or "lte" in low:
        return "lte"
    return "wifi"


def _strip_variant_tail(text: str) -> str:
    t = text.lower()
    t = re.sub(r"^планшет\s+", "", t)
    t = re.sub(r"^apple\s+", "", t)
    t = re.sub(r"\(20\d{2}\)", "", t)
    t = re.sub(r"\([^)]*\)", "", t)
    t = re.sub(r"\b\d+\s*(?:gb|tb)\b", "", t)
    t = re.sub(r"\b(?:wi-fi|wifi|wi‑fi)\b.*$", "", t)
    t = re.sub(r"\b(?:lte|cellular)\b.*$", "", t)
    t = re.sub(r",.*$", "", t)
    for color in COLOR_TOKENS:
        t = re.sub(rf"\b{re.escape(color)}\b", "", t)
    t = re.sub(r"\b20\d{2}\b", "", t)
    t = re.sub(r"\bm[2345]\b", "", t)
    return re.sub(r"\s+", " ", t).strip()


def normalize_ipad_model(text: str) -> str:
    raw = normalize_wp_ipad_name(text)
    year = extract_generation_year(text)
    t = _strip_variant_tail(raw)

    m = re.search(r"ipad\s+pro\s+(\d{2})", t, re.I)
    if m:
        return f"ipad pro {m.group(1)}"

    m = re.search(r"ipad\s+air\s+(\d{2})", t, re.I)
    if m:
        return f"ipad air {m.group(1)}"

    m = re.search(r"ipad\s+mini\s+(\d+)", t, re.I)
    if m:
        return f"ipad mini {m.group(1)}"

    if year:
        gen = GENERATION_YEAR_MAP.get(("mini", year))
        if gen and re.search(r"ipad\s+mini\b", t, re.I):
            return f"ipad mini {gen}"

    if year and re.search(r"\bipad\b", t, re.I) and not re.search(r"\b(?:pro|air|mini)\b", t, re.I):
        gen = GENERATION_YEAR_MAP.get(("base", year))
        if gen:
            return f"ipad {gen}"

    m = re.search(r"\bipad\s+(\d{2})\b", t, re.I)
    if m and not re.search(r"\b(?:pro|air|mini)\b", t, re.I):
        return f"ipad {m.group(1)}"

    return _strip_variant_tail(raw)


def ipad_match_key(text: str, connectivity: str = "") -> str:
    model = normalize_ipad_model(text)
    conn = normalize_connectivity(connectivity) if connectivity else infer_ipad_connectivity(text)
    return f"{model}|{conn}"


def model_key_from_match_key(match_key: str) -> str:
    return match_key.split("|", 1)[0]


def connectivity_from_match_key(match_key: str) -> str:
    return match_key.split("|", 1)[1] if "|" in match_key else ""


def connectivity_priority(conn: str) -> int:
    return {"wifi": 0, "lte": 1, "": 2}.get(conn, 3)


def is_enrichable_ipad(name: str) -> bool:
    return normalize_wp_ipad_name(name).lower().startswith("ipad")
