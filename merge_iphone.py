"""
Merge iPhone 16 and 17 data from 3 channels into unified posts.
Run manually or called by price_bot for initial setup.
"""

import asyncio
import math
import random
import re
from telethon import TelegramClient
from tg_client import make_client

API_ID = 30002618
API_HASH = 'c51c73ce98cfa1355b19ef9c0eb6bac0'
DEST_ID = -1004367295800
AMT_ID = -1002495379884
TOP_PRICE_ID = -1001880830141
BIGBAG_ID = -1001561197447
USE_BIGBAG = False  # Гига Опт / BIGBAG OPT — отключён

async def _empty_msgs():
    """No-op async iterator when BIGBAG is disabled."""
    if False:
        yield None

client = make_client('/root/price_bot/price_updater_session', API_ID, API_HASH)

# === MARKUP ===
def round_up_100(p):
    return math.ceil(p / 100) * 100

def markup(price, pct, min_add=0):
    return round_up_100(int(price + max(price * pct, min_add)))

# === PARSE FUNCTIONS ===

def detect_sim_type(text):
    """Detect SIM type from flag emoji or explicit text.
    Returns 'esim', 'sim+esim', 'dualsim', or '' (unknown).
    """
    t = text.lower()
    # Explicit annotations take priority
    if 'dualsim' in t or '2 sim' in t or '2sim' in t:
        return 'dualsim'
    if re.search(r'sim\s*\+\s*esim', t) or 'nano+esim' in t or 'nano + esim' in t:
        return 'sim+esim'
    if re.search(r'\besim\b', t):
        return 'esim'
    # Detect from flags
    flags = re.findall(r'[\U0001F1E0-\U0001F1FF]{2}', text)
    flag_str = ''.join(flags)
    esim_flags = ['🇺🇸', '🇯🇵']
    dual_flags = ['🇨🇳']
    sim_esim_flags = ['🇪🇺', '🇦🇺', '🇭🇰', '🇮🇳', '🇬🇧', '🇰🇷', '🇮🇪', '🇧🇷']
    # 🇦🇪 is ambiguous — usually eSIM but sometimes sim+esim
    for f in flags:
        if f in dual_flags:
            return 'dualsim'
        if f in sim_esim_flags:
            return 'sim+esim'
    for f in flags:
        if f in esim_flags:
            return 'esim'
    if '🇦🇪' in flag_str:
        return 'esim'  # default for UAE
    return ''


def normalize_model(text):
    """Normalize model name for dedup. SIM type is handled separately."""
    t = text.lower().strip()
    t = re.sub(r'\s+', ' ', t)
    t = t.replace('**', '')
    # BIGBAG writes "17 Max" meaning "17 Pro Max"
    t = re.sub(r'\b(\d+)\s+max\b', r'\1 pro max', t)
    # TP writes "Air 256" meaning "17 Air 256" — prefix with section number
    # (handled at parse time, not here)
    t = re.sub(r'(\d+)\s*gb', r'\1', t)
    t = re.sub(r'(\d+)\s*tb', r'\1tb', t)
    # Remove sim annotations
    t = re.sub(r'\(?\s*nano\s*\+?\s*esim\s*\)?', '', t)
    t = re.sub(r'\(?\s*sim\s*\+\s*esim\s*\)?', '', t)
    t = re.sub(r'\(?\s*esim\s*\)?', '', t)
    t = re.sub(r'\(\s*e\b', '', t)  # AMT «(eSim)» broken to «(e» after partial strip
    t = re.sub(r'\(\s*$', '', t)
    t = re.sub(r'\(?\s*2\s*sim\s*\)?', '', t)
    t = re.sub(r'\(?\s*dualsim\s*\)?', '', t)
    # Remove flags
    t = re.sub(r'[\U0001F1E0-\U0001F1FF]+', '', t)
    # Remove prices
    t = re.sub(r'[-–]\s*[\d.]+\s*$', '', t)
    t = re.sub(r'\b\d{4,6}\b\s*$', '', t)
    t = re.sub(r'\d+\.\d{3}\s*$', '', t)
    # Normalize colors
    colors = {
        'midnight': 'black', 'space gray': 'gray', 'space grey': 'gray',
        'starlight': 'white', 'sky blue': 'skyblue',
    }
    for old, new in colors.items():
        t = t.replace(old, new)
    t = re.sub(r'\s+', ' ', t).strip()
    return t


def extract_flags(text: str) -> str:
    flags = re.findall(r"[\U0001F1E0-\U0001F1FF]{2}", text or "")
    return flags[0] if flags else ""


def _is_iphone18_model(text: str) -> bool:
    return bool(re.search(r"\b(iPhone\s+)?18\b", text or "", re.I))


def format_iphone18_channel_name(text: str) -> str:
    """Retail channel: 256/512 without GB; Burg shorthand; drop stray «+» from SIM."""
    if not (text or "").strip():
        return text
    t = text.strip()
    t = re.sub(r"\bburgundy\b", "Burg", t, flags=re.I)
    t = re.sub(r"\b(256|512)\s*gb\b", r"\1", t, flags=re.I)
    t = re.sub(r"\b(256|512)GB\b", r"\1", t)
    t = re.sub(r"\s\+\s*", " ", t)
    t = re.sub(r"\s+\+\s*$", "", t)
    t = re.sub(r"(?<=\w)\+(?=\s|$)", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


_IPHONE18_TAIL_RE = re.compile(
    r"^(?P<prefix>.*?)(?P<flag>[\U0001F1E0-\U0001F1FF]{2})?(?P<price>\d{1,3}\.\d{3})\s*₽\s*$"
)
_US_JP_FLAGS = frozenset({"🇺🇸", "🇯🇵"})


def parse_channel_price_line(line: str) -> tuple[str, str | None, int] | None:
    bare = (line or "").replace("**", "").strip()
    m = _IPHONE18_TAIL_RE.match(bare)
    if not m:
        return None
    price = int(m.group("price").replace(".", ""))
    return m.group("prefix").strip(), m.group("flag"), price


def collapse_iphone18_us_jp_rows(
    rows: list[tuple[str, int]], *, max_delta: int = 1000
) -> list[tuple[str, int]]:
    """Same config: 🇺🇸+🇯🇵 with equal price → one line (random flag); if Δ < max_delta → min price."""
    from collections import defaultdict

    recs: list[tuple[int, str, int, str | None, int, str]] = []
    for i, (display, sort_price) in enumerate(rows):
        parsed = parse_channel_price_line(display)
        if not parsed:
            recs.append((i, display, sort_price, None, sort_price, ""))
            continue
        prefix, flag, price = parsed
        key = format_iphone18_channel_name(prefix).lower()
        recs.append((i, display, sort_price, flag, price, key))

    drop: set[int] = set()
    by_key: dict[str, list] = defaultdict(list)
    for r in recs:
        if not r[5]:
            continue
        by_key[r[5]].append(r)

    for recs_g in by_key.values():
        twins = [r for r in recs_g if r[3] in _US_JP_FLAGS]
        if len(twins) < 2:
            continue
        us = [r for r in twins if r[3] == "🇺🇸"]
        jp = [r for r in twins if r[3] == "🇯🇵"]
        if not us or not jp:
            continue
        best_us = min(us, key=lambda r: r[4])
        best_jp = min(jp, key=lambda r: r[4])
        delta = abs(best_us[4] - best_jp[4])
        if delta >= max_delta:
            continue
        if best_us[4] == best_jp[4]:
            tied = [r for r in twins if r[4] == best_us[4] and r[3] in _US_JP_FLAGS]
            keep_idx = random.choice(tied)[0]
        else:
            keep_idx = best_us[0] if best_us[4] < best_jp[4] else best_jp[0]
        for r in twins:
            if r[0] != keep_idx:
                drop.add(r[0])

    return [rows[i] for i in range(len(rows)) if i not in drop]


def collapse_iphone18_us_jp_lines(
    lines: list[str], *, max_delta: int = 1000
) -> list[str]:
    rows: list[tuple[str, int]] = []
    for ln in lines:
        parsed = parse_channel_price_line(ln)
        rows.append((ln, parsed[2] if parsed else 10**9))
    return [d for d, _ in collapse_iphone18_us_jp_rows(rows, max_delta=max_delta)]


def normalize_iphone18_retail_line(line: str) -> str:
    """Fix model fragment in a full iPhone 18 price line."""
    bare = (line or "").replace("**", "").strip()
    if not _is_iphone18_model(bare):
        return line
    m = re.search(
        r"(\s*[\U0001F1E0-\U0001F1FF]{2})?\s*(\d{1,3}\.\d{3})\s*₽\s*$",
        bare,
    )
    if not m:
        return format_iphone18_channel_name(bare)
    prefix = bare[: m.start()]
    suffix = bare[m.start() :]
    return format_iphone18_channel_name(prefix).strip() + suffix


def format_retail_line(model_part: str, price: int, source_line: str = "") -> str:
    """Unified retail line: model, country flag glued to price (DeviceMe style)."""
    flags = extract_flags(source_line) or extract_flags(model_part)
    model_part = re.sub(r"[\U0001F1E0-\U0001F1FF]{2}", "", model_part).strip()
    model_part = clean_display(model_part)
    if _is_iphone18_model(model_part):
        model_part = format_iphone18_channel_name(model_part)
    if model_part and not re.match(r"^iPhone\b", model_part, re.I):
        model_part = f"iPhone {model_part}"
    ps = f"{price:,}".replace(",", ".")
    if flags:
        return f"{model_part} {flags}{ps} ₽"
    return f"{model_part} {ps} ₽"


def clean_display(text):
    """Clean display text: remove (eSim)/(SIM+eSIM) etc, capitalize properly."""
    t = text.strip()
    # Remove ALL sim annotations from display since we have legend at bottom
    t = re.sub(r'\s*\(\s*SIM\s*\+\s*eSIM\s*\)\s*', ' ', t, flags=re.IGNORECASE)
    t = re.sub(r'\s*\(\s*eSim\s*\)\s*', ' ', t, flags=re.IGNORECASE)
    t = re.sub(r'\s*\(\s*2\s*sim\s*\)\s*', ' ', t, flags=re.IGNORECASE)
    t = re.sub(r'\s*\(?\s*eSim\s*\)?\s*', ' ', t, flags=re.IGNORECASE)
    t = re.sub(r'\s*\(?\s*SIM\s*\+\s*eSIM\s*\)?\s*', ' ', t, flags=re.IGNORECASE)
    t = re.sub(r'\s*Nano\s*\+?\s*eSIM?\s*', ' ', t, flags=re.IGNORECASE)
    t = re.sub(r'\s*Nano\s*\+\s*', ' ', t, flags=re.IGNORECASE)
    # Remove any remaining orphaned "(SIM +" or similar
    t = re.sub(r'\s*\(\s*SIM\s*\+?\s*\)?\s*', ' ', t, flags=re.IGNORECASE)
    t = re.sub(r'\s*\(\s*\)\s*', ' ', t)
    # Normalize GB
    t = re.sub(r'(\d+)\s*GB', r'\1GB', t, flags=re.IGNORECASE)
    # Ensure GB suffix for common storage sizes without it
    t = re.sub(r'\b(128|256|512)\b(?!\s*[GTg])', r'\1GB', t)
    # Capitalize model name parts
    t = re.sub(r'\b(pro|max|plus|air|ultra)\b', lambda m: m.group(1).capitalize(), t, flags=re.IGNORECASE)
    # Fix "17 Max" → "17 Pro Max" (BIGBAG shorthand)
    t = re.sub(r'\b(\d+)\s+Max\b', r'\1 Pro Max', t)
    # Capitalize color names
    t = re.sub(r'\b(black|white|blue|pink|red|green|teal|sage|lavender|gold|silver|orange|desert|natural|ultramarine|purple|midnight|starlight|graphite|cream|indigo|blush|citrus|copper|yellow)\b',
               lambda m: m.group(1).capitalize(), t, flags=re.IGNORECASE)
    t = re.sub(r'\s+', ' ', t).strip()
    return t


def parse_bigbag_lines(text, target_section):
    """Parse BIGBAG post. Returns list of (display_text, dedup_key, raw_price)."""
    items = []
    lines = text.split('\n')
    in_section = False
    current_header = ''

    for line in lines:
        stripped = line.strip().replace('**', '')
        if not stripped:
            continue

        # Section header detection
        if re.match(r'^iPhone\s+\d', stripped, re.IGNORECASE):
            header_lower = stripped.lower()
            in_section = target_section.lower() in header_lower
            if in_section:
                current_header = stripped
            continue

        if not in_section:
            continue

        # Parse: "16 128GB Black 🇮🇳56.500"
        m = re.search(r'([\d.]+)\s*$', stripped)
        if m:
            price_str = m.group(1).replace('.', '')
            try:
                price = int(price_str)
            except ValueError:
                continue
            if price < 3000:
                continue
            model_part = stripped[:m.start()].strip()
            sim = detect_sim_type(stripped)
            dedup = normalize_model(model_part) + '|' + sim
            # Apply +5% markup
            new_price = markup(price, 0.05)
            formatted = f'{new_price:,}'.replace(',', '.')
            display = f'{model_part}{formatted} ₽'
            display = clean_display(display)
            items.append((display, dedup, new_price))

    return items


def parse_top_price_lines(text, target_section):
    """Parse TOP PRICE post. Format: '17 Pro 256 Orange eSim 🇺🇸 87500'"""
    items = []
    lines = text.split('\n')
    in_section = False

    for line in lines:
        stripped = line.strip().replace('**', '')
        if not stripped:
            continue

        # Section headers: ➖➖➖➖17➖➖➖➖ or ➖➖➖➖16➖➖➖➖
        if stripped.startswith('➖'):
            section_num = stripped.replace('➖', '').strip()
            # "17" or "16" or "16 Pro Max"
            in_section = target_section in section_num or section_num == target_section
            continue

        if not in_section:
            continue

        # Parse: model flag price
        # Find last number (price)
        nums = list(re.finditer(r'\b(\d{4,6})\b', stripped))
        if not nums:
            continue
        last_num = nums[-1]
        price_str = last_num.group(1)
        try:
            price = int(price_str)
        except ValueError:
            continue
        if price < 5000:
            continue

        model_part = stripped[:last_num.start()].strip()
        # TP often omits section number: "Air 256 White" should be "17 Air 256 White"
        if not re.match(r'^\d', model_part):
            model_part = f'{target_section} {model_part}'
        sim = detect_sim_type(stripped)
        dedup = normalize_model(model_part) + '|' + sim
        # Apply +6% min 3000 markup
        new_price = markup(price, 0.06, 3000)
        formatted = f'{new_price:,}'.replace(',', '.')
        
        display = f'{model_part}{formatted} ₽'
        display = clean_display(display)
        items.append((display, dedup, new_price))

    return items


def parse_amt_lines(text, target_section):
    """Parse AMT post. Format: '17 pro 256 orange 🇯🇵 (eSim) - 88.800'"""
    items = []
    lines = text.split('\n')
    in_section = False

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue

        # Section header: 📱iPhone 17 or 📱iPhone 16
        if re.match(r'^📱?\s*iPhone\s+\d', stripped, re.IGNORECASE):
            header = re.sub(r'^📱?\s*', '', stripped)
            in_section = target_section.lower() in header.lower()
            continue

        if not in_section:
            continue

        # Skip non-product lines (USB-C adapters etc)
        if '🔌' in stripped or 'USB' in stripped or 'adapter' in stripped.lower():
            in_section = False
            continue

        # Parse: "17 pro 256 orange 🇯🇵 (eSim) - 88.800"
        m = re.search(r'[-–]\s*([\d.]+)\s*$', stripped)
        if m:
            price_str = m.group(1).replace('.', '')
            try:
                price = int(price_str)
            except ValueError:
                continue
            if price < 3000:
                continue
            model_part = stripped[:m.start()].strip()
            # Remove trailing dash
            model_part = model_part.rstrip('- –').strip()
            sim = detect_sim_type(stripped)
            dedup = normalize_model(model_part) + '|' + sim
            # Apply +6% min 3000 markup
            new_price = markup(price, 0.06, 3000)
            formatted = f'{new_price:,}'.replace(',', '.')
            # Capitalize first letter of each word for display
            display_model = model_part
            display = f'{display_model} {formatted} ₽'
            display = clean_display(display)
            items.append((display, dedup, new_price))

    return items



def parse_duo_lines(text, source="top"):
    """Parse iPhone Duo lines from TOP / BIGBAG / AMT price posts.

    TOP:   `iPhone Duo 256 Night Sky eSIM 202000`
    BIGBAG:`Duo 256GB Star White 🇯🇵 199.900` under "iPhone Duo" header
    AMT:   `duo 256 night sky 🇺🇸 (eSim) - 202.000` under 📱iPhone Duo
    """
    items = []
    if not text:
        return items
    lines = text.split("\n")
    in_section = source != "bigbag"
    if source == "amt":
        in_section = False

    if source == "top":
        has_duo_header = any(
            re.search(r"НОВИНКА\s*·\s*iPhone Duo", ln, re.I)
            or re.match(r"^[—*\s\-–]*iPhone\s+DUO[—*\s\-–]*$", ln.strip().replace("**", "").strip("`"), re.I)
            for ln in lines
        )
        if has_duo_header:
            in_section = False

    for line in lines:
        stripped = line.strip().replace("**", "").strip("`").strip()
        if not stripped:
            continue

        if source == "top":
            # Headers only — do not match product lines like "iPhone Duo 256 ..."
            if re.search(r"НОВИНКА\s*·\s*iPhone Duo", stripped, re.I):
                in_section = True
                continue
            if re.match(r"^[—\-–]*\s*iPhone\s+DUO\s*[—\-–]*$", stripped, re.I):
                in_section = True
                continue
            if stripped.startswith("—") or stripped.startswith("-") or stripped.startswith("–"):
                if re.search(r"iPhone\s+DUO\b", stripped, re.I) and not re.search(r"\d{3,}", stripped):
                    in_section = True
                elif re.search(r"iPhone\s+\d", stripped, re.I):
                    in_section = False
                continue
            if stripped.startswith("➖"):
                in_section = False
                continue
        elif source == "bigbag":
            header = stripped.strip("`")
            if re.match(r"^iPhone\s+Duo\b", header, re.I):
                in_section = True
                continue
            if re.match(r"^iPhone\s+\d", header, re.I):
                in_section = False
                continue
        elif source == "amt":
            if re.match(r"^📱?\s*iPhone\s+Duo\b", stripped, re.I):
                in_section = True
                continue
            if re.match(r"^📱?\s*iPhone\s+\d", stripped, re.I):
                in_section = False
                continue
            if "🔌" in stripped or "USB" in stripped:
                in_section = False
                continue

        if not in_section:
            continue

        m_price = re.search(r"(?:[-–]\s*)?([\d.]+)\s*$", stripped)
        if not m_price:
            continue
        price_str = m_price.group(1).replace(".", "")
        try:
            price = int(price_str)
        except ValueError:
            continue
        if price < 50000:
            continue

        model_part = stripped[: m_price.start()].strip().rstrip("- –").strip()
        model_part = re.sub(r"^📱\s*", "", model_part)
        if re.match(r"^Duo\b", model_part, re.I):
            model_part = "iPhone " + model_part
        if not re.search(r"iphone\s+duo", model_part, re.I):
            continue
        model_part = re.sub(
            r"\b(128|256|512)\b(?!\s*[GTgt])",
            r"\1GB",
            model_part,
        )
        model_part = re.sub(r"\b1\s*TB\b", "1TB", model_part, flags=re.I)
        model_part = re.sub(r"\b2\s*TB\b", "2TB", model_part, flags=re.I)
        model_part = re.sub(r"\bnight\s+sky\b", "Night Sky", model_part, flags=re.I)
        model_part = re.sub(r"\bstar\s+white\b", "Star White", model_part, flags=re.I)

        sim = detect_sim_type(stripped)
        if not sim and source == "top" and re.search(r"\besim\b", stripped, re.I):
            sim = "esim"
        dedup = normalize_model(model_part) + "|" + sim
        if source == "bigbag":
            new_price = markup(price, 0.05)
        else:
            new_price = markup(price, 0.06, 3000)
        formatted = f"{new_price:,}".replace(",", ".")
        display = clean_display(f"{model_part} {formatted} ₽")
        display = re.sub(r"\bnight\s+sky\b", "Night Sky", display, flags=re.I)
        display = re.sub(r"\bstar\s+white\b", "Star White", display, flags=re.I)
        items.append((display, dedup, new_price))

    return items


def parse_top_iphone18_lines(text: str) -> list:
    """TOP PRICE combined post (Duo + iPhone 18), section «— iPhone 18 —»."""
    items = []
    if not text:
        return items
    in_section = False
    for line in text.split("\n"):
        stripped = line.strip().replace("**", "").strip("`").strip()
        if not stripped:
            continue
        if re.search(r"iPhone\s+18\b", stripped, re.I) and "duo" not in stripped.lower():
            in_section = True
            continue
        if re.match(r"^[—\-–]", stripped) and re.search(r"iPhone\s+\d", stripped, re.I):
            if not re.search(r"iPhone\s+18", stripped, re.I):
                in_section = False
            continue
        if not in_section:
            continue
        nums = list(re.finditer(r"\b(\d{4,6})\b", stripped))
        if not nums:
            continue
        last = nums[-1]
        try:
            price = int(last.group(1))
        except ValueError:
            continue
        if price < 50000:
            continue
        model_part = stripped[: last.start()].strip()
        if not re.match(r"^iPhone\b", model_part, re.I):
            model_part = f"iPhone {model_part}"
        sim = detect_sim_type(stripped)
        dedup = normalize_model(model_part) + "|" + sim
        new_price = markup(price, 0.06, 3000)
        display = format_retail_line(model_part, new_price, stripped)
        items.append((display, dedup, new_price))
    return items


def parse_amt_iphone18_lines(text: str) -> list:
    """AMT «📱iPhone 18» block — Pro / Pro Max (not Duo)."""
    items = []
    if not text:
        return items
    in_section = False
    for line in text.split("\n"):
        stripped = line.strip()
        if not stripped:
            continue
        if re.match(r"^📱?\s*iPhone\s+18\b", stripped, re.I):
            in_section = True
            continue
        if re.match(r"^📱?\s*iPhone\s+\d", stripped, re.I) and "18" not in stripped:
            in_section = False
            continue
        if not in_section:
            continue
        if re.match(r"^duo\b", stripped, re.I):
            continue
        m = re.search(r"[-–]\s*([\d.]+)\s*$", stripped)
        if not m:
            continue
        price_str = m.group(1).replace(".", "")
        try:
            price = int(price_str)
        except ValueError:
            continue
        if price < 50000:
            continue
        model_part = stripped[: m.start()].strip().rstrip("- –").strip()
        if not re.match(r"^iPhone\b", model_part, re.I):
            model_part = f"iPhone {model_part}"
        sim = detect_sim_type(stripped)
        dedup = normalize_model(model_part) + "|" + sim
        new_price = markup(price, 0.06, 3000)
        display = format_retail_line(model_part, new_price, stripped)
        items.append((display, dedup, new_price))
    return items


def merge_and_format(all_items, section_title, *, bold: bool = True, min_price: bool = False):
    """Merge items from all sources, dedup by model, sort by price.
    Returns formatted text block.

    Source priority (lower wins): amt=0, top=1, bigbag=2.
    AMT is preferred for the retail channel / site even when slightly dearer.
    """
    source_rank = {"amt": 0, "top": 1, "bigbag": 2, "other": 9}
    seen = {}
    for item in all_items:
        if len(item) == 4:
            display, dedup, price, source = item
        else:
            display, dedup, price = item
            source = "other"
        rank = source_rank.get(source, 9)
        cur = seen.get(dedup)
        if min_price:
            if cur is None or price < cur[1]:
                seen[dedup] = (display, price, rank)
        elif cur is None or rank < cur[2] or (rank == cur[2] and price < cur[1]):
            seen[dedup] = (display, price, rank)

    # Sort by price (drop source rank from tuples)
    sorted_items = sorted(((d, p) for d, p, _r in seen.values()), key=lambda x: x[1])

    # Group by sub-model (17, 17 Air, 17 Pro, 17 Pro Max, etc.)
    groups = {}
    for display, price in sorted_items:
        display_lower = display.lower()
        if 'pro max' in display_lower:
            group = f'{section_title} Pro Max'
        elif 'pro' in display_lower:
            group = f'{section_title} Pro'
        elif 'plus' in display_lower:
            group = f'{section_title} Plus'
        elif 'air' in display_lower:
            group = f'{section_title} Air'
        elif re.search(r'\d+e\b', display_lower):
            group = f'{section_title}e'
        else:
            group = section_title
        
        if group not in groups:
            groups[group] = []
        groups[group].append((display, price))

    if not bold and re.search(r"\biPhone\s+18\b", section_title, re.I):
        for gname in list(groups.keys()):
            if not re.search(r"\biPhone\s+18\b", gname, re.I):
                continue
            groups[gname] = collapse_iphone18_us_jp_rows(groups[gname])

    # Order groups logically
    group_order = [
        f'{section_title}e',
        section_title,
        f'{section_title} Air',
        f'{section_title} Plus',
        f'{section_title} Pro',
        f'{section_title} Pro Max',
    ]

    lines = []
    for group_name in group_order:
        if group_name not in groups:
            continue
        # Header with underline
        if bold:
            lines.append(f"**{group_name}**")
        else:
            lines.append(group_name)
        lines.append("▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬")
        for display, price in groups[group_name]:
            row = f"**{display}**" if bold else display
            if not bold and re.search(r"\biPhone\s+18\b", group_name, re.I):
                row = normalize_iphone18_retail_line(row)
            lines.append(row)
        lines.append("")

    # Add SIM legend for 16 and 17
    sim_legend = (
        '🇺🇸🇯🇵🇦🇪 eSim\n'
        '🇪🇺🇦🇺🇭🇰🇮🇳🇬🇧🇰🇷 nanoSim+eSim\n'
        '🇨🇳 dualSim'
    )
    lines.append(sim_legend)

    return '\n'.join(lines)


async def main():
    await client.connect()
    print('Connected', flush=True)

    # === Fetch source data ===
    # BIGBAG
    bb_16_text = ''
    bb_17_text = ''
    async for msg in (client.iter_messages(BIGBAG_ID, limit=30) if USE_BIGBAG else _empty_msgs()):
        txt = (msg.text or '')
        if 'iPhone 16' in txt and not bb_16_text:
            bb_16_text = txt
            print(f'BIGBAG 16: msg {msg.id}', flush=True)
        if 'iPhone 17' in txt and 'Pro' not in txt.split('\n')[0] and not bb_17_text:
            bb_17_text = txt
            print(f'BIGBAG 17: msg {msg.id}', flush=True)

    # Also get BIGBAG 17 Pro
    bb_17pro_text = ''
    async for msg in (client.iter_messages(BIGBAG_ID, limit=30) if USE_BIGBAG else _empty_msgs()):
        txt = (msg.text or '')
        if 'iPhone 17 Pro' in txt and not bb_17pro_text:
            bb_17pro_text = txt
            print(f'BIGBAG 17 Pro: msg {msg.id}', flush=True)
            break

    # TOP PRICE (separate posts for 16 and 17)
    tp_17_text = ''
    tp_16_text = ''
    async for msg in client.iter_messages(TOP_PRICE_ID, limit=30):
        txt = (msg.text or '')
        if '➖➖➖➖17➖➖➖➖' in txt and not tp_17_text:
            tp_17_text = txt
            print(f'TOP PRICE 17: msg {msg.id}', flush=True)
        if '➖➖➖➖16➖➖➖➖' in txt and not tp_16_text:
            tp_16_text = txt
            print(f'TOP PRICE 16: msg {msg.id}', flush=True)
        if tp_17_text and tp_16_text:
            break

    # AMT
    amt_16_text = ''
    amt_17_text = ''
    async for msg in client.iter_messages(AMT_ID, limit=100):
        txt = (msg.text or '')
        if '📱iPhone 16' in txt and not amt_16_text:
            amt_16_text = txt
            print(f'AMT 16: msg {msg.id}', flush=True)
        if '📱iPhone 17' in txt and not amt_17_text:
            amt_17_text = txt
            print(f'AMT 17: msg {msg.id}', flush=True)
        if amt_16_text and amt_17_text:
            break

    # === Parse iPhone 16 ===
    print('\n--- Parsing iPhone 16 ---', flush=True)
    items_16 = []
    
    def _tag(rows, source):
        return [(d, k, p, source) for d, k, p in rows]

    for section in ['iPhone 16', 'iPhone 16 Pro', 'iPhone 16 Pro Max', 'iPhone 16e']:
        bb = parse_bigbag_lines(bb_16_text, section)
        items_16.extend(_tag(bb, 'bigbag'))
        print(f'  BIGBAG {section}: {len(bb)} items', flush=True)

    tp16 = parse_top_price_lines(tp_16_text, '16')
    items_16.extend(_tag(tp16, 'top'))
    print(f'  TOP PRICE 16: {len(tp16)} items', flush=True)

    amt16 = parse_amt_lines(amt_16_text, 'iPhone 16')
    items_16.extend(_tag(amt16, 'amt'))
    print(f'  AMT 16: {len(amt16)} items', flush=True)

    text_16 = merge_and_format(items_16, 'iPhone 16')
    print(f'  Merged iPhone 16: {len(text_16)} chars', flush=True)

    # === Parse iPhone 17 ===
    print('\n--- Parsing iPhone 17 ---', flush=True)
    items_17 = []

    for section in ['iPhone 17', 'iPhone 17 Air', 'iPhone 17 Pro', 'iPhone 17 Pro Max', 'iPhone 17e']:
        bb = parse_bigbag_lines(bb_17_text, section)
        items_17.extend(_tag(bb, 'bigbag'))
        bb2 = parse_bigbag_lines(bb_17pro_text, section)
        items_17.extend(_tag(bb2, 'bigbag'))
        total = len(bb) + len(bb2)
        if total:
            print(f'  BIGBAG {section}: {total} items', flush=True)

    tp17 = parse_top_price_lines(tp_17_text, '17')
    items_17.extend(_tag(tp17, 'top'))
    print(f'  TOP PRICE 17: {len(tp17)} items', flush=True)

    amt17 = parse_amt_lines(amt_17_text, 'iPhone 17')
    items_17.extend(_tag(amt17, 'amt'))
    print(f'  AMT 17: {len(amt17)} items', flush=True)

    text_17 = merge_and_format(items_17, 'iPhone 17')
    print(f'  Merged iPhone 17: {len(text_17)} chars', flush=True)

    # === Post to channel ===
    # Edit existing posts (msg 66 = iPhone 16, msg 67 = iPhone 17)
    print('\n--- Updating channel ---', flush=True)

    if len(text_16) > 4096:
        text_16 = text_16[:4090] + '...'
    if len(text_17) > 4096:
        text_17 = text_17[:4090] + '...'

    try:
        await client.edit_message(DEST_ID, 66, text_16)
        print(f'Updated msg 66 (iPhone 16)', flush=True)
    except Exception as e:
        print(f'Error editing 66: {e}', flush=True)

    try:
        await client.edit_message(DEST_ID, 67, text_17)
        print(f'Updated msg 67 (iPhone 17)', flush=True)
    except Exception as e:
        print(f'Error editing 67: {e}', flush=True)

    # Show first 30 lines of each
    print('\n=== iPhone 16 (first 20 lines) ===', flush=True)
    for line in text_16.split('\n')[:20]:
        print(f'  {line}', flush=True)

    print('\n=== iPhone 17 (first 20 lines) ===', flush=True)
    for line in text_17.split('\n')[:20]:
        print(f'  {line}', flush=True)

    await client.disconnect()
    print('\nDone!', flush=True)

if __name__ == "__main__":
    asyncio.run(main())
