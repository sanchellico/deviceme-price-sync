"""
Merge Dyson prices from AMT (+ optional BIGBAG) into channel post 62.
"""
import asyncio
import re
import math
import sys

sys.path.insert(0, '/root/price_bot')
from telethon import TelegramClient
from tg_client import make_client
from channel_posts import DEST_ID, MSG_DYSON

API_ID = 30002618
API_HASH = 'c51c73ce98cfa1355b19ef9c0eb6bac0'
AMT_ID = -1002495379884
BIGBAG_ID = -1001561197447
USE_BIGBAG = False  # Гига Опт / BIGBAG OPT — отключён

async def _empty_msgs():
    """No-op async iterator when BIGBAG is disabled."""
    if False:
        yield None

client = make_client('/root/price_bot/price_updater_session', API_ID, API_HASH)


def ru100(p):
    return math.ceil(p / 100) * 100


def mkup(price, pct, min_add=0):
    return ru100(int(price + max(price * pct, min_add)))


def normalize(text):
    t = text.lower().strip().replace('**', '')
    t = re.sub(r'\s+', ' ', t)
    t = re.sub(r'[\U0001F1E0-\U0001F1FF]+', '', t)
    t = re.sub(r'[-–]\s*[\d.]+\s*$', '', t)
    t = re.sub(r'\d+\.\d{3}\s*$', '', t)
    t = re.sub(r'\s+', ' ', t).strip()
    return t


def clean(text):
    t = text.strip().replace('🆕', '').replace('🧹', '').replace('🛁', '')
    t = re.sub(r'\s+', ' ', t).strip()
    if not t.lower().startswith('dyson'):
        t = f'Dyson {t}'
    return t


def parse_dyson_amt(text):
    """Parse all lines from the AMT Dyson section."""
    items = []
    in_sec = False
    for line in text.split('\n'):
        s = line.strip()
        if not s:
            continue
        low = s.lower()
        if re.match(r'^[🛁🧹]', s) and 'dyson' in low:
            in_sec = True
            if re.search(r'[-–]\s*[\d.]+', s):
                pass  # product line with emoji prefix
            else:
                continue
        elif re.match(r'^dyson\s*$', low, re.IGNORECASE):
            in_sec = True
            continue
        elif re.match(r'^[📱🎧💻🖥⌚]', s) and 'dyson' not in low:
            in_sec = False
            continue
        if not in_sec:
            continue
        if 'dyson' not in low:
            continue

        s = re.sub(r'^[🛁🧹]\s*', '', s)
        m = re.search(r'[-–]\s*([\d.]+)\s*$', s)
        if not m:
            m = re.search(r'([\d.]+)\s*$', s)
        if not m:
            continue
        try:
            price = int(m.group(1).replace('.', ''))
        except ValueError:
            continue
        if price < 3000:
            continue
        model = s[: m.start()].rstrip('- –').strip()
        new_p = mkup(price, 0.05, 1600)
        fmt = f'{new_p:,}'.replace(',', '.')
        disp = clean(f'{model} {fmt} ₽')
        if disp:
            items.append((disp, normalize(model), new_p))
    return items


def parse_dyson_bb(text):
    items = []
    in_sec = False
    for line in text.split('\n'):
        s = line.strip().replace('**', '')
        if not s:
            continue
        if s.lower() == 'dyson' or s.lower().startswith('dyson'):
            in_sec = True
        if re.match(r'^(Apple Watch|iPhone|iPad|Mac|AirPods)', s, re.IGNORECASE):
            in_sec = False
        if not in_sec:
            continue
        m = re.search(r'([\d.]+)\s*$', s)
        if not m:
            continue
        try:
            price = int(m.group(1).replace('.', ''))
        except ValueError:
            continue
        if price < 3000:
            continue
        model = s[: m.start()].strip()
        if 'dyson' not in model.lower():
            model = f'Dyson {model}'
        new_p = mkup(price, 0.05)
        fmt = f'{new_p:,}'.replace(',', '.')
        disp = clean(f'{model} {fmt} ₽')
        if disp:
            items.append((disp, normalize(model), new_p))
    return items


def dyson_group(name):
    nl = name.lower()
    if 'airwrap' in nl or 'hs0' in nl:
        return 'Airwrap'
    if 'supersonic' in nl or re.search(r'\bhd\d', nl):
        return 'Supersonic'
    if 'airstrait' in nl or 'ht01' in nl:
        return 'Airstrait'
    if 'vac' in nl or re.search(r'\bv\d+', nl) or 'cyclone' in nl or 'pencil' in nl:
        return 'Пылесосы'
    return 'Dyson'


def merge_dyson(items):
    seen = {}
    for disp, key, price in items:
        if key not in seen or price < seen[key][1]:
            seen[key] = (disp, price)

    groups = {}
    for disp, price in sorted(seen.values(), key=lambda x: x[1]):
        groups.setdefault(dyson_group(disp), []).append((disp, price))

    order = ['Airwrap', 'Supersonic', 'Airstrait', 'Пылесосы', 'Dyson']
    lines = ['Dyson', '▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬']
    for group in order:
        if group not in groups:
            continue
        if group != 'Dyson':
            lines.append(group)
        for disp, _ in groups[group]:
            lines.append(disp)
        lines.append('')
    return '\n'.join(lines).strip()


async def main():
    await client.connect()
    print('Connected', flush=True)

    amt_text = ''
    async for msg in client.iter_messages(AMT_ID, limit=120):
        txt = msg.text or ''
        if 'dyson' in txt.lower() and ('🛁' in txt or 'DYSON' in txt or txt.strip().lower().startswith('dyson')):
            amt_text = txt
            print(f'AMT Dyson: msg {msg.id}', flush=True)
            break

    bb_text = ''
    async for msg in (client.iter_messages(BIGBAG_ID, limit=40) if USE_BIGBAG else _empty_msgs()):
        txt = msg.text or ''
        if 'Dyson' in txt and not bb_text:
            bb_text = txt
            print(f'BIGBAG Dyson: msg {msg.id}', flush=True)

    items = []
    amt = parse_dyson_amt(amt_text)
    items.extend(amt)
    print(f'  AMT: {len(amt)} items', flush=True)
    bb = parse_dyson_bb(bb_text)
    items.extend(bb)
    print(f'  BB: {len(bb)} items', flush=True)

    text = merge_dyson(items)
    print(f'  Merged: {len(text)} chars, {text.count(chr(10))} lines', flush=True)
    if len(text) > 4096:
        text = text[:4090] + '...'
        print('  WARNING: truncated to 4096', flush=True)

    try:
        await client.edit_message(DEST_ID, MSG_DYSON, text)
        print(f'Updated msg {MSG_DYSON} (Dyson)', flush=True)
    except Exception as e:
        print(f'Error Dyson {MSG_DYSON}: {e}', flush=True)

    for line in text.split('\n')[:25]:
        print(f'  {line}', flush=True)

    await client.disconnect()
    print('\nDone!', flush=True)


if __name__ == '__main__':
    asyncio.run(main())