"""Build WooCommerce descriptions and attributes from parsed specs."""
from __future__ import annotations

import re

from iphone_matching import infer_wp_sim, iphone_match_key, model_key_from_match_key

HIGHLIGHT_KEYS = (
    "Диагональ дисплея",
    "Процессор",
    "Встроенная память",
    "Цвет",
    "Тип SIM-карт",
    "Тыловая фотокамера",
    "Версия OS",
    "Тип экрана",
)

DESCRIPTION_KEYS = (
    "Тип",
    "Тип SIM-карт",
    "Диагональ дисплея",
    "Разрешение экрана",
    "Тип экрана",
    "Процессор",
    "Встроенная память",
    "Цвет",
    "Тыловая фотокамера",
    "Фронтальная камера",
    "Версия OS",
    "Защита от брызг, воды и пыли",
    "Вес",
    "Размеры",
    "Ёмкость аккумулятора",
    "Беспроводные интерфейсы",
    "Разъёмы",
)


def normalize_storage(value: str) -> str:
    v = value.strip()
    v = re.sub(r"(\d+)\s*Gb\b", r"\1GB", v, flags=re.I)
    v = re.sub(r"(\d+)\s*Tb\b", r"\1TB", v, flags=re.I)
    return v


def normalize_sim(value: str) -> str:
    low = value.lower()
    if "esim" in low and "sim" in low.replace("esim", ""):
        return "Nano-SIM + eSIM"
    if re.search(r"\besim\b", low):
        return "eSIM"
    if "dual" in low or "2 sim" in low:
        return "Dual SIM"
    return value.strip()


def extract_model_name(wp_name: str) -> str:
    name = re.sub(r"\s+eSim\b", "", wp_name, flags=re.I).strip()
    name = re.sub(r"\s+\d+\s*(?:GB|TB)\b", "", name, flags=re.I).strip()
    name = re.sub(
        r"\s+(Desert Titanium|Black Titanium|Natural Titanium|White Titanium|"
        r"Cosmic Orange|Deep Blue|Sky Mist Blue|Mist Blue|Space Black|"
        r"Midnight|Starlight|Burgundy|"
        r"Black|White|Blue|Green|Pink|Yellow|Purple|Orange|Silver|Gold|Gray|Grey|"
        r"Natural|Desert|Ultramarine|Teal|Lavender|Red)\b.*$",
        "",
        name,
        flags=re.I,
    )
    return name.strip()


def parse_variant_fields(wp_name: str) -> dict[str, str]:
    storage = ""
    match = re.search(r"(\d+)\s*(GB|TB|tb)\b", wp_name, re.I)
    if match:
        storage = normalize_storage(match.group(1) + match.group(2))

    color = ""
    for pattern in (
        r"\b(Desert Titanium|Black Titanium|Natural Titanium|White Titanium)\b",
        r"\b(Sky Mist Blue|Cosmic Orange|Deep Blue|Mist Blue|Space Black)\b",
        r"\b(Midnight|Starlight|Burgundy)\b",
        r"\b(Black|White|Blue|Green|Pink|Yellow|Purple|Orange|Silver|Gold|Gray|Ultramarine|Teal|Lavender|Red)\b",
    ):
        found = re.search(pattern, wp_name, re.I)
        if found:
            color = found.group(1)
            if color.lower() == "desert":
                color = "Desert Titanium"
            elif color.lower() == "natural":
                color = "Natural Titanium"
            elif color.lower() == "black" and "titanium" in wp_name.lower():
                color = "Black Titanium"
            elif color.lower() == "white" and "titanium" in wp_name.lower():
                color = "White Titanium"
            break

    sim = normalize_sim(
        "eSIM"
        if infer_wp_sim(wp_name) == "esim"
        else "Dual SIM"
        if infer_wp_sim(wp_name) == "dualsim"
        else "Nano-SIM + eSIM"
    )
    return {"storage": storage, "color": color, "sim": sim}


def merge_variant_into_specs(wp_name: str, specs: dict[str, str]) -> dict[str, str]:
    merged = dict(specs)
    variant = parse_variant_fields(wp_name)
    if variant["storage"]:
        merged.setdefault("Встроенная память", variant["storage"])
    if variant["color"]:
        merged.setdefault("Цвет", variant["color"])
    if variant["sim"]:
        merged.setdefault("Тип SIM-карт", variant["sim"])
    merged.setdefault("Тип", "Смартфон")
    return merged


def build_attributes(wp_name: str, specs: dict) -> dict[str, str]:
    attrs: dict[str, str] = {}
    model = extract_model_name(wp_name)
    if model:
        attrs["model"] = model
    variant = parse_variant_fields(wp_name)
    if specs.get("Встроенная память"):
        attrs["storage"] = normalize_storage(specs["Встроенная память"])
    elif variant["storage"]:
        attrs["storage"] = variant["storage"]
    if specs.get("Цвет"):
        attrs["color"] = specs["Цвет"].strip()
    elif variant["color"]:
        attrs["color"] = variant["color"]
    sim_val = specs.get("Тип SIM-карт", "")
    if sim_val:
        attrs["sim"] = normalize_sim(sim_val)
    elif infer_wp_sim(wp_name) == "esim":
        attrs["sim"] = "eSIM"
    elif infer_wp_sim(wp_name) in ("sim+esim", ""):
        attrs["sim"] = "Nano-SIM + eSIM"
    return attrs


def build_short_description(wp_name: str, specs: dict) -> str:
    parts: list[str] = []
    model = extract_model_name(wp_name)
    if model:
        parts.append(model)
    storage = specs.get("Встроенная память")
    color = specs.get("Цвет")
    sim = specs.get("Тип SIM-карт")
    if storage:
        parts.append(normalize_storage(storage))
    if color:
        parts.append(color)
    if sim:
        parts.append(normalize_sim(sim))

    headline = ", ".join(parts) if parts else wp_name
    highlights: list[str] = []
    if specs.get("Диагональ дисплея"):
        highlights.append(f'дисплей {specs["Диагональ дисплея"]}')
    proc = specs.get("Процессор", "")
    if proc:
        chip = re.sub(r"^Apple\s+", "", proc, flags=re.I)
        highlights.append(chip)
    cam = specs.get("Тыловая фотокамера", "")
    if cam:
        m = re.search(r"(\d+)", cam)
        if m:
            highlights.append(f"камера {m.group(1)} Мп")

    tail = "Оригинал Apple, гарантия, доставка по РФ."
    if highlights:
        return f"{headline}. {', '.join(highlights).capitalize()}. {tail}"
    return f"{headline}. {tail}"


def build_description_html(wp_name: str, specs: dict) -> str:
    model = extract_model_name(wp_name)
    intro_bits: list[str] = []
    if specs.get("Процессор"):
        intro_bits.append(specs["Процессор"])
    if specs.get("Диагональ дисплея"):
        intro_bits.append(f'дисплей {specs["Диагональ дисплея"]}')
    if specs.get("Тип экрана"):
        intro_bits.append(specs["Тип экрана"])

    intro = model
    if intro_bits:
        intro += " — " + ", ".join(intro_bits)

    lines = [f"<p><strong>{intro}</strong></p>", '<div class="dm-specs">', "<ul>"]
    used = set()
    for key in DESCRIPTION_KEYS:
        if key not in specs or key in used:
            continue
        val = specs[key].strip()
        if not val:
            continue
        used.add(key)
        lines.append(f"<li><strong>{key}:</strong> {val}</li>")

    for key, val in specs.items():
        if key in used or key in HIGHLIGHT_KEYS:
            continue
        val = val.strip()
        if not val or len(val) > 400:
            continue
        lines.append(f"<li><strong>{key}:</strong> {val}</li>")

    lines.extend(
        [
            "</ul>",
            "</div>",
            "<p>Оригинальная техника Apple. Официальная гарантия. Доставка по всей России.</p>",
            "<p>Заказ в Telegram: <a href=\"https://t.me/deviceme_ru\">@deviceme_ru</a></p>",
        ]
    )
    return "\n".join(lines)


def pick_specs_for_wp(wp_name: str, specs_index: dict[str, dict]) -> dict | None:
    exact = specs_index.get(iphone_match_key(wp_name))
    if exact:
        return exact

    model = model_key_from_match_key(iphone_match_key(wp_name))
    wp_sim = infer_wp_sim(wp_name)
    candidates = [v for k, v in specs_index.items() if model_key_from_match_key(k) == model]
    if not candidates:
        return None

    if wp_sim == "esim":
        esim = [c for c in candidates if infer_wp_sim(c.get("wp_name", "")) == "esim"]
        if esim:
            return esim[0]
    else:
        physical = [c for c in candidates if infer_wp_sim(c.get("wp_name", "")) != "esim"]
        if physical:
            return physical[0]
    return candidates[0]
