#!/usr/bin/env python3
"""Sync showcase lines from price channel into АйДаСервис post 5 (edit in-place)."""
from __future__ import annotations

import asyncio
import json
import random
import re
import subprocess
import sys

sys.path.insert(0, "/root/price_bot")

from telethon import TelegramClient
from tg_client import make_client
from channel_posts import (
    DEST_ID,
    MSG_AIRPODS,
    MSG_IPHONE_17,
    MSG_IPHONE_18,
    MSG_UCENKA,
    MSG_WATCH_MAIN,
    MSG_WATCH_ULTRA,
    PARTS_CHANNEL_ID,
    PARTS_MSG_IPHONE_STOCK,
    TECHNICA_APPLE_CHANNEL,
)
from merge_iphone import normalize_model

API_ID = 30002618
API_HASH = "c51c73ce98cfa1355b19ef9c0eb6bac0"
SESSION = "/root/price_bot/price_updater_session"

IPHONE18_HEADERS = (
    "**iPhone Duo**",
    "**iPhone DUO**",
    "**iPhone 18 Pro**",
    "**iPhone 18 Pro Max**",
)

IPHONE17_HEADERS = (
    "**iPhone 17e**",
    "**iPhone 17**",
    "**iPhone 17 Air**",
    "**iPhone 17 Pro**",
    "**iPhone 17 Pro Max**",
)

STOCK_SHOWCASE_COUNT = 5
STOCK_BEST_PRICE_MARKUP = 3000

_NON_APPLE_AUDIO_RE = re.compile(
    r"\b("
    r"oneplus|marshall|sony|harman|jbl|garmin|beats|"
    r"buds\s*(?:core|3|4|pro|fe)?|samsung|sm-r\d|"
    r"портативн|акустик|headphone|xm\d"
    r")\b",
    re.I,
)

STOCK_HEADER = "iPhone в наличии:"
BOXLESS_HEADER = "Без комплектации и коробки, только само устройство:"
BOXLESS_END = "\n\n🎧 AirPods"
AIRPODS_IWATCH_HEADER = "🎧 AirPods, ⌚️ iWatch:"
AIRPODS_IWATCH_END = "\n\nНаушник"

AIRPODS_SECTION = "**AirPods**"
AIRPODS_MAX_SECTION = "**AirPods Max**"

USED_START = "Б/у в оригинале, только устройство, гарантия 90 дней:"
USED_IPHONE_END = "\n\n• Case AirPods"
# «~~» в Telegram = зачёркивание; визуально те же тильды — fullwidth U+FF5E
USED_SECTION_SEP = "～～"
USED_BLOCK_LEAD = "\n~~~\n~\n"
AVITO_USED_SHOWCASE_SCRIPT = "/app/avito_used_showcase.py"
AVITO_USED_HEAD_COUNT = 5
TECHNICA_USED_COUNT = 7
USED_IPHONE_17_PRO_MIN = 1

_TECHNICA_IPHONE_RE = re.compile(r"(iPhone\s+[^,\n]+)", re.IGNORECASE)
_TECHNICA_PRICE_RE = re.compile(r"([\d][\d\s.]*)\s*руб\.?", re.IGNORECASE)

_STORAGE_RE = re.compile(r"(\d+\s*(?:gb|tb))\b", re.IGNORECASE)


def _append_dual_after_storage(name: str) -> str:
    m = _STORAGE_RE.search(name)
    if not m:
        return f"{name} DUAL"
    pos = m.end()
    return f"{name[:pos]} DUAL{name[pos:]}"


_PRICE_DOT_TAIL = re.compile(
    r"(\d{1,3}(?:\.\d{3})+|\d{4,6})\s*(?:₽|р)?\s*$",
    re.IGNORECASE,
)
_FLAG_RE = re.compile(r"[\U0001F1E0-\U0001F1FF]{2}")
_SHOWCASE_DECOR_RE = re.compile(r"^[`\*\s🔘•⚫️]+")
_ASIS_PLUS_RE = re.compile(r"asis\s*\+", re.IGNORECASE)
_IPHONE_17_PRO_RE = re.compile(r"\b17\s+pro\b", re.IGNORECASE)
_PRICE_SPACE_TAIL = re.compile(
    r"(?:([\U0001F1E0-\U0001F1FF]{2})\s+)?"
    r"(\d{1,3}(?:\s\d{3})+|\d{4,6})\s*(?:₽|р)?\s*$",
    re.IGNORECASE,
)

PRICE_ADJUSTMENT = 900  # subtract in «Без комплектации» block only


def _parse_price_int(price_str: str) -> int:
    return int(price_str.replace(".", "").replace(" ", ""))


def _format_price_dots(value: int) -> str:
    return f"{value:,}".replace(",", ".")


def _adjust_price(price_str: str) -> str:
    return _format_price_dots(max(0, _parse_price_int(price_str) - PRICE_ADJUSTMENT))


def fetch_avito_used_head_lines(*, count: int = AVITO_USED_HEAD_COUNT) -> list[str]:
    """Первые N лотов с Авито: заголовок, цена, оценка в скобках."""
    proc = subprocess.run(
        [
            "docker",
            "exec",
            "avito-webhook",
            "python3",
            AVITO_USED_SHOWCASE_SCRIPT,
            "--json",
            "--first",
            str(count),
        ],
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"avito_used_showcase failed: {(proc.stderr or proc.stdout or '').strip()}"
        )
    lines = json.loads((proc.stdout or "").strip() or "[]")
    if len(lines) < count:
        raise RuntimeError(f"need {count} Avito phone lines, got {len(lines)}")
    return lines


def markup_used_price(base: int) -> int:
    if base < 14000:
        markup = 1500
    elif base <= 45000:
        markup = 2500
    elif base <= 66000:
        markup = 3000
    elif base <= 81000:
        markup = 4000
    else:
        markup = 4500
    return base + markup


def _condition_suffix(text: str) -> str:
    if re.search(r"отличн\w*\s+состояни", text, re.IGNORECASE):
        return " (5)"
    if re.search(r"очень\s+хорош", text, re.IGNORECASE):
        return " (5-)"
    if re.search(r"хорош\w*\s+состояни", text, re.IGNORECASE):
        return " (4)"
    return ""


def parse_technica_lot(text: str) -> str | None:
    """Parse one technica_Apple post into a showcase line, or None if skip."""
    if not text or "бронь" in text.lower():
        return None
    if "iphone" not in text.lower():
        return None

    name_m = _TECHNICA_IPHONE_RE.search(text)
    price_m = _TECHNICA_PRICE_RE.search(text)
    if not name_m or not price_m:
        return None

    name = name_m.group(1).strip()
    if "2 сим карты" in text.lower():
        name = _append_dual_after_storage(name)

    base = _parse_price_int(price_m.group(1))
    price = _format_price_dots(markup_used_price(base))
    suffix = _condition_suffix(text)
    return f"• {name} - {price}₽{suffix}"


def is_iphone_17_pro_line(line: str) -> bool:
    low = line.lower()
    if "17 pro max" in low:
        return False
    return bool(_IPHONE_17_PRO_RE.search(line))


def pick_used_showcase(
    all_lines: list[str],
    *,
    pro17: int = USED_IPHONE_17_PRO_MIN,
    total: int = TECHNICA_USED_COUNT,
) -> list[str]:
    if len(all_lines) < total:
        raise RuntimeError(f"need {total} used iPhone lots, found {len(all_lines)}")

    pro_lines = [x for x in all_lines if is_iphone_17_pro_line(x)]
    if len(pro_lines) < pro17:
        raise RuntimeError(
            f"need {pro17} iPhone 17 Pro in technica_Apple feed, found {len(pro_lines)}"
        )

    must_have = pro_lines[:pro17]
    must_set = set(must_have)
    rest = [x for x in all_lines if x not in must_set]
    picked = must_have + rest[: total - pro17]
    order = {line: idx for idx, line in enumerate(all_lines)}
    picked.sort(key=order.get)
    return picked


async def fetch_technica_used_lines(
    client: TelegramClient,
    *,
    count: int = TECHNICA_USED_COUNT,
    scan_limit: int = 500,
) -> list[str]:
    entity = await client.get_entity(TECHNICA_APPLE_CHANNEL)
    lines: list[str] = []
    async for msg in client.iter_messages(entity, limit=scan_limit):
        if not msg.text:
            continue
        line = parse_technica_lot(msg.text)
        if line:
            lines.append(line)
    return pick_used_showcase(lines, total=count)


async def build_used_iphone_showcase(client: TelegramClient) -> list[str]:
    avito = fetch_avito_used_head_lines(count=AVITO_USED_HEAD_COUNT)
    technica = await fetch_technica_used_lines(client)
    return avito + [USED_SECTION_SEP] + technica


def _strip_bold_line(raw: str) -> str | None:
    line = raw.strip()
    if not line:
        return None
    if line.startswith("`"):
        line = line.strip("`").strip()
    else:
        line = line.strip("`").strip()
    if not line:
        return None
    if line.startswith("**") and line.endswith("**"):
        return line.strip("*").strip()
    if line.startswith("**") and _PRICE_DOT_TAIL.search(line):
        return line.strip("*").strip()
    if _PRICE_DOT_TAIL.search(line):
        return line
    return None


def parse_catalog_bold_lines(text: str) -> list[str]:
    """Product rows like **Name … 12.300** from a price post."""
    items: list[str] = []
    for raw in (text or "").splitlines():
        if "▬" in raw:
            continue
        clean = _strip_bold_line(raw)
        if clean and _PRICE_DOT_TAIL.search(clean):
            items.append(clean)
    return items


def is_apple_airpods_line(clean: str) -> bool:
    if _NON_APPLE_AUDIO_RE.search(clean):
        return False
    return bool(re.search(r"\bairpods\b", clean, re.I))


def is_apple_watch_line(clean: str) -> bool:
    if _NON_APPLE_AUDIO_RE.search(clean):
        return False
    low = clean.lower()
    if re.search(r"\bairpods\b", low):
        return False
    if re.search(r"\b(apple\s*watch|aw\s+(?:se|s\d|ultra)|\baw\b)", low):
        return True
    if re.search(r"\bwatch\s+(?:se|ultra|\d)", low):
        return True
    if re.search(r"\b(se\s*\d|s1[012]|ultra\s*\d)\b", low):
        return True
    return False


def parse_airpods_sections(text: str) -> tuple[list[str], list[str]]:
    """Split AirPods post into regular AirPods and AirPods Max rows (Apple only)."""
    regular: list[str] = []
    max_items: list[str] = []
    section: str | None = None
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        bare = line.strip("`").strip()
        if bare == AIRPODS_SECTION:
            section = "regular"
            continue
        if bare == AIRPODS_MAX_SECTION:
            section = "max"
            continue
        if "▬" in line:
            continue
        clean = _strip_bold_line(raw)
        if not clean or not _PRICE_DOT_TAIL.search(clean):
            continue
        if section == "regular" and is_apple_airpods_line(clean):
            if "max" not in clean.lower():
                regular.append(clean)
        elif section == "max" and is_apple_airpods_line(clean) and "max" in clean.lower():
            max_items.append(clean)
    return regular, max_items


def _iphone_section_header_keys(allowed_headers: tuple[str, ...]) -> set[str]:
    return {h.strip("*").strip().lower() for h in allowed_headers}


def _is_iphone_catalog_row(bare: str) -> bool:
    """Bold row with price (not a bare section title like «iPhone 18 Pro»)."""
    if _PRICE_DOT_TAIL.search(bare):
        return True
    if re.search(r"\d+\s*(?:gb|tb)\b", bare, re.I) and re.search(r"\d", bare):
        return True
    return False


def _parse_iphone_section_catalog(
    text: str,
    *,
    allowed_headers: tuple[str, ...],
) -> list[str]:
    items: list[str] = []
    in_block = False
    header_norm = _iphone_section_header_keys(allowed_headers)
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        bare = line.strip("*").strip()
        if bare.lower() in header_norm:
            in_block = True
            continue
        if line.startswith("**") and re.match(r"^iPhone\b", bare, re.I):
            if _is_iphone_catalog_row(bare):
                if in_block:
                    clean = _strip_bold_line(raw)
                    if clean and not re.search(r"GB\.\d{3}", clean, re.I):
                        items.append(clean)
                continue
            in_block = False
            continue
        if "▬" in line:
            continue
        if not in_block:
            continue
        clean = _strip_bold_line(raw)
        if not clean:
            continue
        if re.search(r"GB\.\d{3}", clean, re.I):
            continue
        if _PRICE_DOT_TAIL.search(clean):
            items.append(clean)
    return items


def parse_iphone18_catalog_lines(text: str) -> list[str]:
    """Duo + 18 Pro + 18 Pro Max rows from price post 116."""
    return _parse_iphone_section_catalog(text, allowed_headers=IPHONE18_HEADERS)


def parse_iphone17_catalog_lines(text: str) -> list[str]:
    """iPhone 17 lineup rows from price post 67."""
    return _parse_iphone_section_catalog(text, allowed_headers=IPHONE17_HEADERS)


def _showcase_key(clean: str) -> str:
    m = _PRICE_DOT_TAIL.search(clean)
    if not m:
        return ""
    body = clean[: m.start()].strip()
    body = re.sub(r"[\U0001F1E0-\U0001F1FF]{2}", "", body)
    body = re.sub(r"\s*\+\s*$", "", body).strip()
    if not re.match(r"^iphone\b", body, re.I):
        body = f"iPhone {body}"
    return normalize_model(body)


def merge_best_iphone_prices(*catalogs: list[str]) -> list[tuple[str, int]]:
    """Unique models with minimum price across posts (17 + 18)."""
    best: dict[str, tuple[str, int]] = {}
    for catalog in catalogs:
        for clean in catalog:
            key = _showcase_key(clean)
            if not key:
                continue
            m = _PRICE_DOT_TAIL.search(clean)
            if not m:
                continue
            price = _parse_price_int(m.group(1))
            prev = best.get(key)
            if not prev or price < prev[1]:
                best[key] = (clean, price)
    return list(best.values())


def pick_watch_showcase(
    watch_main: list[str], watch_ultra: list[str], *, ultra: int = 2, total: int = 5
) -> list[str]:
    if len(watch_ultra) < ultra:
        raise RuntimeError(f"need {ultra} AW Ultra lines, found {len(watch_ultra)}")
    need_other = total - ultra
    if len(watch_main) < need_other:
        raise RuntimeError(f"need {need_other} other AW lines, found {len(watch_main)}")
    picked = pick_random(watch_ultra, ultra) + pick_random(watch_main, need_other)
    random.shuffle(picked)
    return picked


def build_airpods_iwatch_showcase(
    airpods_regular: list[str],
    airpods_max: list[str],
    watch_main: list[str],
    watch_ultra: list[str],
) -> list[str]:
    airpods_regular = merge_accessory_lines_avg_price(airpods_regular)
    airpods_max = merge_accessory_lines_avg_price(airpods_max)
    if not airpods_regular:
        raise RuntimeError("no regular AirPods lines in price post")
    if len(airpods_max) < 2:
        raise RuntimeError(f"need 2 AirPods Max lines, found {len(airpods_max)}")
    watch_main = merge_accessory_lines_avg_price(
        [x for x in watch_main if is_apple_watch_line(x)]
    )
    watch_ultra = merge_accessory_lines_avg_price(
        [x for x in watch_ultra if is_apple_watch_line(x)]
    )
    picked_max = pick_random(airpods_max, 2)
    picked_watch = pick_watch_showcase(watch_main, watch_ultra, ultra=2, total=5)
    raw = airpods_regular + picked_max + picked_watch
    merged_showcase = merge_accessory_lines_avg_price(raw)
    return [format_catalog_line(x) for x in merged_showcase]


def parse_asis_plus_lines(text: str) -> list[str]:
    """Only (ASIS+) product rows from Уценка — skip plain ASIS and footnotes."""
    items: list[str] = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("➖") or line.startswith("✂️"):
            continue
        if "уважаемые" in line.lower() or line.startswith("📱"):
            continue
        if not _ASIS_PLUS_RE.search(line):
            continue
        if re.match(r"^\d+\.\s*\(?\s*asis", line, re.I):
            continue
        stripped = re.sub(r"\s*\(?\s*asis\s*\+\s*\)?\s*", "", line, flags=re.I).strip()
        if not _PRICE_SPACE_TAIL.search(stripped):
            continue
        if len(line) > 100:
            continue
        items.append(line)
    return items


def is_iphone_17_pro(line: str) -> bool:
    low = line.lower()
    if "17 pro max" in low:
        return False
    return bool(_IPHONE_17_PRO_RE.search(line))


def _clean_showcase_name(name: str) -> str:
    name = name.strip().strip("`").strip("*")
    name = _SHOWCASE_DECOR_RE.sub("", name)
    name = re.sub(r"^[^\w(«]+", "", name)
    name = _FLAG_RE.sub("", name)
    name = re.sub(r"\s*\+\s*$", "", name)
    name = re.sub(r"\s+", " ", name).strip()
    return name


def _airpods_variant_tag(low: str) -> str:
    """Разные SKU: обычные / Wireless / ANC не смешиваем при усреднении."""
    if re.search(r"\bwireless\b", low):
        return "wireless"
    if re.search(r"\banc\b", low) and "airpods max" not in low:
        return "anc"
    return "base"


def _accessory_merge_key(name: str) -> str:
    """Один ключ = одна позиция; флаги стран и мелочи схлопываем, варианты — нет."""
    n = _clean_showcase_name(name).lower()
    if "airpods" in n:
        tag = _airpods_variant_tag(n)
        base = re.sub(r"\bwireless\b", " ", n, flags=re.I)
        base = re.sub(r"\banc\b", " ", base, flags=re.I)
        if "max" not in base:
            base = re.sub(r"\busb-?c\b", " ", base, flags=re.I)
            base = re.sub(r"\(\s*20\d{2}\s*\)", " ", base)
        else:
            base = re.sub(r"\busb-?c\b", " ", base, flags=re.I)
            base = re.sub(r"\(\s*20\d{2}\s*\)", " ", base)
        base = re.sub(r"\s+", " ", base).strip()
        return f"{base}|{tag}"
    n = re.sub(r"\busb-?c\b", " ", n, flags=re.I)
    n = re.sub(r"\(\s*20\d{2}\s*\)", " ", n)
    n = re.sub(r"\s+", " ", n).strip()
    return n


def merge_accessory_lines_avg_price(lines: list[str]) -> list[str]:
    """Схлопываем дубли; цена — среднее между вариантами."""
    groups: dict[str, list[tuple[str, int]]] = {}
    for clean in lines:
        m = _PRICE_DOT_TAIL.search(clean)
        if not m:
            continue
        raw_name = clean[: m.start()]
        key = _accessory_merge_key(raw_name)
        if not key:
            continue
        price = _parse_price_int(m.group(1))
        display = _clean_showcase_name(raw_name)
        groups.setdefault(key, []).append((display, price))
    merged: list[str] = []
    for _, items in groups.items():
        prices = [p for _, p in items]
        avg = round(sum(prices) / len(prices))
        display_name = min((n for n, _ in items), key=len)
        merged.append(f"{display_name} {_format_price_dots(avg)}")
    return merged


def format_catalog_line(catalog_line: str) -> str:
    catalog_line = catalog_line.strip().strip("`").strip("*")
    m = _PRICE_DOT_TAIL.search(catalog_line)
    if not m:
        return _clean_showcase_name(catalog_line)
    price = _parse_price_int(m.group(1))
    name = _clean_showcase_name(catalog_line[: m.start()])
    if re.match(r"^18\s+Pro\b", name, re.I) and not name.lower().startswith("iphone"):
        name = "iPhone " + name
    return f"{name} - {_format_price_dots(price)}₽"


def _bucket_showcase_line(clean: str) -> str:
    low = clean.lower()
    if "duo" in low:
        return "duo"
    if re.search(r"\b18\s+pro\s+max\b", low) or re.search(r"\biphone\s+18\s+pro\s+max\b", low):
        return "18pm"
    if re.search(r"\b18\s+pro\b", low) or re.search(r"\biphone\s+18\s+pro\b", low):
        return "18pro"
    if re.search(r"\b17\s+pro\s+max\b", low):
        return "17pm"
    if re.search(r"\b17\s+pro\b", low):
        return "17pro"
    if re.search(r"\b17\s+air\b", low):
        return "17air"
    if re.search(r"\biphone\s+17\b", low):
        return "17"
    return "other"


def format_showcase_price_line(clean: str, base_price: int) -> str:
    """Best source price + STOCK_BEST_PRICE_MARKUP for «iPhone в наличии»."""
    retail = base_price + STOCK_BEST_PRICE_MARKUP
    m = _PRICE_DOT_TAIL.search(clean)
    if not m:
        return format_catalog_line(clean)
    name = clean[: m.start()].strip()
    name = re.sub(r"\s*\+\s*$", "", name).strip()
    if re.match(r"^18\s+Pro\b", name, re.I) and not name.lower().startswith("iphone"):
        name = "iPhone " + name
    if re.match(r"^17\s+", name, re.I) and not name.lower().startswith("iphone"):
        name = "iPhone " + name
    return f"{name} - {_format_price_dots(retail)}₽"


def pick_stock_showcase(
    merged: list[tuple[str, int]], *, total: int = STOCK_SHOWCASE_COUNT
) -> list[str]:
    if len(merged) < total:
        raise RuntimeError(f"need {total} iPhone lines after merge, found {len(merged)}")
    buckets: dict[str, list[tuple[str, int]]] = {}
    for clean, price in merged:
        buckets.setdefault(_bucket_showcase_line(clean), []).append((clean, price))
    order = ("duo", "18pro", "18pm", "17pro", "17pm", "17air", "17", "other")
    picked: list[tuple[str, int]] = []
    for key in order:
        if buckets.get(key) and len(picked) < total:
            picked.append(random.choice(buckets[key]))
    used = {(c, p) for c, p in picked}
    rest = [(c, p) for c, p in merged if (c, p) not in used]
    while len(picked) < total and rest:
        choice = random.choice(rest)
        picked.append(choice)
        rest = [x for x in rest if x != choice]
    random.shuffle(picked)
    return [format_showcase_price_line(c, p) for c, p in picked]


def format_asis_line(asis_line: str) -> str:
    """Drop ASIS+ tag; format like parts channel device lines."""
    clean = re.sub(r"\s*\(?\s*asis\s*\+\s*\)?\s*", "", asis_line, flags=re.I).strip()
    m = _PRICE_SPACE_TAIL.search(clean)
    if not m:
        return clean
    flag = (m.group(1) or "").strip()
    price = _adjust_price(m.group(2))
    name = clean[: m.start()].strip()
    fm = re.search(r"([\U0001F1E0-\U0001F1FF]{2})\s*$", name)
    if fm:
        flag = flag or fm.group(1)
        name = name[: fm.start()].strip()
    if flag:
        return f"{name} - {price}₽ {flag}"
    return f"{name} - {price}₽"


def pick_random(items: list[str], count: int) -> list[str]:
    return random.sample(items, count)


def pick_asis_showcase(items: list[str], *, pro17: int = 2, total: int = 4) -> list[str]:
    pro_items = [x for x in items if is_iphone_17_pro(x)]
    other_items = [x for x in items if not is_iphone_17_pro(x)]
    if len(pro_items) < pro17:
        raise RuntimeError(f"need {pro17} iPhone 17 Pro ASIS+, found {len(pro_items)}")
    need_other = total - pro17
    if len(other_items) < need_other:
        raise RuntimeError(f"need {need_other} other ASIS+ lines, found {len(other_items)}")
    picked = pick_random(pro_items, pro17) + pick_random(other_items, need_other)
    random.shuffle(picked)
    return picked


def patch_stock_block(original: str, showcase_lines: list[str]) -> str:
    if STOCK_HEADER not in original or BOXLESS_HEADER not in original:
        raise ValueError("parts post layout changed — stock markers not found")
    head, tail = original.split(STOCK_HEADER, 1)
    _, rest = tail.split(BOXLESS_HEADER, 1)
    return (
        head
        + STOCK_HEADER
        + "\n\n"
        + "\n".join(showcase_lines)
        + "\n\n"
        + BOXLESS_HEADER
        + rest
    )


def patch_boxless_block(original: str, showcase_lines: list[str]) -> str:
    if BOXLESS_HEADER not in original or BOXLESS_END not in original:
        raise ValueError("parts post layout changed — boxless markers not found")
    head, tail = original.split(BOXLESS_HEADER, 1)
    _, rest = tail.split(BOXLESS_END, 1)
    return (
        head
        + BOXLESS_HEADER
        + "\n"
        + "\n".join(showcase_lines)
        + BOXLESS_END
        + rest
    )


def patch_airpods_iwatch_block(original: str, showcase_lines: list[str]) -> str:
    if AIRPODS_IWATCH_HEADER not in original:
        raise ValueError("parts post layout changed — AirPods/iWatch header not found")
    head, tail = original.split(AIRPODS_IWATCH_HEADER, 1)
    body = "\n\n" + "\n".join(showcase_lines)
    if AIRPODS_IWATCH_END in tail:
        _, rest = tail.split(AIRPODS_IWATCH_END, 1)
        return head + AIRPODS_IWATCH_HEADER + body + AIRPODS_IWATCH_END + rest
    if USED_START in tail:
        _, rest = tail.split(USED_START, 1)
        return head + AIRPODS_IWATCH_HEADER + body + "\n\n\n" + USED_START + rest
    raise ValueError("parts post layout changed — AirPods/iWatch end marker not found")


def patch_used_iphones_block(original: str, iphone_lines: list[str]) -> str:
    if USED_START not in original:
        raise ValueError("parts post layout changed — used iPhone start not found")
    head, after_start = original.split(USED_START, 1)
    block = (
        USED_START
        + USED_BLOCK_LEAD
        + "\n".join(iphone_lines)
    )
    if USED_IPHONE_END in after_start:
        _, rest = after_start.split(USED_IPHONE_END, 1)
        return head + block + USED_IPHONE_END + rest
    return head + block


async def main() -> None:
    client = make_client(SESSION, API_ID, API_HASH)
    await client.start()

    price_iphone_18 = await client.get_messages(DEST_ID, ids=MSG_IPHONE_18)
    price_iphone_17 = await client.get_messages(DEST_ID, ids=MSG_IPHONE_17)
    price_ucenka = await client.get_messages(DEST_ID, ids=MSG_UCENKA)
    price_airpods = await client.get_messages(DEST_ID, ids=MSG_AIRPODS)
    price_watch_main = await client.get_messages(DEST_ID, ids=MSG_WATCH_MAIN)
    price_watch_ultra = await client.get_messages(DEST_ID, ids=MSG_WATCH_ULTRA)
    parts_msg = await client.get_messages(PARTS_CHANNEL_ID, ids=PARTS_MSG_IPHONE_STOCK)

    if not price_iphone_18 or not price_iphone_18.text:
        raise RuntimeError(f"price post {MSG_IPHONE_18} empty or missing")
    if not price_iphone_17 or not price_iphone_17.text:
        raise RuntimeError(f"price post {MSG_IPHONE_17} empty or missing")
    if not price_ucenka or not price_ucenka.text:
        raise RuntimeError(f"price post {MSG_UCENKA} empty or missing")
    if not price_airpods or not price_airpods.text:
        raise RuntimeError(f"price post {MSG_AIRPODS} empty or missing")
    if not price_watch_main or not price_watch_main.text:
        raise RuntimeError(f"price post {MSG_WATCH_MAIN} empty or missing")
    if not price_watch_ultra or not price_watch_ultra.text:
        raise RuntimeError(f"price post {MSG_WATCH_ULTRA} empty or missing")
    if not parts_msg or not parts_msg.text:
        raise RuntimeError(f"parts post {PARTS_MSG_IPHONE_STOCK} empty or missing")

    catalog_18 = parse_iphone18_catalog_lines(price_iphone_18.text)
    catalog_17 = parse_iphone17_catalog_lines(price_iphone_17.text)
    merged = merge_best_iphone_prices(catalog_18, catalog_17)
    if len(merged) < STOCK_SHOWCASE_COUNT:
        raise RuntimeError(
            f"only {len(merged)} unique iPhone lines (17+18), need {STOCK_SHOWCASE_COUNT}"
        )

    asis_items = parse_asis_plus_lines(price_ucenka.text)
    if len(asis_items) < 4:
        raise RuntimeError(f"only {len(asis_items)} ASIS+ lines in ucenka post")

    airpods_regular, airpods_max = parse_airpods_sections(price_airpods.text)
    watch_main = parse_catalog_bold_lines(price_watch_main.text)
    watch_ultra = parse_catalog_bold_lines(price_watch_ultra.text)

    stock_showcase = pick_stock_showcase(merged, total=STOCK_SHOWCASE_COUNT)
    boxless_showcase = [
        format_asis_line(x) for x in pick_asis_showcase(asis_items, pro17=2, total=4)
    ]
    airpods_iwatch_showcase = build_airpods_iwatch_showcase(
        airpods_regular, airpods_max, watch_main, watch_ultra
    )
    used_iphone_showcase = await build_used_iphone_showcase(client)

    updated = patch_stock_block(parts_msg.text, stock_showcase)
    updated = patch_boxless_block(updated, boxless_showcase)
    updated = patch_airpods_iwatch_block(updated, airpods_iwatch_showcase)
    updated = patch_used_iphones_block(updated, used_iphone_showcase)

    if updated == parts_msg.text:
        print("No changes — showcase already up to date", flush=True)
    else:
        await client.edit_message(PARTS_CHANNEL_ID, PARTS_MSG_IPHONE_STOCK, updated)
        print("Updated parts post 5", flush=True)
        print("iPhone в наличии:", flush=True)
        for line in stock_showcase:
            print(" ", line, flush=True)
        print("Без комплектации:", flush=True)
        for line in boxless_showcase:
            print(" ", line, flush=True)
        print("AirPods / iWatch:", flush=True)
        for line in airpods_iwatch_showcase:
            print(" ", line, flush=True)
        print("Б/у iPhone:", flush=True)
        for line in used_iphone_showcase:
            print(" ", line, flush=True)

    await client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
