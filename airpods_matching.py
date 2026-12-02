"""Match keys for AirPods products."""
from __future__ import annotations

import re

FALLBACK_MODELS = {
    "airpods max 2": "airpods max 2024",
    "airpods max 2024": "airpods max 2",
}


def normalize_wp_airpods_name(name: str) -> str:
    return re.sub(r"\s+", " ", name.strip())


def normalize_airpods_model(text: str) -> str:
    t = normalize_wp_airpods_name(text).lower()
    if "airpods max" in t:
        if re.search(r"max\s*2|2026", t):
            return "airpods max 2"
        if "usb-c" in t or "2024" in t:
            return "airpods max 2"
        return "airpods max 2"
    if "airpods pro" in t:
        if "3" in t:
            return "airpods pro 3"
        return "airpods pro 2"
    if re.search(r"airpods\s*4", t):
        if "anc" in t or "шумоподавлен" in t:
            return "airpods 4 anc"
        return "airpods 4"
    if "airpods 3" in t:
        return "airpods 3"
    if t.strip() == "airpods pro":
        return "airpods pro 2"
    return "airpods 4"


def airpods_match_key(text: str) -> str:
    return normalize_airpods_model(text)


def model_key_from_match_key(match_key: str) -> str:
    return match_key


def fallback_model_key(model: str) -> str:
    return FALLBACK_MODELS.get(model, model)


def is_enrichable_airpods(name: str) -> bool:
    return "airpods" in name.lower()


def parse_airpods_color(name: str) -> str:
    for pattern, label in (
        (r"\bMidnight\b", "Midnight"),
        (r"\bStarlight\b", "Starlight"),
        (r"\bOrange\b", "Orange"),
        (r"\bPurple\b", "Purple"),
        (r"\bBlue\b", "Blue"),
        (r"\bBlack\b", "Black"),
        (r"\bWhite\b", "White"),
    ):
        if re.search(pattern, name, re.I):
            return label
    return ""
