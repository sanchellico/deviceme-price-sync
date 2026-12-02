"""Match keys for Apple Watch products."""
from __future__ import annotations

import re

FALLBACK_MODELS = {
    "apple watch series 11": "apple watch series 10",
    "apple watch ultra 3": "apple watch ultra 2",
    "apple watch se 2024": "apple watch se 3",
    "apple watch se 2": "apple watch se 3",
}


def normalize_wp_watch_name(name: str) -> str:
    return re.sub(r"\s+", " ", name.strip())


def normalize_watch_model(text: str) -> str:
    t = normalize_wp_watch_name(text).lower()
    if "ultra" in t:
        m = re.search(r"ultra\s*(\d+)", t)
        return f"apple watch ultra {m.group(1) if m else '3'}"
    if re.search(r"\bse\b", t):
        if re.search(r"\b2024\b", t) and not re.search(r"se\s*[23]\b", t):
            return "apple watch se 2"
        m = re.search(r"se\s*(\d+)", t)
        gen = m.group(1) if m else "3"
        if gen in ("40", "44"):
            return "apple watch se 2"
        return f"apple watch se {gen}"
    m = re.search(r"series\s*(\d+)", t)
    if m:
        return f"apple watch series {m.group(1)}"
    return t.strip()


def extract_watch_size(text: str) -> str:
    m = re.search(r"(\d{2})mm", text.lower())
    return f"{m.group(1)}mm" if m else ""


def watch_match_key(text: str) -> str:
    model = normalize_watch_model(text)
    size = extract_watch_size(text)
    return f"{model}|{size}" if size else model


def model_key_from_match_key(match_key: str) -> str:
    return match_key.split("|", 1)[0]


def fallback_model_key(model: str) -> str:
    return FALLBACK_MODELS.get(model, model)


def is_enrichable_watch(name: str) -> bool:
    return "apple watch" in name.lower() or name.lower().startswith("watch")


def parse_watch_color(name: str) -> str:
    for pattern, label in (
        (r"\bNatural Titanium\b", "Natural Titanium"),
        (r"\bNatural\b", "Natural"),
        (r"\bJet Black\b", "Jet Black"),
        (r"\bSpace Gray\b", "Space Gray"),
        (r"\bRose Gold\b", "Rose Gold"),
        (r"\bSilver\b", "Silver"),
        (r"\bMidnight\b", "Midnight"),
        (r"\bStarlight\b", "Starlight"),
        (r"\bBlack\b", "Black"),
        (r"\bPurple\b", "Purple"),
    ):
        if re.search(pattern, name, re.I):
            return label
    return ""
