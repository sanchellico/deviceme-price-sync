"""
Merge iPad and MacBook data into unified posts.

iPad sources: TOP PRICE + AMT + PriceSpb (СПб); BIGBAG OPT отключён.
MacBook sources: TOP PRICE + AMT only (BIGBAG OPT disabled).

iPad sections: iPad Air / iPad mini / iPad 11 / iPad Pro
MacBook sections: MacBook Air / MacBook Neo / MacBook Pro
"""
import asyncio, os, re, math, sys
sys.path.insert(0, '/root/price_bot')


def _load_price_env() -> None:
    env_path = "/root/deviceme-enrich/secrets/env"
    if not os.path.isfile(env_path):
        return
    for raw in open(env_path, encoding="utf-8"):
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
from telethon import TelegramClient
from tg_client import make_client
from top_price_sections import fetch_top_section
from channel_posts import DEST_ID, MSG_IPAD, MSG_IPAD_2, MSG_MAC, MSG_AIRPODS, MSG_WATCH_ULTRA
from merge_aw_ap import fetch_merged_airpods, fetch_merged_watch_ultra
import pricespb_common as spb
from ipad_canonical import ipad_build_item, merge_ipad_items

API_ID = 30002618
API_HASH = 'c51c73ce98cfa1355b19ef9c0eb6bac0'
AMT_ID = -1002495379884
TOP_PRICE_ID = -1001880830141
BIGBAG_ID = -1001561197447
USE_BIGBAG = False  # Гига Опт / BIGBAG OPT — отключён

async def _empty_msgs():
    """No-op async iterator when BIGBAG is disabled."""
    if False:
        yield None

client = make_client('/root/price_bot/price_updater_session', API_ID, API_HASH)

def ru100(p): return math.ceil(p / 100) * 100
def mkup(price, pct, min_add=0): return ru100(int(price + max(price * pct, min_add)))

# ============ NORMALIZE / CLEAN ============

def normalize_ipad(text):
    """Normalize iPad model for dedup key."""
    t = text.lower().strip().replace('**', '')
    t = re.sub(r'\s+', ' ', t)
    # Remove year annotations (careful with word boundary to not glue adjacent words)
    t = re.sub(r'\s*\(?\s*20\d{2}\s*\)?\s*', ' ', t)
    # Remove NEW emoji
    t = t.replace('\U0001f195', '')
    # Remove flags
    t = re.sub(r'[\U0001F1E0-\U0001F1FF]+', '', t)
    # Remove other emoji
    t = re.sub(r'[📱✏️🆕]', '', t)
    # Remove prices at end
    t = re.sub(r'[-–]\s*[\d.]+\s*$', '', t)
    t = re.sub(r'\b\d{4,6}\b\s*$', '', t)
    t = re.sub(r'\d+\.\d{3}\s*$', '', t)
    # Remove article numbers (must have mix of letters+digits, like mhfd4, mcx44)
    t = re.sub(r'\b(?=[a-z]*\d)(?=\d*[a-z])[a-z0-9]{4,10}\b', '', t)
    # Remove stray dashes
    t = re.sub(r'\s*-\s*', ' ', t)
    # Normalize wi-fi / wifi / Wi‑Fi
    t = re.sub(r'wi[\-‑\s]*fi', 'wifi', t)
    # Normalize LTE/5G/Cellular
    t = re.sub(r'\b(lte|cellular|5g)\b', 'lte', t)
    # Normalize storage
    t = re.sub(r'(\d+)\s*gb', r'\1', t)
    t = re.sub(r'(\d+)\s*tb', r'\1tb', t)
    # Remove "A16" chip in iPad 11 context
    t = re.sub(r'\(a16\)', '', t)
    # TP uses "Air 7"/"Air 8" -> normalize to "air"
    t = re.sub(r'air\s*[78]', 'air', t)
    # Remove chip gen: M3/M4/M5
    t = re.sub(r'\bm[2345]\b', '', t)
    # Remove "(year)" leftovers
    t = re.sub(r'\(\s*\)', '', t)
    # Clean double "ipad ipad" if any
    t = re.sub(r'\bipad\s+ipad\b', 'ipad', t)
    t = re.sub(r'\s+', ' ', t).strip()
    # Sort non-prefix parts to normalize order (wifi 256 blue = 256 blue wifi)
    parts = t.split()
    prefix = []
    rest = []
    in_prefix = True
    for p in parts:
        if in_prefix and (p in ('ipad', 'air', 'mini', 'pro', '11', '13') or p.startswith('ipad')):
            prefix.append(p)
        else:
            in_prefix = False
            rest.append(p)
    rest.sort()
    return ' '.join(prefix + rest)


def normalize_mac(text):
    """Normalize MacBook model for dedup key."""
    t = text.lower().strip().replace('**', '')
    t = re.sub(r'\s+', ' ', t)
    # Remove year (replace with space to avoid gluing adjacent words)
    t = re.sub(r'\s*\(?\s*20\d{2}\s*\)?\s*', ' ', t)
    t = t.replace('\U0001f195', '')
    # Remove flags
    t = re.sub(r'[\U0001F1E0-\U0001F1FF]+', '', t)
    # Remove emoji
    t = re.sub(r'[💻🖥🆕]', '', t)
    # Remove prices
    t = re.sub(r'[-–]\s*[\d.]+\s*$', '', t)
    t = re.sub(r'\b\d{4,6}\b\s*$', '', t)
    t = re.sub(r'\d+\.\d{3}\s*$', '', t)
    # Remove article numbers (must have mix of letters+digits, like mhfd4, mcx44)
    t = re.sub(r'\b(?=[a-z]*\d)(?=\d*[a-z])[a-z0-9]{4,10}\b', '', t)
    # Remove parenthesized article numbers
    t = re.sub(r'\([a-z0-9]{4,8}\)', '', t)
    # Remove empty parentheses
    t = re.sub(r'\(\s*\)', '', t)
    # Remove stray dashes
    t = re.sub(r'\s*-\s*', ' ', t)
    # Normalize chip descriptions
    t = re.sub(r'chip\s+(max|pro)', r'\1', t)
    t = re.sub(r'\d+c\s*cpu', '', t)
    t = re.sub(r'\d+c\s*gpu', '', t)
    # "A18 Pro" -> "a18"
    t = re.sub(r'a18\s*pro?', 'a18', t)
    # Normalize storage: 1024 -> 1tb, 2048 -> 2tb
    t = re.sub(r'\b1024\b', '1tb', t)
    t = re.sub(r'\b2048\b', '2tb', t)
    t = re.sub(r'(\d+)\s*gb', r'\1', t)
    t = re.sub(r'(\d+)\s*tb', r'\1tb', t)
    # Normalize Neo naming: remove year but keep "neo"
    t = re.sub(r'neo\s+\d{4}', 'neo', t)
    # Neo is always 13" - remove "13" for dedup consistency
    t = re.sub(r'neo\s+13\b', 'neo', t)
    # Remove "neo" prefix duplication: "neo indigo" / "neo silver" etc
    t = re.sub(r'\bneo\s+(indigo|silver|citrus|blush)\b', r'\1', t)
    # Remove M-chip generation for dedup: M1/M4/M5 etc vary by channel
    # But keep "pro" and "max" chip designations since they differ
    t = re.sub(r'\bm[12345]\b', '', t)
    t = re.sub(r'\s+', ' ', t).strip()
    # Sort parts after prefix for consistent dedup
    parts = t.split()
    prefix = []
    rest = []
    in_prefix = True
    for p in parts:
        if in_prefix and p in ('macbook', 'air', 'neo', 'pro', '13', '14', '15', '16'):
            prefix.append(p)
        else:
            in_prefix = False
            rest.append(p)
    rest.sort()
    return ' '.join(prefix + rest)


def sanitize_disp(text: str) -> str:
    """Единый стиль строк: без ` и лишних * (Telegram markdown)."""
    t = (text or "").strip().replace("`", "").replace("**", "")
    return re.sub(r"\s+", " ", t).strip()


def clean_display(text):
    """Clean display text for output."""
    t = sanitize_disp(text)
    t = t.replace('🆕', '').replace('📱', '').replace('💻', '').replace('🖥', '')
    # Remove article numbers like MHFD4, MCX44, MW1J3, Z1H8000QT etc - patterns in parentheses or standalone
    t = re.sub(r'\s*\([A-Z][A-Z0-9]{3,8}\)\s*', ' ', t)
    t = re.sub(r'\s+[A-Z][A-Z0-9]{5,10}(?=\s|$)', '', t)  # Long codes like Z1H8000QT
    t = re.sub(r'\s+[A-Z][A-Z0-9]{3,5}(?=\s+🇺🇸|\s+🇷🇺|\s+🇯🇵|\s+🇮🇳|\s+🇪🇺|\s+🇭🇰|\s+🇨🇳|\s+🇦🇪|\s+🇧🇷|\s+🇰🇷|\s+🇦🇺|\s*$)', '', t)
    # Capitalize colors
    t = re.sub(r'\b(black|white|blue|pink|red|green|midnight|starlight|'
               r'silver|gold|gray|grey|purple|yellow|orange|indigo|citrus|blush|'
               r'space black|space gray|sky blue|slate|natural)\b',
               lambda m: m.group(1).title(), t, flags=re.IGNORECASE)
    # "Space black" -> "Space Black"
    t = re.sub(r'Space\s+(Black|Gray)', lambda m: f'Space {m.group(1).title()}', t)
    # Remove (year)
    t = re.sub(r'\s*\(\s*20\d{2}\s*\)\s*', ' ', t)
    # Normalize Wi-Fi display
    t = re.sub(r'wi[\-‑\s]*fi', 'Wi-Fi', t, flags=re.IGNORECASE)
    # Normalize storage display: 1024 -> 1TB, 2048 -> 2TB
    t = re.sub(r'\b1024\b', '1TB', t)
    t = re.sub(r'\b2048\b', '2TB', t)
    # Remove "Neo" prefix from color names
    t = re.sub(r'\bNeo\s+(Indigo|Silver|Citrus|Blush)\b', r'\1', t)
    # Remove "2026" year from Neo models
    t = re.sub(r'\b2026\b', '', t)
    # Remove "Tb " inconsistency -> TB
    t = re.sub(r'(\d)Tb\b', r'\1TB', t)
    # Remove CPU/GPU specs
    t = re.sub(r'\(M5 Pro \d+C CPU,\d+C GPU\)', 'M5 Pro', t, flags=re.IGNORECASE)
    t = re.sub(r'\(M5 Pro \d+C CPU, \d+C GPU\)', 'M5 Pro', t, flags=re.IGNORECASE)
    # Clean trailing dash before flag
    t = re.sub(r'\s*-\s*(?=🇺🇸|🇷🇺|🇯🇵|🇮🇳|🇪🇺|🇭🇰|🇨🇳|🇦🇪)', ' ', t)
    # Fix "Tb" in display
    t = re.sub(r' Tb ', ' TB ', t)
    t = re.sub(r'\s+', ' ', t).strip()
    if re.match(r'^от\s+\d+', t, re.IGNORECASE):
        return None
    return t


# ============ IPAD PARSERS ============

def classify_ipad(text):
    """Classify iPad model into section."""
    t = text.lower()
    if 'pro' in t:
        return 'iPad Pro'
    if 'air' in t:
        return 'iPad Air'
    if 'mini' in t:
        return 'iPad mini'
    if re.search(r'ipad\s*11|ipad\s*\(?\s*11|ipad 11', t):
        return 'iPad 11'
    # Lines with just storage like "128 Blue Wi-Fi" in an iPad 11 context
    return None


def parse_ipad_bb(texts):
    """Parse iPad from BIGBAG messages (109=Air, 110=Mini+11, 111=Pro)."""
    items = []
    for text in texts:
        if not text:
            continue
        lines = text.split('\n')
        current_section = None
        for line in lines:
            s = line.strip().replace('**', '')
            if not s:
                continue
            sl = s.lower()
            if 'magic keyboard' in sl or 'pencil' in sl:
                continue

            # Check if line has a price
            m = re.search(r'([\d.]+)\s*$', s)
            has_price = False
            if m:
                p = m.group(1).replace('.', '')
                try:
                    price = int(p)
                    has_price = price >= 10000
                except:
                    pass

            # Section header = contains section keyword but has NO price
            if not has_price:
                if 'ipad air' in sl:
                    current_section = 'iPad Air'
                elif 'ipad mini' in sl:
                    current_section = 'iPad mini'
                elif 'ipad 11' in sl:
                    current_section = 'iPad 11'
                elif 'ipad pro' in sl:
                    current_section = 'iPad Pro'
                continue

            if not has_price:
                continue

            model = s[:m.start()].strip().rstrip('-–').strip()
            section = classify_ipad(model) or current_section
            if not section:
                continue

            new_p = mkup(price, 0.05)
            fmt = f'{new_p:,}'.replace(',', '.')
            built = ipad_build_item(model, new_p, section)
            if built:
                items.append(built)
    return items


def parse_ipad_tp(text):
    """Parse iPad from TOP PRICE msg 1159."""
    items = []
    if not text:
        return items
    lines = text.split('\n')
    current_section = None
    for line in lines:
        s = line.strip().replace('**', '')
        if not s:
            continue
        sl = s.lower()
        # Skip pencil lines
        if 'pencil' in sl:
            continue
        # Detect section from ➖ headers
        if '➖' in s:
            header = re.sub(r'➖+', '', s).strip().lower()
            if 'mini' in header:
                current_section = 'iPad mini'
            elif header in ('11', 'ipad 11'):
                current_section = 'iPad 11'
            elif 'air' in header:
                current_section = 'iPad Air'
            elif 'pro' in header:
                current_section = 'iPad Pro'
            continue
        # Skip bulk prices
        if sl.startswith('от ') or sl.startswith('от '):
            continue

        nums = list(re.finditer(r'\b(\d{4,6})\b', s))
        if not nums:
            continue
        last = nums[-1]
        try:
            price = int(last.group(1))
        except:
            continue
        if price < 10000:
            continue
        model = s[:last.start()].strip()
        # Add "iPad" prefix context for TP which uses short names like "Air 8 11 128"
        ml = model.lower()
        if current_section and 'ipad' not in ml:
            if current_section == 'iPad Air':
                # "Air 8 11 128 Gray Wi-Fi" -> "iPad Air 11 128 Gray Wi-Fi"
                model = re.sub(r'^Air\s*8\s+', 'iPad Air ', model, flags=re.IGNORECASE)
                model = re.sub(r'^Air\s*7\s+', 'iPad Air ', model, flags=re.IGNORECASE)
                if not model.lower().startswith('ipad'):
                    model = f'iPad Air {model}'
            elif current_section == 'iPad mini':
                if not model.lower().startswith('ipad'):
                    model = f'iPad Mini {model}'
            elif current_section == 'iPad 11':
                if not model.lower().startswith('ipad'):
                    model = f'iPad {model}'
            elif current_section == 'iPad Pro':
                # "Pro 11 (2025) 512" -> "iPad Pro 11 512"
                if not model.lower().startswith('ipad'):
                    model = f'iPad {model}'

        section = classify_ipad(model) or current_section
        if not section:
            continue

        new_p = mkup(price, 0.06, 3000)
        fmt = f'{new_p:,}'.replace(',', '.')
        built = ipad_build_item(model, new_p, section)
        if built:
            items.append(built)
    return items


def parse_ipad_amt(text):
    """Parse iPad from AMT msg 43."""
    items = []
    if not text:
        return items
    lines = text.split('\n')
    current_section = None
    for line in lines:
        s = line.strip()
        if not s:
            continue
        sl = s.lower()
        # Skip pencil
        if 'pencil' in sl:
            continue

        # Check price first
        m = re.search(r'[-–]\s*([\d.]+)\s*$', s)
        has_price = False
        if m:
            p = m.group(1).replace('.', '')
            try:
                price = int(p)
                has_price = price >= 10000
            except:
                pass

        # Section headers: lines with 📱 or pure section names without price
        if not has_price:
            if '📱' in s or (sl.startswith('ipad') and not re.search(r'\d{4,}', s)):
                if 'pro' in sl:
                    current_section = 'iPad Pro'
                elif 'air' in sl:
                    current_section = 'iPad Air'
                elif 'mini' in sl:
                    current_section = 'iPad mini'
                elif '11' in s:
                    current_section = 'iPad 11'
                elif 'ipad 10' in sl or 'ipad 9' in sl:
                    current_section = None
            continue

        if not current_section:
            continue

        model = s[:m.start()].rstrip('- –').strip()
        section = classify_ipad(model) or current_section
        if not section:
            continue

        new_p = mkup(price, 0.06, 3000)
        built = ipad_build_item(model, new_p, section)
        if built:
            items.append(built)
    return items


# ============ MACBOOK PARSERS ============

MAC_SECTION_ORDER = [
    'Magic Mouse',
    'MacBook Air',
    'MacBook Neo',
    'MacBook Pro',
    'Mac mini',
]


def classify_mac(text):
    """Classify Mac model into retail post section."""
    t = text.lower()
    if 'imac' in t or 'mac studio' in t:
        return None
    if 'mac mini' in t or re.search(r'\bmini\s+m\d', t):
        return 'Mac mini'
    if 'neo' in t:
        return 'MacBook Neo'
    if ('pro' in t and 'macbook' in t) or re.match(r'^pro\s+\d', t.strip(), re.I):
        return 'MacBook Pro'
    if 'air' in t or re.match(r'^air\s+\d', t.strip(), re.I):
        return 'MacBook Air'
    if 'pro' in t:
        return 'MacBook Pro'
    return None


def _mac_tp_section_header(line: str) -> str | None:
    """TOP PRICE: «— MacBook Air 13 · M5 —» or legacy ➖ blocks."""
    s = line.strip().replace('**', '')
    if not s:
        return None
    sl = s.lower()
    if '➖' in s:
        header = re.sub(r'➖+', '', s).strip().lower()
    elif s.startswith(('—', '–', '-')) or '—' in s[:50]:
        header = re.sub(r'^[—\-–\s*]+', '', s)
        header = re.sub(r'[—\-–\s*]+$', '', header)
        header = re.sub(r'\s*·\s*', ' ', header).strip().lower()
    else:
        return None
    if 'mac mini' in header or 'macmini' in header:
        return 'Mac mini'
    if 'neo' in header:
        return 'MacBook Neo'
    if 'pro' in header:
        return 'MacBook Pro'
    if 'air' in header:
        return 'MacBook Air'
    if 'imac' in header:
        return None
    return None


def _expand_mac_model(model: str, section: str) -> str:
    m = model.strip().replace('`', '')
    if section == 'MacBook Air' and re.match(r'^Air\s+', m, re.I):
        return f'MacBook {m}'
    if section == 'MacBook Pro' and re.match(r'^Pro\s+', m, re.I):
        return f'MacBook {m}'
    if section == 'MacBook Neo' and re.match(r'^Neo\s+', m, re.I):
        return f'MacBook {m}'
    if section == 'Mac mini':
        return re.sub(r'^Mac\s+Mini', 'Mac mini', m, count=1, flags=re.I)
    return m


def parse_mac_bb(texts):
    """Parse MacBook from BIGBAG (112=Air, 113=Pro+Neo)."""
    items = []
    for text in texts:
        if not text:
            continue
        lines = text.split('\n')
        current_section = None
        for line in lines:
            s = line.strip().replace('**', '')
            if not s:
                continue
            sl = s.lower()

            # Check if line has a price
            m = re.search(r'([\d.]+)\s*$', s)
            has_price = False
            if m:
                p = m.group(1).replace('.', '')
                try:
                    price = int(p)
                    has_price = price >= 30000
                except:
                    pass

            # Section header = pure keyword without price
            if not has_price:
                if 'macbook air' in sl:
                    current_section = 'MacBook Air'
                elif 'macbook neo' in sl:
                    current_section = 'MacBook Neo'
                elif 'macbook pro' in sl:
                    current_section = 'MacBook Pro'
                continue

            model = s[:m.start()].strip().rstrip('-–').strip()
            section = classify_mac(model) or current_section
            if not section:
                continue

            new_p = mkup(price, 0.05)
            fmt = f'{new_p:,}'.replace(',', '.')
            disp = clean_display(f'{model} {fmt} ₽')
            if disp:
                items.append((disp, normalize_mac(model), new_p, section))
    return items


def parse_mac_tp(text):
    """Parse MacBook + Mac mini + Magic Mouse from TOP PRICE (modern — headers)."""
    items = []
    if not text:
        return items
    lines = text.split('\n')
    current_section = None
    for line in lines:
        s = line.strip().replace('**', '').strip('`')
        if not s:
            continue
        sl = s.lower()

        sec_hdr = _mac_tp_section_header(line)
        if sec_hdr is not None or (line.strip().startswith('**—') or '➖' in line):
            current_section = sec_hdr
            continue

        if 'magic mouse' in sl:
            nums = list(re.finditer(r'\b(\d{3,6})\b', s))
            if nums:
                last = nums[-1]
                try:
                    price = int(last.group(1))
                except ValueError:
                    price = None
                if price and price >= 3000:
                    model = s[:last.start()].strip()
                    model = re.sub(r'\bwhtie\b', 'White', model, flags=re.I)
                    new_p = mkup(price, 0.10, 4000)
                    fmt = f'{new_p:,}'.replace(',', '.')
                    disp = clean_display(f'{model} {fmt} ₽')
                    if disp:
                        items.append((disp, normalize_mac(model), new_p, 'Magic Mouse'))
            continue

        if not current_section:
            continue
        if sl.startswith('от '):
            continue

        nums = list(re.finditer(r'\b(\d{4,6})\b', s))
        if not nums:
            continue
        last = nums[-1]
        try:
            price = int(last.group(1))
        except ValueError:
            continue
        if price < 30000:
            continue
        model = _expand_mac_model(s[:last.start()].strip(), current_section)
        section = classify_mac(model) or current_section
        if not section:
            continue

        new_p = mkup(price, 0.10, 4000)
        fmt = f'{new_p:,}'.replace(',', '.')
        disp = clean_display(f'{model} {fmt} ₽')
        if disp:
            items.append((disp, normalize_mac(model), new_p, section))
    return items


def parse_mac_amt(text):
    """Parse MacBook from AMT msg 44."""
    items = []
    if not text:
        return items
    lines = text.split('\n')
    current_section = None
    for line in lines:
        s = line.strip()
        if not s:
            continue
        sl = s.lower()

        # Check price first
        m = re.search(r'[-–]\s*([\d.]+)\s*$', s)
        has_price = False
        if m:
            p = m.group(1).replace('.', '')
            try:
                price = int(p)
                has_price = price >= 30000
            except:
                pass

        # Section headers: lines with emoji or pure section names without price
        if not has_price:
            if '💻' in s or '🖥' in s or (sl.startswith('macbook') and not re.search(r'\d{4,}', s)):
                if 'neo' in sl:
                    current_section = 'MacBook Neo'
                elif 'pro' in sl:
                    current_section = 'MacBook Pro'
                elif 'air' in sl:
                    current_section = 'MacBook Air'
                elif 'mac mini' in sl or 'macmini' in sl:
                    current_section = 'Mac mini'
                elif 'imac' in sl:
                    current_section = None
            continue

        if not current_section:
            continue

        model = s[:m.start()].rstrip('- –').strip()
        section = classify_mac(model) or current_section
        if not section:
            continue

        # Mac markup: +10% min 4000
        new_p = mkup(price, 0.10, 4000)
        fmt = f'{new_p:,}'.replace(',', '.')
        disp = clean_display(f'{model} {fmt} ₽')
        if disp:
            items.append((disp, normalize_mac(model), new_p, section))
    return items


def parse_spb_ipad(text: str):
    """iPad rows from PriceSpb pricelist."""
    items = []
    if not text:
        return items
    for row in spb.parse_pricespb_pricelist(text):
        body = (row.get("body") or "").strip()
        if not re.search(r"\bipad\b", body, re.I):
            continue
        try:
            price = int(row["price"])
        except (KeyError, TypeError, ValueError):
            continue
        if price < 10_000:
            continue
        model = body
        section = classify_ipad(model)
        if not section:
            continue
        new_p = mkup(price, 0.05)
        fmt = f"{new_p:,}".replace(",", ".")
        built = ipad_build_item(model, new_p, section)
        if built:
            items.append(built)
    return items


# ============ MERGE ============

def merge_items(items, section_order):
    """Dedup by normalize key, keep min price, group by section."""
    seen = {}
    for d, k, p, sec in items:
        key = (k, sec)
        if key not in seen or p < seen[key][1]:
            seen[key] = (d, p, sec)

    groups = {}
    for (d, p, sec) in seen.values():
        groups.setdefault(sec, []).append((d, p))

    # Sort each group by price
    for sec in groups:
        groups[sec].sort(key=lambda x: x[1])

    lines = []
    for sec_name in section_order:
        if sec_name not in groups:
            continue
        lines.append(sec_name)
        lines.append('▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬')
        for d, p in groups[sec_name]:
            lines.append(sanitize_disp(d))
        lines.append('')
    return '\n'.join(lines)


# ============ MAIN ============

async def main():
    _load_price_env()
    await client.connect()
    print('Connected', flush=True)

    # ======== FETCH iPad sources ========
    bb_ipad_air = bb_ipad_mini = bb_ipad_pro = ''
    async for msg in (client.iter_messages(BIGBAG_ID, limit=30) if USE_BIGBAG else _empty_msgs()):
        txt = (msg.text or '')
        tl = txt.lower()[:60]
        if 'ipad air' in tl and not bb_ipad_air:
            bb_ipad_air = txt
            print(f'BB iPad Air: msg {msg.id}', flush=True)
        if ('ipad mini' in tl or 'ipad 11' in tl) and not bb_ipad_mini:
            bb_ipad_mini = txt
            print(f'BB iPad Mini/11: msg {msg.id}', flush=True)
        if 'ipad pro' in tl and not bb_ipad_pro:
            bb_ipad_pro = txt
            print(f'BB iPad Pro: msg {msg.id}', flush=True)

    tp_ipad, tp_ipad_id = await fetch_top_section(client, 'ipad')
    print(f'TP iPad: msg {tp_ipad_id}', flush=True)

    amt_ipad = ''
    async for msg in client.iter_messages(AMT_ID, limit=100):
        txt = (msg.text or '')
        if '📱' in txt[:5] and 'ipad' in txt.lower()[:20] and not amt_ipad:
            amt_ipad = txt
            print(f'AMT iPad: msg {msg.id}', flush=True)
            break

    # ======== FETCH MacBook sources ========
    # BIGBAG OPT disabled for MacBook — only TOP PRICE + AMT
    print('BB MacBook: skipped (OPT disabled)', flush=True)

    tp_mac, tp_mac_id = await fetch_top_section(client, 'mac')
    print(f'TP Mac: msg {tp_mac_id}', flush=True)

    amt_mac = ''
    async for msg in client.iter_messages(AMT_ID, limit=100):
        txt = (msg.text or '')
        if '💻' in txt[:5] and 'mac' in txt.lower()[:20] and not amt_mac:
            amt_mac = txt
            print(f'AMT Mac: msg {msg.id}', flush=True)
            break

    # ======== PARSE iPad ========
    print('\n--- iPad ---', flush=True)
    ipad_items = []

    if USE_BIGBAG:
        bb = parse_ipad_bb([bb_ipad_air, bb_ipad_mini, bb_ipad_pro])
        ipad_items.extend(bb)
        print(f'  BB: {len(bb)}', flush=True)
    else:
        print('  BB: 0 (USE_BIGBAG=False)', flush=True)

    tp = parse_ipad_tp(tp_ipad)
    ipad_items.extend(tp)
    print(f'  TP: {len(tp)}', flush=True)

    amt = parse_ipad_amt(amt_ipad)
    ipad_items.extend(amt)
    print(f'  AMT: {len(amt)}', flush=True)

    spb_text, spb_stale = await spb.fetch_pricespb_ipad_source()
    if spb_text and not spb_stale:
        spb_rows = parse_spb_ipad(spb_text)
        ipad_items.extend(spb_rows)
        print(f"  PriceSpb: {len(spb_rows)}", flush=True)
    else:
        print(f"  PriceSpb: skipped (stale={spb_stale}, empty={not spb_text})", flush=True)

    ipad_text = merge_ipad_items(ipad_items, ['iPad Air', 'iPad mini', 'iPad 11', 'iPad Pro'])
    print(f'  Merged text: {len(ipad_text)} chars', flush=True)

    # ======== PARSE MacBook ========
    print('\n--- MacBook ---', flush=True)
    mac_items = []

    print('  BB: 0 (OPT disabled)', flush=True)

    tp = parse_mac_tp(tp_mac)
    mac_items.extend(tp)
    print(f'  TP: {len(tp)}', flush=True)

    amt = parse_mac_amt(amt_mac)
    mac_items.extend(amt)
    print(f'  AMT: {len(amt)}', flush=True)

    mac_text = merge_items(mac_items, MAC_SECTION_ORDER)
    print(f'  Merged text: {len(mac_text)} chars', flush=True)

    # ======== UPDATE CHANNEL ========
    # 55 Watch | 56 Ultra | 59 iPad | 60 Mac | 61 AirPods | 62 Dyson

    if len(ipad_text) <= 4096:
        try:
            await client.edit_message(DEST_ID, MSG_IPAD, ipad_text)
            print(f'Updated msg {MSG_IPAD} (iPad - all)', flush=True)
        except Exception as e:
            print(f'Error editing iPad {MSG_IPAD}: {e}', flush=True)
        try:
            await client.delete_messages(DEST_ID, MSG_IPAD_2)
            print(f'Deleted msg {MSG_IPAD_2} (unused iPad slot)', flush=True)
        except Exception as e:
            print(f'Cannot delete {MSG_IPAD_2}: {e}', flush=True)
    else:
        ipad_text1 = merge_ipad_items(
            [i for i in ipad_items if i[3] in ('iPad Air', 'iPad mini')],
            ['iPad Air', 'iPad mini'],
        )
        ipad_text2 = merge_ipad_items(
            [i for i in ipad_items if i[3] in ('iPad 11', 'iPad Pro')],
            ['iPad 11', 'iPad Pro'],
        )
        try:
            await client.edit_message(DEST_ID, MSG_IPAD_2, ipad_text1[:4096])
            print(f'Updated msg {MSG_IPAD_2} (iPad Air+mini, {len(ipad_text1)} chars)', flush=True)
        except Exception as e:
            print(f'Error editing {MSG_IPAD_2}: {e}', flush=True)
        try:
            await client.edit_message(DEST_ID, MSG_IPAD, ipad_text2[:4096])
            print(f'Updated msg {MSG_IPAD} (iPad 11+Pro, {len(ipad_text2)} chars)', flush=True)
        except Exception as e:
            print(f'Error editing {MSG_IPAD}: {e}', flush=True)

    text_ap = await fetch_merged_airpods(client)
    print(f'  AirPods: {len(text_ap)} chars', flush=True)
    if text_ap.strip():
        try:
            await client.edit_message(DEST_ID, MSG_AIRPODS, text_ap[:4096])
            print(f'Updated msg {MSG_AIRPODS} (AirPods)', flush=True)
        except Exception as e:
            print(f'Error editing AirPods {MSG_AIRPODS}: {e}', flush=True)

    ultra_text = await fetch_merged_watch_ultra(client)
    print(f'  Ultra: {len(ultra_text)} chars', flush=True)
    try:
        await client.edit_message(
            DEST_ID, MSG_WATCH_ULTRA,
            ultra_text[:4096] if ultra_text.strip() else '—',
        )
        print(f'Updated msg {MSG_WATCH_ULTRA} (Watch Ultra)', flush=True)
    except Exception as e:
        print(f'Error editing Ultra {MSG_WATCH_ULTRA}: {e}', flush=True)

    if len(mac_text) <= 4096:
        try:
            await client.edit_message(DEST_ID, MSG_MAC, mac_text)
            print(f'Updated msg {MSG_MAC} (MacBook, {len(mac_text)} chars)', flush=True)
        except Exception as e:
            print(f'Error editing Mac {MSG_MAC}: {e}', flush=True)
        try:
            await client.delete_messages(DEST_ID, MSG_IPAD_2)
            print(f'Deleted msg {MSG_IPAD_2} (unused Mac overflow slot)', flush=True)
        except Exception as e:
            print(f'Cannot delete {MSG_IPAD_2}: {e}', flush=True)
    else:
        mac_text1 = merge_items(
            [i for i in mac_items if i[3] in ('Magic Mouse', 'Mac mini', 'MacBook Air')],
            ['Magic Mouse', 'Mac mini', 'MacBook Air'],
        )
        mac_text2 = merge_items(
            [i for i in mac_items if i[3] in ('MacBook Neo', 'MacBook Pro', 'Mac mini')],
            ['MacBook Neo', 'MacBook Pro', 'Mac mini'],
        )
        try:
            await client.edit_message(DEST_ID, MSG_MAC, mac_text1[:4096])
            print(f'Updated msg {MSG_MAC} (MacBook Air, {len(mac_text1)} chars)', flush=True)
        except Exception as e:
            print(f'Error editing Mac {MSG_MAC}: {e}', flush=True)
        try:
            await client.edit_message(DEST_ID, MSG_IPAD_2, mac_text2[:4096])
            print(f'Updated msg {MSG_IPAD_2} (MacBook Neo+Pro, {len(mac_text2)} chars)', flush=True)
        except Exception as e:
            print(f'Error editing {MSG_IPAD_2}: {e}', flush=True)

    # ======== PREVIEW ========
    print('\n=== iPad ===', flush=True)
    for l in ipad_text.split('\n')[:40]:
        print(f'  {l}', flush=True)
    print('\n=== MacBook ===', flush=True)
    for l in mac_text.split('\n')[:40]:
        print(f'  {l}', flush=True)

    await client.disconnect()
    print('\nDone!', flush=True)

if __name__ == '__main__':
    asyncio.run(main())
