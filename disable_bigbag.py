#!/usr/bin/env python3
"""Disable BIGBAG OPT (Гига Опт) from price parsing on wp-server /root/price_bot."""
from __future__ import annotations

import py_compile
import re
from pathlib import Path

ROOT = Path("/root/price_bot")

EMPTY_HELPER = '''
async def _empty_msgs():
    """No-op async iterator when BIGBAG is disabled."""
    if False:
        yield None
'''

SYNC_FILES = (
    "sync_airpods_products.py",
    "sync_ipad_products.py",
    "sync_iphone_products.py",
    "sync_mac_products.py",
    "sync_watch_products.py",
    "sync_watch11_offline.py",
    "sync_watch12_offline.py",
    "sync_watch_ultra_offline.py",
    "sync_iphone_duo_offline.py",
    "publish_iphone_duo_quiet.py",
)

GATED_FILES = (
    "merge_iphone.py",
    "merge_aw_ap.py",
    "merge_ipad_mac.py",
    "merge_dyson.py",
    "merge_iphone_older.py",
    *SYNC_FILES,
    "publish_iphone_duo_quiet.py",
)

CHANNEL_POSTS_SNIPPET = '''"""Telegram channel IDs for DeviceMe retail price posts."""

# BIGBAG OPT / Гига Опт — глобально отключён из парсинга
BIGBAG_ID = -1001561197447
USE_BIGBAG = False


async def empty_bigbag_messages():
    """Async iterator used when USE_BIGBAG is False."""
    if False:
        yield None

'''

SYNC_IMPORT = (
    "from channel_posts import USE_BIGBAG, empty_bigbag_messages as _empty_msgs\n"
)


def patch_channel_posts() -> None:
    path = ROOT / "channel_posts.py"
    text = path.read_text(encoding="utf-8")
    if "USE_BIGBAG = False" in text and "empty_bigbag_messages" in text:
        print("channel_posts.py already patched")
        return
    if text.startswith('"""Telegram channel IDs'):
        rest = text.split("\n", 1)[1] if "\n" in text else ""
        # strip old first line docstring body - find DEST_ID
        idx = text.find("DEST_ID =")
        if idx < 0:
            raise SystemExit("channel_posts: DEST_ID not found")
        path.write_text(CHANNEL_POSTS_SNIPPET + text[idx:], encoding="utf-8")
        print("OK channel_posts.py")
        return
    raise SystemExit("channel_posts: unexpected format")


def gate_sync_file(path: Path) -> None:
    t = path.read_text(encoding="utf-8")
    if "client.iter_messages(BIGBAG_ID" not in t:
        return
    if "if USE_BIGBAG else _empty_msgs()" in t:
        print(f"sync already {path.name}")
        return
    if SYNC_IMPORT.strip() not in t:
        anchor = 'sys.path.insert(0, "/root/price_bot")\n'
        if anchor not in t:
            anchor = "sys.path.insert(0, '/root/price_bot')\n"
        if anchor not in t:
            print(f"warn {path.name}: no sys.path anchor")
            return
        t = t.replace(anchor, anchor + "\n" + SYNC_IMPORT, 1)
    t = re.sub(
        r"async for msg in client\.iter_messages\((BIGBAG_ID[^)]*)\):",
        r"async for msg in (client.iter_messages(\1) if USE_BIGBAG else _empty_msgs()):",
        t,
    )
    path.write_text(t, encoding="utf-8")
    print(f"OK sync {path.name}")


def gate_file(path: Path) -> None:
    t = path.read_text(encoding="utf-8")
    if "BIGBAG_ID" not in t and "BIGBAG" not in t:
        print(f"skip {path.name}")
        return
    if "USE_BIGBAG = False" not in t:
        needle = "BIGBAG_ID = -1001561197447\n"
        if needle not in t:
            print(f"warn {path.name}: BIGBAG_ID line format differs")
            return
        insert = (
            needle
            + "USE_BIGBAG = False  # Гига Опт / BIGBAG OPT — отключён\n"
            + EMPTY_HELPER
        )
        t = t.replace(needle, insert, 1)
    elif "_empty_msgs" not in t:
        t = t.replace(
            "USE_BIGBAG = False  # Гига Опт / BIGBAG OPT — отключён\n",
            "USE_BIGBAG = False  # Гига Опт / BIGBAG OPT — отключён\n" + EMPTY_HELPER,
            1,
        )
        if "USE_BIGBAG = False  # Гига Опт отключён\n" in t:
            t = t.replace(
                "USE_BIGBAG = False  # Гига Опт отключён\n",
                "USE_BIGBAG = False  # Гига Опт / BIGBAG OPT — отключён\n"
                + EMPTY_HELPER,
                1,
            )

    def repl(m: re.Match) -> str:
        return f"(client.iter_messages({m.group(1)}) if USE_BIGBAG else _empty_msgs())"

    newt = re.sub(
        r"(?<!\()client\.iter_messages\((BIGBAG_ID(?:,\s*limit=\d+)?)\)",
        repl,
        t,
    )
    path.write_text(newt, encoding="utf-8")
    print(f"OK {path.name}")


def patch_price_bot() -> None:
    pb = ROOT / "price_bot.py"
    pbt = pb.read_text(encoding="utf-8")
    if "BIGBAG: ignored (disabled)" in pbt:
        print("price_bot.py already disabled")
        return
    old_h = '''@client.on(events.NewMessage(chats=BIGBAG_ID))
async def bigbag_handler(event):
    """BIGBAG OPT: +5%, skip catalogs handled by merge scripts."""
    text = event.message.text or ''
    if not text.strip():
        return
'''
    new_h = '''@client.on(events.NewMessage(chats=BIGBAG_ID))
async def bigbag_handler(event):
    """BIGBAG OPT / Гига Опт — отключён из парсинга."""
    log.info("BIGBAG: ignored (disabled)")
    return
    text = event.message.text or ''
    if not text.strip():
        return
'''
    if old_h not in pbt:
        print("price_bot.py: handler block not found")
        return
    pb.write_text(pbt.replace(old_h, new_h, 1), encoding="utf-8")
    print("OK price_bot.py")


def main() -> None:
    patch_channel_posts()
    patch_price_bot()
    for name in GATED_FILES:
        p = ROOT / name
        if not p.exists():
            continue
        if name in SYNC_FILES:
            gate_sync_file(p)
        else:
            gate_file(p)
    for name in ("channel_posts.py", "price_bot.py", *GATED_FILES):
        p = ROOT / name
        if not p.exists():
            continue
        py_compile.compile(str(p), doraise=True)
        print(f"syntax OK {name}")
    print("DONE — BIGBAG disabled everywhere")


if __name__ == "__main__":
    main()