"""
Merge AirPods and Apple Watch data from 3 channels.
"""
import asyncio, re, math, sys
sys.path.insert(0, '/root/price_bot')
from telethon import TelegramClient
from tg_client import make_client
from channel_posts import (
    DEST_ID, MSG_WATCH_MAIN,
)
from top_price_sections import fetch_top_section
AMT_ID = -1002495379884
TOP_PRICE_ID = -1001880830141
BIGBAG_ID = -1001561197447
USE_BIGBAG = False  # Гига Опт / BIGBAG OPT — отключён

async def _empty_msgs():
    """No-op async iterator when BIGBAG is disabled."""
    if False:
        yield None

API_ID = 30002618
API_HASH = 'c51c73ce98cfa1355b19ef9c0eb6bac0'

client = make_client('/root/price_bot/price_updater_session', API_ID, API_HASH)

def ru100(p): return math.ceil(p / 100) * 100
def mkup(price, pct, min_add=0): return ru100(int(price + max(price * pct, min_add)))

def normalize(text):
    t = text.lower().strip().replace('**', '')
    t = re.sub(r'\s+', ' ', t)
    t = re.sub(r'\(?\s*20\d{2}\s*\)?', '', t)
    t = t.replace('\U0001f195', '')
    t = re.sub(r'[\U0001F1E0-\U0001F1FF]+', '', t)
    t = re.sub(r'[-–]\s*[\d.]+\s*$', '', t)
    t = re.sub(r'\b\d{4,6}\b\s*$', '', t)
    t = re.sub(r'\d+\.\d{3}\s*$', '', t)
    t = t.replace('type c', 'usb-c').replace('type-c', 'usb-c')
    t = re.sub(r'\bsb\b', 'sport band', t)
    t = re.sub(r'\blb\b', 'sport loop', t)
    t = re.sub(r'\btml\b', 'titanium milanese loop', t)
    t = re.sub(r'\bal\b', 'aluminium', t)
    t = re.sub(r'\bti\b', 'titanium', t)
    t = re.sub(r'\bmil lp\b', 'milanese loop', t)
    t = re.sub(r'\ba/l\b', 'alpine loop', t)
    # Normalize Ultra: U2 -> ultra 2, U3 -> ultra 3
    t = re.sub(r'\bu1\b', 'ultra 1', t)
    t = re.sub(r'\bu2\b', 'ultra 2', t)
    t = re.sub(r'\bu3\b', 'ultra 3', t)
    t = re.sub(r'\bu4\b', 'ultra 4', t)
    t = re.sub(r'от\s*\d+\s*шт.*', '', t)
    t = re.sub(r'\(?распак\)?', '', t, flags=re.IGNORECASE)
    t = re.sub(r'\s+', ' ', t).strip()
    return t

def clean(text):
    t = text.strip()
    t = t.replace('🆕', '')
    if re.match(r'^от\s*\d+', t, re.IGNORECASE):
        return None
    # Normalize U1/U2/U3 -> Ultra 1/2/3 in display
    t = re.sub(r'\bU1\b', 'Ultra 1', t)
    t = re.sub(r'\bU2\b', 'Ultra 2', t)
    t = re.sub(r'\bU3\b', 'Ultra 3', t)
    t = re.sub(r'\bU4\b', 'Ultra 4', t)
    t = re.sub(r'\b(black|white|blue|pink|red|green|midnight|starlight|orange|purple|silver|gold|slate|natural|rose|jet|graphite|desert|plum|charcoal)\b',
               lambda m: m.group(1).capitalize(), t, flags=re.IGNORECASE)
    t = re.sub(r'\s+', ' ', t).strip()
    return t

_NON_APPLE_AUDIO_RE = re.compile(
    r"\b("
    r"oneplus|marshall|sony|harman|jbl|garmin|beats|"
    r"buds\s*(?:core|3|4|pro|fe|ace)?|samsung|sm-r\d|"
    r"портативн|акустик|headphone|xm\d|major\s*\d|"
    r"onyx\s*studio|go\s*\+\s*play"
    r")\b",
    re.I,
)


def is_apple_airpods_model(model: str) -> bool:
    """Only Apple AirPods / AirPods Max — no Marshall, Buds, Sony, etc."""
    if not model or not model.strip():
        return False
    s = model.strip().replace('**', '').replace('`', '')
    if _NON_APPLE_AUDIO_RE.search(s):
        return False
    return bool(re.search(r"\bairpods\b", s, re.I))


def _airpods_variant_tag(low: str) -> str:
    if re.search(r"\bwireless\b", low):
        return "wireless"
    if re.search(r"\banc\b", low) and "airpods max" not in low:
        return "anc"
    return "base"


def airpods_merge_key(model: str) -> str:
    """Dedup key: same SKU + variant (ANC / Wireless) → one row, min price."""
    t = normalize(model.replace("`", "").strip())
    if "airpods" not in t:
        return t
    tag = _airpods_variant_tag(t)
    base = re.sub(r"\bwireless\b", " ", t, flags=re.I)
    base = re.sub(r"\banc\b", " ", base, flags=re.I)
    base = re.sub(r"\busb-?c\b", " ", base, flags=re.I)
    base = re.sub(r"\s+", " ", base).strip()
    return f"{base}|{tag}"


def sanitize_airpods_display(disp: str) -> str:
    d = disp.replace('`', '').replace('**', '').strip()
    d = re.sub(r'[\U0001F1E0-\U0001F1FF]+', lambda m: ' ' + m.group(0), d)
    d = re.sub(r'\s+', ' ', d).strip()
    return d

# ============ AIRPODS ============

def parse_airpods_bb(text):
    items = []
    lines = text.split('\n')
    in_sec = False
    for line in lines:
        s = line.strip().replace('**', '')
        if not s: continue
        if s.lower().startswith('airpods') or 'airpods' in s.lower()[:15]:
            in_sec = True
        # Stop at non-AirPods section
        if re.match(r'^(Apple Watch|iPhone|iPad|Mac)', s, re.IGNORECASE):
            in_sec = False
        if not in_sec: continue
        m = re.search(r'([\d.]+)\s*$', s)
        if not m: continue
        p = m.group(1).replace('.','')
        try: price = int(p)
        except: continue
        if price < 3000: continue
        model = s[:m.start()].strip()
        if not is_apple_airpods_model(model):
            continue
        new_p = mkup(price, 0.05)
        fmt = f'{new_p:,}'.replace(',','.')
        disp = clean(f'{model} {fmt}')
        if disp:
            items.append((disp, airpods_merge_key(model), new_p))
    return items

def parse_airpods_tp(text):
    items = []
    lines = text.split('\n')
    in_sec = False
    for line in lines:
        s = line.strip().replace('**', '').replace('`', '')
        if not s: continue
        if '🎧🎧🎧' in s:
            in_sec = True; continue
        if s.startswith('➖') and 'Samsung' in s:
            in_sec = False; continue
        if s.startswith('➖') and '🎧' not in s:
            in_sec = False; continue
        if in_sec and _NON_APPLE_AUDIO_RE.search(s) and not re.search(
            r"\bairpods\b", s, re.I
        ):
            continue
        if not in_sec: continue
        # Skip bulk prices
        if s.lower().startswith('от '):
            continue
        nums = list(re.finditer(r'\b(\d{4,6})\b', s))
        if not nums: continue
        last = nums[-1]
        try: price = int(last.group(1))
        except: continue
        if price < 3000: continue
        model = s[:last.start()].strip()
        if not is_apple_airpods_model(model):
            continue
        new_p = mkup(price, 0.06, 3000)
        fmt = f'{new_p:,}'.replace(',','.')
        disp = clean(f'{model} {fmt}')
        if disp:
            items.append((disp, airpods_merge_key(model), new_p))
    return items

def parse_airpods_amt(text):
    items = []
    lines = text.split('\n')
    in_sec = False
    for line in lines:
        s = line.strip()
        if not s: continue
        if '🎧' in s and 'airpods' in s.lower():
            in_sec = True; continue
        if s.startswith('📍'):
            continue  # AirTag
        if re.match(r'^[📱⌚💻🖥]', s) and 'airpods' not in s.lower():
            in_sec = False; continue
        if not in_sec: continue
        m = re.search(r'[-–]\s*([\d.]+)\s*$', s)
        if not m: continue
        p = m.group(1).replace('.','')
        try: price = int(p)
        except: continue
        if price < 3000: continue
        model = s[:m.start()].rstrip('- –').strip()
        if not is_apple_airpods_model(model):
            continue
        new_p = mkup(price, 0.06, 3000)
        fmt = f'{new_p:,}'.replace(',','.')
        disp = clean(f'{model} {fmt}')
        if disp:
            items.append((disp, airpods_merge_key(model), new_p))
    return items

# ============ APPLE WATCH ============

def is_apple_watch_line(s: str) -> bool:
    """Reject Samsung Tab S12+ and other non–Apple Watch lines."""
    if not (s or "").strip():
        return False
    dl = s.lower().replace("**", "")
    if re.search(r"\b(tab\s+s|samsung|galaxy|z\s+fold|sm-[xgr]\d)", dl):
        return False
    if re.search(r"\bultra\b", dl) and not re.search(r"\b(aw|apple\s*watch)\b", dl):
        return False
    return bool(
        re.search(
            r"\b(aw\s|apple\s*watch|ultra\s*[1234]?|s[89]\s|s1[012]\s|se\s*[23]|se2|se3)\b",
            dl,
            re.I,
        )
    )


def parse_watch_bb(text):
    items = []
    lines = text.split('\n')
    in_sec = False
    for line in lines:
        s = line.strip().replace('**', '')
        if not s: continue
        if 'apple watch' in s.lower() or s.lower().startswith('se2') or s.lower().startswith('se3'):
            in_sec = True
        if re.match(r'^(AirPods|iPhone|iPad|Mac)', s, re.IGNORECASE):
            in_sec = False
        if not in_sec: continue
        m = re.search(r'([\d.]+)\s*$', s)
        if not m: continue
        p = m.group(1).replace('.','')
        try: price = int(p)
        except: continue
        if price < 5000: continue
        model = s[:m.start()].strip()
        if not is_apple_watch_line(model):
            continue
        new_p = mkup(price, 0.05, 1600)
        fmt = f'{new_p:,}'.replace(',','.')
        disp = clean(f'{model} {fmt}')
        if disp:
            items.append((disp, normalize(model), new_p))
    return items

def parse_watch_tp(text):
    items = []
    lines = text.split('\n')
    in_sec = False
    modern = '➖' not in (text or '') and re.search(r'\bAW\s+', text or '', re.I)
    if modern:
        in_sec = True
    for line in lines:
        s = line.strip().replace('**','').strip('`')
        if not s: continue
        if re.search(r'(apple\s*watch|⌚|часы)', s, re.I) and not re.search(r'\d{4,6}', s):
            in_sec = True
            continue
        if 'Apple Watch' in s and s.startswith('➖'):
            in_sec = True; continue
        if s.startswith('➖') and 'Watch' not in s and 'SE' not in s and 'Ultra' not in s and 'S8' not in s and 'S10' not in s and 'S11' not in s and 'AW' not in s:
            in_sec = False; continue
        if s.startswith('➖'):
            continue  # sub-section header like ➖➖➖➖SE 3 2025
        if not in_sec:
            if not re.search(r'\b(aw|apple\s*watch|ultra|s1[012]|se\s*\d)\b', s, re.I):
                continue
        if re.search(r'\b(tab\s+s\d|z\s+fold|samsung|galaxy|sm-[a-z]\d+)\b', s, re.I):
            continue
        if re.search(r'\bultra\b', s, re.I) and not re.search(r'\b(aw|apple\s*watch)\b', s, re.I):
            continue
        nums = list(re.finditer(r'\b(\d{4,6})\b', s))
        if not nums: continue
        last = nums[-1]
        try: price = int(last.group(1))
        except: continue
        if price < 5000: continue
        model = s[:last.start()].strip()
        if not is_apple_watch_line(model):
            continue
        new_p = mkup(price, 0.05, 1600)
        fmt = f'{new_p:,}'.replace(',','.')
        disp = clean(f'{model} {fmt}')
        if disp:
            items.append((disp, normalize(model), new_p))
    return items

def parse_watch_amt(text):
    items = []
    lines = text.split('\n')
    in_sec = False
    for line in lines:
        s = line.strip()
        if not s: continue
        if '⌚' in s and ('watch' in s.lower() or 'aw' in s.lower()):
            in_sec = True; continue
        if re.match(r'^[📱🎧💻🖥]', s):
            in_sec = False; continue
        if not in_sec: continue
        m = re.search(r'[-–]\s*([\d.]+)\s*$', s)
        if not m: continue
        p = m.group(1).replace('.','')
        try: price = int(p)
        except: continue
        if price < 5000: continue
        model = s[:m.start()].rstrip('- –').strip()
        if not is_apple_watch_line(model):
            continue
        new_p = mkup(price, 0.05, 1600)
        fmt = f'{new_p:,}'.replace(',','.')
        disp = clean(f'{model} {fmt}')
        if disp:
            items.append((disp, normalize(model), new_p))
    return items

# ============ MERGE ============

def _airpods_name_from_disp(disp: str) -> str:
    m = re.search(r"\s(\d{1,3}(?:\.\d{3})+|\d{4,6})\s*$", disp)
    return disp[: m.start()].strip() if m else disp


def merge_airpods(items):
    seen = {}
    for d, k, p in items:
        disp = sanitize_airpods_display(d)
        if not is_apple_airpods_model(_airpods_name_from_disp(disp)):
            continue
        if k not in seen or p < seen[k][1]:
            seen[k] = (disp, p)
    sorted_items = sorted(seen.values(), key=lambda x: x[1])

    groups = {}
    for d, p in sorted_items:
        dl = d.lower()
        if 'max' in dl:
            g = 'AirPods Max'
        else:
            g = 'AirPods'
        groups.setdefault(g, []).append((d, p))

    order = ['AirPods', 'AirPods Max']
    lines = []
    for gn in order:
        if gn not in groups:
            continue
        lines.append(f'**{gn}**')
        lines.append('▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬')
        for d, _p in groups[gn]:
            lines.append(f'**{d}**')
        lines.append('')
    return '\n'.join(lines)

def merge_watch(items):
    """Returns a list of per-group text blocks (not a single joined string),
    so callers can pack them into multiple Telegram messages without ever
    splitting a group/model list in half."""
    seen = {}
    for d, k, p in items:
        if not is_apple_watch_line(d):
            continue
        if k not in seen or p < seen[k][1]:
            seen[k] = (d, p)
    sorted_items = sorted(seen.values(), key=lambda x: x[1])
    
    groups = {}
    for d, p in sorted_items:
        dl = d.lower()
        if 'se2' in dl or 'se 2' in dl:
            g = 'Apple Watch SE 2'
        elif 'se3' in dl or 'se 3' in dl or 'se 40' in dl or 'se 44' in dl:
            g = 'Apple Watch SE 3 (2025)'
        elif 's8 ' in dl:
            g = 'Apple Watch S8'
        elif 's9 ' in dl:
            g = 'Apple Watch S9'
        elif 's10 ' in dl:
            g = 'Apple Watch S10'
        elif 's11 ' in dl:
            g = 'Apple Watch S11'
        elif 's12 ' in dl:
            g = 'Apple Watch S12'
        elif 'ultra 4' in dl:
            g = 'Apple Watch Ultra 4'
        elif 'ultra 3' in dl:
            g = 'Apple Watch Ultra 3'
        elif 'ultra 2' in dl:
            g = 'Apple Watch Ultra 2'
        elif 'ultra 1' in dl or 'ultra' in dl:
            g = 'Apple Watch Ultra'
        else:
            g = 'Apple Watch'
        groups.setdefault(g, []).append((d, p))
    
    order = ['Apple Watch SE 2', 'Apple Watch SE 3 (2025)', 'Apple Watch S8',
             'Apple Watch S9', 'Apple Watch S10', 'Apple Watch S11',
             'Apple Watch S12',
             'Apple Watch Ultra', 'Apple Watch Ultra 2', 'Apple Watch Ultra 3',
             'Apple Watch Ultra 4',
             'Apple Watch']
    blocks = []
    for gn in order:
        if gn not in groups: continue
        lines = [f'**{gn}**', '▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬']
        for d, p in groups[gn]:
            lines.append(f'**{d}**')
        blocks.append('\n'.join(lines))
    return blocks


def split_watch_blocks(blocks):
    """Split at Ultra model groups — part 2 is posted right after part 1 (msg 56)."""
    main_blocks = []
    ultra_blocks = []
    for block in blocks:
        if block.startswith('**Apple Watch Ultra'):
            ultra_blocks.append(block)
        else:
            main_blocks.append(block)
    return main_blocks, ultra_blocks


async def fetch_top_price_airpods(client) -> str:
    """TOP PRICE наушники-пост (id меняется)."""
    for msg_id in (1396, 1157):
        m = await client.get_messages(TOP_PRICE_ID, ids=msg_id)
        if m and (m.text or "").strip():
            return m.text or ""
    async for msg in client.iter_messages(TOP_PRICE_ID, limit=60):
        txt = msg.text or ""
        if "🎧🎧🎧" in txt and re.search(r"airpods", txt, re.I):
            return txt
        head = txt[:120]
        if "Наушники" in head and re.search(r"airpods", txt, re.I):
            return txt
    return ""


async def fetch_merged_airpods(client):
    """Build merged AirPods text for dedicated post 61."""
    bb_ap = ''
    async for msg in (client.iter_messages(BIGBAG_ID, limit=30) if USE_BIGBAG else _empty_msgs()):
        txt = msg.text or ''
        if 'AirPods' in txt and not bb_ap:
            bb_ap = txt

    tp_ap = await fetch_top_price_airpods(client)

    amt_ap = ''
    async for msg in client.iter_messages(AMT_ID, limit=100):
        txt = msg.text or ''
        if '🎧' in txt and 'airpods' in txt.lower() and not amt_ap:
            amt_ap = txt

    ap_items = []
    ap_items.extend(parse_airpods_bb(bb_ap))
    ap_items.extend(parse_airpods_tp(tp_ap))
    ap_items.extend(parse_airpods_amt(amt_ap))
    text_ap = merge_airpods(ap_items)
    if len(text_ap) > 4096:
        text_ap = text_ap[:4090] + '...'
    return text_ap


async def fetch_top_price_watch(client) -> str:
    text, _mid = await fetch_top_section(client, "watch", limit=500)
    return text or ""


async def fetch_merged_watch_ultra(client):
    """Build Apple Watch Ultra section (combined with Mac on post 56)."""
    bb_aw = ''
    async for msg in (client.iter_messages(BIGBAG_ID, limit=30) if USE_BIGBAG else _empty_msgs()):
        txt = msg.text or ''
        if 'Apple Watch' in txt and not bb_aw:
            bb_aw = txt

    tp_aw = await fetch_top_price_watch(client)

    amt_aw = ''
    async for msg in client.iter_messages(AMT_ID, limit=100):
        txt = msg.text or ''
        if '⌚' in txt and 'apple watch' in txt.lower() and not amt_aw:
            amt_aw = txt

    aw_items = []
    aw_items.extend(parse_watch_bb(bb_aw))
    aw_items.extend(parse_watch_tp(tp_aw))
    aw_items.extend(parse_watch_amt(amt_aw))
    _, ultra_blocks = split_watch_blocks(merge_watch(aw_items))
    return '\n\n'.join(ultra_blocks) if ultra_blocks else ''


# ============ MAIN ============

async def main():
    await client.connect()
    print('Connected', flush=True)

    # Fetch sources
    bb_ap = bb_aw = ''
    async for msg in (client.iter_messages(BIGBAG_ID, limit=30) if USE_BIGBAG else _empty_msgs()):
        txt = (msg.text or '')
        if 'AirPods' in txt and not bb_ap:
            bb_ap = txt; print(f'BB AirPods: msg {msg.id}', flush=True)
        if 'Apple Watch' in txt and not bb_aw:
            bb_aw = txt; print(f'BB Watch: msg {msg.id}', flush=True)

    tp_ap = await fetch_top_price_airpods(client)
    print(f'TP AirPods: {len(tp_ap)} chars, TP Watch: msg 1161', flush=True)

    amt_ap = amt_aw = ''
    async for msg in client.iter_messages(AMT_ID, limit=100):
        txt = (msg.text or '')
        if '🎧' in txt and 'airpods' in txt.lower() and not amt_ap:
            amt_ap = txt; print(f'AMT AirPods: msg {msg.id}', flush=True)
        if '⌚' in txt and 'apple watch' in txt.lower() and not amt_aw:
            amt_aw = txt; print(f'AMT Watch: msg {msg.id}', flush=True)
        if amt_aw: break

    # Watch
    print('\n--- Apple Watch ---', flush=True)
    aw_items = []
    tp_aw = await fetch_top_price_watch(client)
    bb = parse_watch_bb(bb_aw); aw_items.extend(bb)
    print(f'  BB: {len(bb)}', flush=True)
    tp = parse_watch_tp(tp_aw); aw_items.extend(tp)
    print(f'  TP: {len(tp)}', flush=True)
    amt = parse_watch_amt(amt_aw); aw_items.extend(amt)
    print(f'  AMT: {len(amt)}', flush=True)
    aw_blocks = merge_watch(aw_items)
    main_blocks, ultra_blocks = split_watch_blocks(aw_blocks)
    text_watch_main = '\n\n'.join(main_blocks)
    text_watch_ultra = '\n\n'.join(ultra_blocks) if ultra_blocks else ''
    print(f'  Main: {len(text_watch_main)} chars, Ultra: {len(text_watch_ultra)} chars', flush=True)
    if len(text_watch_main) > 4096:
        print(f'  WARNING: Watch main exceeds 4096 ({len(text_watch_main)})', flush=True)
    if len(text_watch_ultra) > 4096:
        print(f'  WARNING: Watch Ultra exceeds 4096 ({len(text_watch_ultra)})', flush=True)

    try:
        await client.edit_message(DEST_ID, MSG_WATCH_MAIN, text_watch_main[:4096])
        print(f'Updated msg {MSG_WATCH_MAIN} (Watch main)', flush=True)
    except Exception as e:
        print(f'Error Watch main {MSG_WATCH_MAIN}: {e}', flush=True)

    print(f'  Ultra ({len(text_watch_ultra)} chars) -> posted via merge_ipad_mac on msg 56', flush=True)

    # Preview
    for l in text_watch_main.split('\n')[:25]:
        print(f'  {l}', flush=True)
    if text_watch_ultra:
        print('\n=== Watch Ultra (first 25 lines) ===', flush=True)
        for l in text_watch_ultra.split('\n')[:25]:
            print(f'  {l}', flush=True)

    await client.disconnect()
    print('\nDone!', flush=True)

if __name__ == '__main__':
    asyncio.run(main())
