"""Build WooCommerce descriptions for Mac products."""
from __future__ import annotations

import re

from mac_matching import (
    extract_chip,
    mac_match_key,
    model_key_from_match_key,
    normalize_mac_model,
    normalize_wp_mac_name,
    parse_mac_color,
    parse_mac_config,
)

DESCRIPTION_KEYS = (
    "Тип",
    "Диагональ дисплея",
    "Разрешение экрана",
    "Процессор",
    "Оперативная память",
    "Накопитель",
    "Цвет",
    "Операционная система",
    "Вес",
    "Размеры",
    "Беспроводные интерфейсы",
    "Разъёмы",
    "Видеокарта",
)


def normalize_mac_specs(raw: dict[str, str]) -> dict[str, str]:
    specs = dict(raw)
    mapping = {
        "Размер оперативной памяти": "Оперативная память",
        "Линейка процессора": "Процессор",
        "Модель процессора": "Процессор",
        "ОС ПК": "Операционная система",
        "Диагональ экрана, дюйм": "Диагональ дисплея",
        "Габариты  (ШxВxГ), мм": "Размеры",
        "Габариты (ШxВxГ), мм": "Размеры",
        "Объем накопителя": "Накопитель",
        "Объём накопителя": "Накопитель",
        "Тип накопителя": "Накопитель",
    }
    merged: dict[str, str] = {}
    for key, value in specs.items():
        clean = mapping.get(key, key)
        val = value.strip()
        if clean == "Диагональ дисплея" and val and not val.endswith('"'):
            val = f'{val}"'
        if clean == "Процессор" and merged.get("Процессор"):
            if "Apple" in val and val.lower() != merged["Процессор"].lower():
                merged["Процессор"] = val
            continue
        if clean == "Накопитель" and merged.get("Накопитель"):
            merged["Накопитель"] = f"{merged['Накопитель']}, {val}"
            continue
        merged[clean] = val
    if merged.get("Процессор") and not merged["Процессор"].lower().startswith("apple"):
        merged["Процессор"] = f"Apple {merged['Процессор']}"
    return merged


def extract_mac_model_name(wp_name: str) -> str:
    name = normalize_wp_mac_name(wp_name)
    name = re.sub(r"\s+\d+\s*/\s*\d+.*$", "", name).strip()
    name = re.sub(r"\s+\d+\s*GB\b.*$", "", name, flags=re.I).strip()
    for color in (
        "Space Black",
        "Space Gray",
        "Silver",
        "Starlight",
        "Midnight",
        "Sky Blue",
        "Indigo",
        "Citrus",
        "Blush",
        "Black",
        "Gray",
    ):
        name = re.sub(rf"\s+{color}\b.*$", "", name, flags=re.I).strip()
    return name


def merge_variant_into_specs(wp_name: str, specs: dict[str, str]) -> dict[str, str]:
    merged = normalize_mac_specs(specs)
    ram, storage = parse_mac_config(wp_name)
    color = parse_mac_color(wp_name)
    if ram:
        merged["Оперативная память"] = ram
    if storage:
        merged["Накопитель"] = storage
    if color:
        merged["Цвет"] = color
    chip = extract_chip(wp_name)
    if chip and chip.startswith("m"):
        merged["Процессор"] = f"Apple {chip.upper().replace('m', 'M')}"
    merged.setdefault("Тип", "Ноутбук" if "mini" not in wp_name.lower() else "Настольный ПК")
    return merged


def build_attributes(wp_name: str, specs: dict) -> dict[str, str]:
    attrs: dict[str, str] = {}
    model = extract_mac_model_name(wp_name)
    if model:
        attrs["model"] = model
    ram, storage = parse_mac_config(wp_name)
    if ram:
        attrs["size"] = ram
    elif specs.get("Оперативная память"):
        attrs["size"] = specs["Оперативная память"]
    if storage:
        attrs["storage"] = storage
    elif specs.get("Накопитель"):
        attrs["storage"] = specs["Накопитель"].split(",")[0].strip()
    color = parse_mac_color(wp_name) or specs.get("Цвет", "")
    if color:
        attrs["color"] = color
    return attrs


def build_short_description(wp_name: str, specs: dict) -> str:
    model = extract_mac_model_name(wp_name)
    ram, storage = parse_mac_config(wp_name)
    color = parse_mac_color(wp_name) or specs.get("Цвет", "")
    parts = [p for p in [model, ram, storage, color] if p]
    headline = ", ".join(parts) if parts else wp_name
    highlights = []
    if specs.get("Диагональ дисплея"):
        highlights.append(f'дисплей {specs["Диагональ дисплея"]}')
    if specs.get("Процессор"):
        highlights.append(specs["Процессор"])
    tail = "Оригинал Apple, гарантия, доставка по РФ."
    if highlights:
        return f"{headline}. {', '.join(highlights).capitalize()}. {tail}"
    return f"{headline}. {tail}"


def build_description_html(wp_name: str, specs: dict) -> str:
    model = extract_mac_model_name(wp_name)
    intro_bits = []
    if specs.get("Процессор"):
        intro_bits.append(specs["Процессор"])
    if specs.get("Диагональ дисплея"):
        intro_bits.append(f'дисплей {specs["Диагональ дисплея"]}')
    intro = model + (" — " + ", ".join(intro_bits) if intro_bits else "")

    lines = [f"<p><strong>{intro}</strong></p>", '<div class="dm-specs">', "<ul>"]
    used = set()
    for key in DESCRIPTION_KEYS:
        if key not in specs:
            continue
        val = specs[key].strip()
        if not val:
            continue
        used.add(key)
        lines.append(f"<li><strong>{key}:</strong> {val}</li>")
    for key, val in specs.items():
        if key in used:
            continue
        val = str(val).strip()
        if not val or len(val) > 400:
            continue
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
    exact = specs_index.get(mac_match_key(wp_name))
    if exact:
        return exact
    model = normalize_mac_model(wp_name)
    chip = extract_chip(wp_name)
    candidates = [v for k, v in specs_index.items() if model_key_from_match_key(k) == model]
    if not candidates:
        # fallback: same line/size without chip
        m = re.search(r"macbook\s+(pro|air)\s+(\d+)", model)
        if m:
            prefix = f"macbook {m.group(1)} {m.group(2)}"
            candidates = [v for k, v in specs_index.items() if k.startswith(prefix)]
    if not candidates:
        return None
    if chip:
        chip_pool = [c for c in candidates if chip in c.get("match_key", "")]
        if chip_pool:
            candidates = chip_pool
    return candidates[0]
