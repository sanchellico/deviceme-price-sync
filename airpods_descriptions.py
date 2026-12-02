"""Build WooCommerce descriptions for AirPods products."""
from __future__ import annotations

from airpods_matching import (
    airpods_match_key,
    fallback_model_key,
    model_key_from_match_key,
    normalize_airpods_model,
    normalize_wp_airpods_name,
    parse_airpods_color,
)

DESCRIPTION_KEYS = (
    "Тип",
    "Версия",
    "Цвет",
    "Активное шумоподавление",
    "Время работы",
    "Беспроводные интерфейсы",
    "Разъёмы",
    "Вес",
)


def normalize_airpods_specs(raw: dict[str, str]) -> dict[str, str]:
    specs = dict(raw)
    mapping = {
        "Bluetooth": "Беспроводные интерфейсы",
        "Версия Bluetooth": "Беспроводные интерфейсы",
        "Стандарт Wi-Fi": "Беспроводные интерфейсы",
    }
    merged: dict[str, str] = {}
    for key, value in specs.items():
        clean = mapping.get(key, key)
        if clean in merged and clean == "Беспроводные интерфейсы":
            merged[clean] = f"{merged[clean]}, {value.strip()}"
        else:
            merged[clean] = value.strip()
    return merged


def extract_airpods_model_name(wp_name: str) -> str:
    name = normalize_wp_airpods_name(wp_name)
    for color in ("Midnight", "Starlight", "Orange", "Purple", "Blue", "Black", "White"):
        name = name.replace(color, "").strip()
    name = name.replace("(2024)", "").replace("(2026)", "").replace("(USB-C)", "").strip()
    return " ".join(name.split())


def merge_variant_into_specs(wp_name: str, specs: dict[str, str]) -> dict[str, str]:
    merged = normalize_airpods_specs(specs)
    color = parse_airpods_color(wp_name)
    if color:
        merged["Цвет"] = color
    merged.setdefault("Тип", "Наушники")
    merged.setdefault("Версия", extract_airpods_model_name(wp_name))
    if "anc" in normalize_airpods_model(wp_name) or "шумоподавлен" in wp_name.lower():
        merged.setdefault("Активное шумоподавление", "Да")
    return merged


def build_attributes(wp_name: str, specs: dict) -> dict[str, str]:
    attrs: dict[str, str] = {}
    model = extract_airpods_model_name(wp_name)
    if model:
        display = model
        if display.lower().startswith("airpods"):
            display = "AirPods" + display[7:]
        attrs["model"] = display.strip()
    color = parse_airpods_color(wp_name) or specs.get("Цвет", "")
    if color:
        attrs["color"] = color
    return attrs


def build_short_description(wp_name: str, specs: dict) -> str:
    model = extract_airpods_model_name(wp_name)
    color = parse_airpods_color(wp_name) or specs.get("Цвет", "")
    headline = ", ".join([p for p in [model, color] if p]) or wp_name
    highlights = []
    if specs.get("Активное шумоподавление"):
        highlights.append("активное шумоподавление")
    if specs.get("Беспроводные интерфейсы"):
        highlights.append(specs["Беспроводные интерфейсы"])
    tail = "Оригинал Apple, гарантия, доставка по РФ."
    if highlights:
        return f"{headline}. {', '.join(highlights).capitalize()}. {tail}"
    return f"{headline}. {tail}"


def build_description_html(wp_name: str, specs: dict) -> str:
    model = extract_airpods_model_name(wp_name)
    lines = [f"<p><strong>{model}</strong></p>", '<div class="dm-specs">', "<ul>"]
    for key in DESCRIPTION_KEYS:
        if key not in specs or not specs[key].strip():
            continue
        lines.append(f"<li><strong>{key}:</strong> {specs[key].strip()}</li>")
    for key, val in specs.items():
        if key in DESCRIPTION_KEYS:
            continue
        val = str(val).strip()
        if val and len(val) <= 400:
            lines.append(f"<li><strong>{key}:</strong> {val}</li>")
    lines.extend(
        [
            "</ul>",
            "</div>",
            "<p>Оригинальная техника Apple. Официальная гарантия. Доставка по всей России.</p>",
            '<p>Заказ в Telegram: <a href="https://t.me/deviceme_ru">@deviceme_ru</a></p>',
        ]
    )
    return "\n".join(lines)


def pick_specs_for_wp(wp_name: str, specs_index: dict[str, dict]) -> dict | None:
    key = airpods_match_key(wp_name)
    if key in specs_index:
        return specs_index[key]
    fb = fallback_model_key(key)
    if fb in specs_index:
        return specs_index[fb]
    candidates = list(specs_index.values())
    return candidates[0] if candidates else None
