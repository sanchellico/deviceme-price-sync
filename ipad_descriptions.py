"""Build WooCommerce descriptions and attributes for iPad products."""
from __future__ import annotations

import re

from ipad_matching import infer_ipad_connectivity, normalize_wp_ipad_name

DESCRIPTION_KEYS = (
    "Тип",
    "Модуль связи",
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
    "Оперативная память",
)


def normalize_storage(value: str) -> str:
    v = value.strip()
    v = re.sub(r"(\d+)\s*Gb\b", r"\1GB", v, flags=re.I)
    v = re.sub(r"(\d+)\s*Tb\b", r"\1TB", v, flags=re.I)
    return v


def connectivity_label(conn: str) -> str:
    return "LTE" if conn == "lte" else "Wi-Fi"


def extract_ipad_model_name(wp_name: str) -> str:
    name = normalize_wp_ipad_name(wp_name)
    name = re.sub(r"\s+\d+\s*(?:GB|TB)\b", "", name, flags=re.I).strip()
    name = re.sub(r"\b(?:Wi-Fi|LTE|Cellular)\b", "", name, flags=re.I).strip()
    name = re.sub(
        r"\s+(Space Black|Space Gray|Space Grey|Silver|Starlight|Purple|Blue|Pink|Yellow|Black|Gray|Grey)\b.*$",
        "",
        name,
        flags=re.I,
    )
    return re.sub(r"\s+", " ", name).strip()


def parse_ipad_variant_fields(wp_name: str) -> dict[str, str]:
    storage = ""
    match = re.search(r"(\d+)\s*(GB|TB|tb)\b", wp_name, re.I)
    if match:
        storage = normalize_storage(match.group(1) + match.group(2))
    else:
        bare = re.search(
            r"\b(64|128|256|512|1024|1)\s*(?:GB|TB)?\s+(?=Space|Silver|Starlight|Purple|Blue|Pink|Yellow|Black|Gray|Grey)\b",
            wp_name,
            re.I,
        )
        if bare:
            val = bare.group(1)
            if val in ("1", "1024"):
                storage = "1TB"
            else:
                storage = f"{val}GB"
        else:
            wifi_cap = re.search(
                r"\b(64|128|256|512|1024)\s+(?=Wi-Fi|LTE|Cellular)\b",
                wp_name,
                re.I,
            )
            if wifi_cap:
                storage = f"{wifi_cap.group(1)}GB"

    color = ""
    for pattern in (
        r"\b(Space Black|Space Gray|Space Grey|Silver|Starlight|Purple|Blue|Pink|Yellow|Black|Gray|Grey)\b",
    ):
        found = re.search(pattern, wp_name, re.I)
        if found:
            token = found.group(1)
            if token.lower() in ("space gray", "space grey"):
                color = "Space Gray"
            elif token.lower() == "space black":
                color = "Space Black"
            else:
                color = token.title()
            break

    conn = connectivity_label(infer_ipad_connectivity(wp_name))
    return {"storage": storage, "color": color, "connectivity": conn}


def merge_variant_into_specs(wp_name: str, specs: dict[str, str]) -> dict[str, str]:
    merged = dict(specs)
    variant = parse_ipad_variant_fields(wp_name)

    if variant["storage"]:
        merged["Встроенная память"] = variant["storage"]
    if variant["color"]:
        merged["Цвет"] = variant["color"]
    if variant["connectivity"]:
        merged["Модуль связи"] = variant["connectivity"]

    if merged.get("ОС телефоны"):
        merged.setdefault("Версия OS", merged.pop("ОС телефоны"))
    if merged.get("Диагональ экрана, дюйм") and "Диагональ дисплея" not in merged:
        val = merged.pop("Диагональ экрана, дюйм")
        merged["Диагональ дисплея"] = f'{val}"' if val and not str(val).endswith('"') else val
    if merged.get("Технология экрана"):
        merged.setdefault("Тип экрана", merged.get("Технология экрана"))
    if merged.get("Габариты (ШxВxГ), мм"):
        merged.setdefault("Размеры", merged.get("Габариты (ШxВxГ), мм"))
    if merged.get("Габариты  (ШxВxГ), мм"):
        merged.setdefault("Размеры", merged.get("Габариты  (ШxВxГ), мм"))

    merged.setdefault("Тип", "Планшет")
    return merged


def build_attributes(wp_name: str, specs: dict) -> dict[str, str]:
    attrs: dict[str, str] = {}
    model = extract_ipad_model_name(wp_name)
    if model:
        attrs["model"] = model

    variant = parse_ipad_variant_fields(wp_name)
    if variant["storage"]:
        attrs["storage"] = variant["storage"]
    elif specs.get("Встроенная память"):
        attrs["storage"] = normalize_storage(specs["Встроенная память"])

    if variant["color"]:
        attrs["color"] = variant["color"]
    elif specs.get("Цвет"):
        attrs["color"] = specs["Цвет"].strip()

    conn = variant["connectivity"] or specs.get("Модуль связи")
    if conn:
        attrs["sim"] = conn

    return attrs


def build_short_description(wp_name: str, specs: dict) -> str:
    variant = parse_ipad_variant_fields(wp_name)
    parts: list[str] = []
    model = extract_ipad_model_name(wp_name)
    if model:
        parts.append(model)
    storage = variant["storage"] or specs.get("Встроенная память")
    color = variant["color"] or specs.get("Цвет")
    sim = variant["connectivity"] or specs.get("Модуль связи")
    if storage:
        parts.append(normalize_storage(storage))
    if color:
        parts.append(color)
    if sim:
        parts.append(sim)

    headline = ", ".join(parts) if parts else wp_name
    highlights: list[str] = []
    if specs.get("Диагональ дисплея"):
        highlights.append(f'дисплей {specs["Диагональ дисплея"]}')
    proc = specs.get("Процессор", "")
    if proc:
        chip = re.sub(r"^Apple\s+", "", proc, flags=re.I)
        highlights.append(chip)
    if specs.get("Тип экрана"):
        highlights.append(specs["Тип экрана"])

    tail = "Оригинал Apple, гарантия, доставка по РФ."
    if highlights:
        return f"{headline}. {', '.join(highlights).capitalize()}. {tail}"
    return f"{headline}. {tail}"


def build_description_html(wp_name: str, specs: dict) -> str:
    model = extract_ipad_model_name(wp_name)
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
    from ipad_matching import (
        connectivity_from_match_key,
        connectivity_priority,
        ipad_match_key,
        model_key_from_match_key,
    )

    exact = specs_index.get(ipad_match_key(wp_name))
    if exact:
        return exact

    model = model_key_from_match_key(ipad_match_key(wp_name))
    wp_conn = infer_ipad_connectivity(wp_name)
    candidates = [v for k, v in specs_index.items() if model_key_from_match_key(k) == model]
    if not candidates:
        return None

    same_conn = [c for c in candidates if connectivity_from_match_key(c.get("match_key", "")) == wp_conn]
    pool = same_conn or candidates
    return min(
        pool,
        key=lambda c: (
            connectivity_priority(connectivity_from_match_key(c.get("match_key", ""))),
            c.get("wp_name", ""),
        ),
    )
