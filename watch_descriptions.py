"""Build WooCommerce descriptions for Apple Watch products."""
from __future__ import annotations

import re

from watch_matching import (
    extract_watch_size,
    fallback_model_key,
    model_key_from_match_key,
    normalize_watch_model,
    normalize_wp_watch_name,
    parse_watch_color,
    watch_match_key,
)

DESCRIPTION_KEYS = (
    "Тип",
    "Размер корпуса",
    "Материал корпуса",
    "Диагональ дисплея",
    "Процессор",
    "Встроенная память",
    "Цвет",
    "Версия OS",
    "Защита от брызг, воды и пыли",
    "Вес",
    "Размеры",
    "Беспроводные интерфейсы",
)


def normalize_watch_specs(raw: dict[str, str]) -> dict[str, str]:
    specs = dict(raw)
    mapping = {
        "Диагональ экрана, дюйм": "Диагональ дисплея",
        "ОС телефоны": "Версия OS",
        "Габариты  (ШxВxГ), мм": "Размеры",
        "Габариты (ШxВxГ), мм": "Размеры",
    }
    merged: dict[str, str] = {}
    for key, value in specs.items():
        clean = mapping.get(key, key)
        merged[clean] = value.strip()
    return merged


def format_watch_line_model(model_key: str) -> str:
  """Display label for pa_model from normalize_watch_model() key."""
  parts = model_key.split()
  out: list[str] = []
  for part in parts:
    if part == "se":
      out.append("SE")
    elif part.isdigit():
      out.append(part)
    else:
      out.append(part.capitalize())
  return " ".join(out)


def extract_watch_model_name(wp_name: str) -> str:
    return format_watch_line_model(normalize_watch_model(wp_name))


def merge_variant_into_specs(wp_name: str, specs: dict[str, str]) -> dict[str, str]:
    merged = normalize_watch_specs(specs)
    size = extract_watch_size(wp_name)
    color = parse_watch_color(wp_name)
    if size:
        merged["Размер корпуса"] = size
    if color:
        merged["Цвет"] = color
    if "aluminium" in wp_name.lower() or "aluminum" in wp_name.lower():
        merged.setdefault("Материал корпуса", "Алюминий")
    if "titanium" in wp_name.lower():
        merged.setdefault("Материал корпуса", "Титан")
    merged.setdefault("Тип", "Смарт-часы")
    return merged


def build_attributes(wp_name: str, specs: dict) -> dict[str, str]:
    attrs: dict[str, str] = {}
    model = extract_watch_model_name(wp_name)
    if model:
        attrs["model"] = model
    size = extract_watch_size(wp_name)
    if size:
        attrs["size"] = size
    color = parse_watch_color(wp_name) or specs.get("Цвет", "")
    if color:
        attrs["color"] = color
    return attrs


def build_short_description(wp_name: str, specs: dict) -> str:
    model = extract_watch_model_name(wp_name)
    size = extract_watch_size(wp_name) or specs.get("Размер корпуса", "")
    color = parse_watch_color(wp_name) or specs.get("Цвет", "")
    parts = [p for p in [model, size, color] if p]
    headline = ", ".join(parts) if parts else wp_name
    highlights = []
    if specs.get("Процессор"):
        highlights.append(specs["Процессор"])
    if specs.get("Диагональ дисплея"):
        highlights.append(f'дисплей {specs["Диагональ дисплея"]}')
    tail = "Оригинал Apple, гарантия, доставка по РФ."
    if highlights:
        return f"{headline}. {', '.join(highlights).capitalize()}. {tail}"
    return f"{headline}. {tail}"


def build_description_html(wp_name: str, specs: dict) -> str:
    model = extract_watch_model_name(wp_name)
    intro = model
    if specs.get("Процессор"):
        intro += f" — {specs['Процессор']}"

    lines = [f"<p><strong>{intro}</strong></p>", '<div class="dm-specs">', "<ul>"]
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
    key = watch_match_key(wp_name)
    if key in specs_index:
        return specs_index[key]
    model = model_key_from_match_key(key)
    size = extract_watch_size(wp_name)
    candidates = [v for k, v in specs_index.items() if model_key_from_match_key(k) == model]
    if size:
        sized = [v for k, v in specs_index.items() if k.startswith(f"{model}|{size}")]
        if sized:
            candidates = sized
    if candidates:
        return candidates[0]
    fallback = fallback_model_key(model)
    candidates = [v for k, v in specs_index.items() if model_key_from_match_key(k) == fallback]
    if size:
        sized = [v for k, v in specs_index.items() if k.startswith(f"{fallback}|{size}")]
        if sized:
            return sized[0]
    return candidates[0] if candidates else None
