"""Canonical iPad SKU parsing, dedup keys, display lines, and sort order.

Naming reference (Apple / market):
- iPad (A16) = 11th gen, 2025, 11-inch entry model
- iPad Air 6 / Air M2 = 2024; Air 7 / M3 = 2025; Air 8 / M4 = 2026 (11\" / 13\")
- iPad mini 7 / A17 Pro = 2024; mini 8 / A20 Pro = 2026
"""
from __future__ import annotations

import re
from typing import Optional

AIR_GEN = {6: ("m2", 2024), 7: ("m3", 2025), 8: ("m4", 2026)}
CHIP_YEAR = {"m2": 2024, "m3": 2025, "m4": 2026, "m1": 2021, "a16": 2025, "a17": 2024, "a20": 2026}

COLOR_ORDER = (
    "space gray",
    "space grey",
    "black",
    "midnight",
    "starlight",
    "silver",
    "blue",
    "purple",
    "pink",
    "yellow",
    "green",
    "orange",
)

COLOR_PHRASES = (
    "space gray",
    "space grey",
    "space black",
    "starlight",
    "midnight",
    "silver",
    "purple",
    "yellow",
    "orange",
    "starlight",
    "indigo",
    "blue",
    "pink",
    "green",
    "black",
    "gray",
    "grey",
)

CONN_RANK = {"wifi": 0, "cellular": 1}

FAMILY_LABEL = {
    "air": "iPad Air",
    "mini": "iPad mini",
    "a16": "iPad",
    "pro": "iPad Pro",
}

CHIP_LABEL = {
    "m1": "M1",
    "m2": "M2",
    "m3": "M3",
    "m4": "M4",
    "m5": "M5",
    "a16": "A16",
    "a17": "A17 Pro",
    "a20": "A20 Pro",
}


def _prep(raw: str) -> str:
    t = (raw or "").lower().strip().replace("**", "").replace("`", "")
    t = re.sub(r"[\U0001F1E0-\U0001F1FF]+", " ", t)
    t = re.sub(r"[📱✏️🆕•]", " ", t)
    t = re.sub(r"\s*\(?\s*20\d{2}\s*\)?\s*", " ", t)
    t = re.sub(r"[-–]\s*[\d.]+\s*$", "", t)
    t = re.sub(r"\b\d{1,3}(?:\.\d{3})+\s*(?:₽|р)?\s*$", "", t)
    t = re.sub(r"\b\d{4,6}\b\s*(?:₽|р)?\s*$", "", t)
    t = re.sub(r"\b(?=[a-z]*\d)(?=\d*[a-z])[a-z0-9]{4,10}\b", " ", t)
    t = re.sub(r"wi[\-‑\s]*fi", "wifi", t)
    t = re.sub(r"\b5g\b", "cellular", t)
    t = re.sub(r"\b(lte|cellular|cell)\b", "cellular", t)
    t = re.sub(r"wifi\s*\+\s*cell(?:ular)?", "cellular", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def extract_country_flags(raw: str) -> str:
    return "".join(re.findall(r"[\U0001F1E0-\U0001F1FF]{2}", raw or ""))


def _extract_storage(t: str) -> int:
    m = re.search(r"\b(\d+)\s*tb\b", t)
    if m:
        return int(m.group(1)) * 1024
    m = re.search(r"\b(128|256|512|64|32|1024|2048)\b", t)
    if m:
        v = int(m.group(1))
        if v == 1024:
            return 1024
        if v == 2048:
            return 2048
        return v
    m = re.search(r"\b1\s*tb\b", t)
    if m:
        return 1024
    m = re.search(r"\b2\s*tb\b", t)
    if m:
        return 2048
    return 0


def _extract_conn(t: str) -> str:
    if re.search(r"cellular|lte|\+cell|5g", t):
        return "cellular"
    return "wifi"


def _extract_color(t: str) -> str:
    if "space gray" in t or "space grey" in t:
        return "space gray"
    if "space black" in t:
        return "space black"
    for phrase in COLOR_PHRASES:
        if phrase in t:
            if phrase in ("gray", "grey"):
                return "space gray"
            return phrase
    return ""


def _detect_family(t: str) -> Optional[str]:
    if re.search(r"\bipad\s+pro\b", t) or (
        re.search(r"\bpro\b", t) and "air" not in t and "mini" not in t and "mac" not in t
    ):
        return "pro"
    if re.search(r"\bipad\s+air\b|\bair\s*\d", t) or (
        re.search(r"\bair\b", t) and re.search(r"\bipad\b", t)
    ):
        return "air"
    if "mini" in t:
        return "mini"
    if re.search(r"\b(?:ipad\s*11|ipad\s*\(\s*a16|\ba16\b)", t):
        return "a16"
    if re.search(r"\bipad\b", t) and "air" not in t and "mini" not in t and "pro" not in t:
        if re.search(r"\b(?:11|a16)\b", t) or not re.search(r"\b(?:10|9)\b", t):
            return "a16"
    return None


def _infer_chip_year(t: str, family: str) -> tuple[str, int]:
    if family == "a16":
        return "a16", 2025
    if family == "mini":
        if re.search(r"mini\s*8\b", t) or "a20" in t:
            return "a20", 2026
        if re.search(r"mini\s*7\b", t) or "a17" in t:
            return "a17", 2024
        if "2026" in t:
            return "a20", 2026
        return "a17", 2024
    if family == "air":
        chip, year = "", 0
        m = re.search(r"air\s*([678])\b", t)
        if m:
            chip, year = AIR_GEN[int(m.group(1))]
        for c in ("m4", "m3", "m2", "m1"):
            if re.search(rf"\b{c}\b", t):
                chip = c
                year = CHIP_YEAR.get(c, year)
        if not chip:
            chip, year = "m4", 2026
        if chip and not year:
            year = CHIP_YEAR.get(chip, 0)
        return chip, year
    if family == "pro":
        for c in ("m5", "m4", "m3", "m2", "m1"):
            if re.search(rf"\b{c}\b", t):
                return c, CHIP_YEAR.get(c, 2024)
        return "m4", 2024
    return "?", 0


def _extract_size(t: str, family: str) -> int:
    if family == "a16":
        return 11
    if family == "mini":
        return 8 if re.search(r"mini\s*8\b|a20", t) else 7
    m = re.search(r"\b(13|11)\b", t)
    if m:
        return int(m.group(1))
    if "13" in t:
        return 13
    if family == "air" and "11" in t:
        return 11
    return 11


def parse_ipad_spec(raw: str) -> Optional[dict]:
    t = _prep(raw)
    if not t or "ipad" not in t and "air" not in t.split()[:3]:
        if not re.search(r"\bipad\b", t):
            return None
    family = _detect_family(t)
    if not family:
        return None
    chip, year = _infer_chip_year(t, family)
    size = _extract_size(t, family)
    storage = _extract_storage(t)
    conn = _extract_conn(t)
    color = _extract_color(t)
    section = {
        "air": "iPad Air",
        "mini": "iPad mini",
        "a16": "iPad 11",
        "pro": "iPad Pro",
    }[family]
    return {
        "family": family,
        "size": size,
        "chip": chip,
        "year": year,
        "storage": storage,
        "conn": conn,
        "color": color,
        "section": section,
    }


def ipad_canonical_key(spec: dict) -> str:
    return "|".join(
        [
            spec["family"],
            str(spec["size"]),
            spec["chip"],
            str(spec["year"]),
            str(spec["storage"]),
            spec["conn"],
            spec["color"],
        ]
    )


def key_sort_tuple(key: str) -> tuple:
    fam, size_s, chip, year_s, stor_s, conn, color = key.split("|")
    stor = int(stor_s or 0)
    year = int(year_s or 0)
    size = int(size_s or 0)
    conn_r = CONN_RANK.get(conn, 0)
    try:
        color_r = COLOR_ORDER.index(color)
    except ValueError:
        color_r = 99
    return (-year, size, stor, conn_r, color_r, chip)


def _format_storage(storage: int) -> str:
    if storage >= 1024:
        return f"{storage // 1024}TB"
    return f"{storage}GB" if storage else ""


def _title_color(color: str) -> str:
    if not color:
        return ""
    if color == "space gray":
        return "Space Gray"
    return color.title()


def format_ipad_display(spec: dict, price: int, flags: str = "") -> str:
    price_fmt = f"{price:,}".replace(",", ".")
    stor = _format_storage(spec["storage"])
    conn = "Wi-Fi" if spec["conn"] == "wifi" else "Wi-Fi + Cellular"
    color = _title_color(spec["color"])
    chip_l = CHIP_LABEL.get(spec["chip"], spec["chip"].upper())
    year = spec["year"]
    fam = spec["family"]
    size = spec["size"]

    if fam == "a16":
        base = f'iPad 11" (A16, {year})'
    elif fam == "air":
        base = f'iPad Air {size}" ({chip_l}, {year})'
    elif fam == "mini":
        base = f'iPad mini ({chip_l}, {year})'
    elif fam == "pro":
        base = f'iPad Pro {size}" ({chip_l}, {year})'
    else:
        base = f"iPad {size}\""

    parts = [base]
    if stor:
        parts.append(stor)
    parts.append(conn)
    if color:
        parts.append(color)
    tail = " ".join(parts)
    flag = f" {flags}" if flags else ""
    return f"{tail}{flag} {price_fmt} ₽"


def ipad_build_item(model: str, price: int, section: str | None = None) -> Optional[tuple]:
    spec = parse_ipad_spec(model)
    if not spec:
        return None
    if spec["storage"] < 32:
        return None
    fam = spec["family"]
    sec = {
        "air": "iPad Air",
        "mini": "iPad mini",
        "a16": "iPad 11",
        "pro": "iPad Pro",
    }.get(fam, section or spec["section"])
    spec["section"] = sec
    key = ipad_canonical_key(spec)
    flags = extract_country_flags(model)
    disp = format_ipad_display(spec, price, flags)
    return (disp, key, price, sec)


def _spec_from_key(key: str, section: str) -> dict:
    parts = key.split("|")
    return {
        "family": parts[0],
        "size": int(parts[1]),
        "chip": parts[2],
        "year": int(parts[3]),
        "storage": int(parts[4]),
        "conn": parts[5],
        "color": parts[6],
        "section": section,
    }


def merge_ipad_items(items, section_order):
    """Dedup iPad rows by canonical key, sort by year/size/storage/color."""
    seen: dict[tuple[str, str], tuple[int, str]] = {}
    for d, k, p, sec in items:
        slot = (k, sec)
        flags = extract_country_flags(d) or extract_country_flags(k)
        if slot not in seen or p < seen[slot][0]:
            seen[slot] = (p, flags)

    groups: dict[str, list[tuple[str, str, int]]] = {}
    for (k, sec), (p, flags) in seen.items():
        spec = _spec_from_key(k, sec)
        disp = format_ipad_display(spec, p, flags)
        groups.setdefault(sec, []).append((k, disp, p))

    lines = []
    for sec_name in section_order:
        if sec_name not in groups:
            continue
        rows = sorted(groups[sec_name], key=lambda x: key_sort_tuple(x[0]))
        lines.append(f"**{sec_name}**")
        lines.append("▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬")
        for _k, disp, _p in rows:
            lines.append(f"**{disp}**")
        lines.append("")
    return "\n".join(lines)