"""PriceSpb (СПб) — fetch, stale detection, line parsing."""
from __future__ import annotations

import os
import re

from tg_proxy import telethon_proxy
from telethon import TelegramClient

API_ID = 30002618
API_HASH = "c51c73ce98cfa1355b19ef9c0eb6bac0"

# Session file without .session suffix (Telethon adds it).
SESSION_PATH = os.environ.get(
    "PRICESPB_SESSION",
    "/root/price_bot/openminid",
)
# @username, numeric id, or t.me/... invite; join channel with this session first.
def _parse_pricespb_peer(raw: str) -> str | int:
    peer = (raw or "PriceSpb").strip()
    if peer.lstrip("-").isdigit():
        return int(peer)
    return peer


PRICESPB_PEER = _parse_pricespb_peer(os.environ.get("PRICESPB_CHANNEL", "PriceSpb"))

STALE_TAIL_RE = re.compile(
    r"(прайс\w*\s*лист\w*\s*не\s*актуален"
    r"|прайс\w*\s*не\s*актуален"
    r"|price\s*list\s*(is\s*)?outdated"
    r"|не\s*актуален\s*$)",
    re.I,
)

# Nikita-style: "3 шт. iPhone 17 Pro 256GB — 89.500"
NIKITA_LINE_RE = re.compile(
    r"^(?P<qty>\d+)\s*шт\.?\s+(?P<body>.+?)\s*[-—–]\s*"
    r"(?P<price>\d{1,3}(?:[.\s]\d{3})+|\d{4,7})\s*₽?",
    re.I,
)

# Pricelist: "iPhone 17 Pro 256 Black 🇮🇳 89.500" or trailing price
PRICE_TAIL_RE = re.compile(
    r"(?P<body>.+?)\s+"
    r"(?P<price>\d{1,3}(?:[.\s]\d{3})+|\d{4,7})\s*₽?\s*$"
)

# PriceSpb: `18 Pro 256 black eSim-110200🇺🇸` or `Duo 256 night sky-194000`
SPB_DASH_PRICE_RE = re.compile(
    r"^(?P<body>.+?)-(?P<price>\d{4,7})\s*(?P<trail>.*)$",
    re.I,
)
SPB_SECTION_RE = re.compile(r"^\s*iPhone\s+.+$", re.I)
SPB_DECOR_RE = re.compile(r"^[━─▬\s_*🔤]+$", re.I)


def is_stale_post(text: str) -> bool:
    if not text:
        return False
    tail = "\n".join((text or "").splitlines()[-8:])
    if STALE_TAIL_RE.search(tail):
        return True
    if STALE_TAIL_RE.search(text[-400:]):
        return True
    return False


def parse_price_token(raw: str) -> int | None:
    s = raw.strip().replace(" ", "").replace(",", "")
    if "." in s:
        parts = s.split(".")
        if len(parts) == 2 and len(parts[1]) == 3:
            try:
                return int(parts[0]) * 1000 + int(parts[1])
            except ValueError:
                return None
    try:
        val = int(s)
    except ValueError:
        return None
    if 1_000 <= val <= 2_000_000:
        return val
    return None


def _normalize_spb_storage(body: str) -> str:
    t = body.strip()
    t = re.sub(r"\b(\d+)\s*[Tt]b\b", lambda m: f"{m.group(1)}TB", t)
    t = re.sub(
        r"\b(128|256|512)\b(?!\s*[GTgt])(?=\s)",
        r"\1GB",
        t,
    )
    t = re.sub(r"\bnight\s+sky\b", "Night Sky", t, flags=re.I)
    t = re.sub(r"\bnights\s+sky\b", "Night Sky", t, flags=re.I)
    t = re.sub(r"\bstar\s+white\b", "Star White", t, flags=re.I)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def _expand_spb_body(body: str, section: str) -> str:
    body = _normalize_spb_storage(body)
    if re.match(r"^duo\b", body, re.I):
        if not re.match(r"^iPhone\b", body, re.I):
            body = re.sub(r"^duo\b", "iPhone Duo", body, flags=re.I)
        return body
    if re.match(r"^iPhone\b", body, re.I):
        return body
    if section:
        sec = section.strip()
        sec_tail = re.sub(r"^iPhone\s+", "", sec, flags=re.I).strip()
        if body.lower().startswith(sec_tail.lower()):
            return f"iPhone {body}"
        if re.match(r"^\d", body):
            return f"iPhone {body}"
        return f"{sec} {body}".replace("  ", " ").strip()
    if re.match(r"^\d", body):
        return f"iPhone {body}"
    return body


def _parse_spb_dash_line(line: str) -> tuple[str, int, str] | None:
    """Return (body, wholesale price, full context for SIM) or None."""
    if "⛔️" in line or "❌" in line:
        return None
    if re.search(r"-\s*$", line):
        return None
    m = SPB_DASH_PRICE_RE.match(line)
    if not m:
        return None
    price = parse_price_token(m.group("price"))
    if price is None:
        return None
    body = m.group("body").strip().rstrip(" -—")
    trail = (m.group("trail") or "").strip()
    ctx = f"{body} {trail}".strip()
    return body, price, ctx


def parse_pricespb_pricelist(text: str) -> list[dict]:
    """Return rows: qty, body, price, source_line (for sync_nikita classify)."""
    rows: list[dict] = []
    section = ""
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("@"):
            continue
        low = line.lower()
        if "для заказа" in low or low.startswith("от "):
            continue
        if SPB_DECOR_RE.match(line):
            continue

        if SPB_SECTION_RE.match(line):
            section = line.strip()
            continue

        dash = _parse_spb_dash_line(line)
        if dash:
            body_raw, price, ctx = dash
            body = _expand_spb_body(body_raw, section)
            if not re.search(
                r"\b(iphone|airpods|ipad|macbook|duo|apple\s*watch|mac\b)\b",
                body,
                re.I,
            ):
                continue
            rows.append(
                {
                    "qty": 1,
                    "body": body,
                    "price": price,
                    "source_line": line,
                    "sim_ctx": ctx,
                }
            )
            continue

        m = NIKITA_LINE_RE.match(line)
        if m:
            price = parse_price_token(m.group("price"))
            if price is None:
                continue
            body = _expand_spb_body(m.group("body").strip(), section)
            rows.append(
                {
                    "qty": int(m.group("qty")),
                    "body": body,
                    "price": price,
                    "source_line": line,
                    "sim_ctx": line,
                }
            )
            continue

        m2 = PRICE_TAIL_RE.match(line)
        if not m2:
            continue
        body = _expand_spb_body(m2.group("body").strip(), section)
        if not re.search(
            r"\b(iphone|airpods|ipad|macbook|duo|mac\b|watch|aw\b)\b",
            body,
            re.I,
        ):
            continue
        price = parse_price_token(m2.group("price"))
        if price is None:
            continue
        rows.append(
            {
                "qty": 1,
                "body": body,
                "price": price,
                "source_line": line,
                "sim_ctx": line,
            }
        )
    return rows


async def fetch_latest_pricespb_post() -> tuple[str | None, bool]:
    """
    Returns (text, stale). On access error returns (None, False) — caller treats as skip.
    """
    os.environ.setdefault("TG_PROXY", "socks5://127.0.0.1:9050")
    client = TelegramClient(SESSION_PATH, API_ID, API_HASH, proxy=telethon_proxy())
    await client.connect()
    try:
        if not await client.is_user_authorized():
            return None, False
        try:
            entity = await client.get_entity(PRICESPB_PEER)
        except Exception:
            return None, False

        apple_re = re.compile(
            r"\b(iphone|airpods|ipad|macbook|duo\b|apple\s*watch)\b",
            re.I,
        )
        fallback: tuple[str, bool] | None = None
        async for msg in client.iter_messages(entity, limit=40):
            text = (msg.message or "").strip()
            if len(text) < 200:
                continue
            if not apple_re.search(text):
                continue
            stale = is_stale_post(text)
            if re.search(r"\biPhone\b", text):
                return text, stale
            if fallback is None:
                fallback = (text, stale)
        if fallback:
            return fallback
        return None, False
    finally:
        await client.disconnect()


async def fetch_pricespb_ipad_source() -> tuple[str | None, bool]:
    """Latest PriceSpb message that yields iPad rows (may differ from iPhone pricelist)."""
    os.environ.setdefault("TG_PROXY", "socks5://127.0.0.1:9050")
    client = TelegramClient(SESSION_PATH, API_ID, API_HASH, proxy=telethon_proxy())
    await client.connect()
    try:
        if not await client.is_user_authorized():
            return None, False
        try:
            entity = await client.get_entity(PRICESPB_PEER)
        except Exception:
            return None, False

        best_text: str | None = None
        best_count = 0
        stale = False
        async for msg in client.iter_messages(entity, limit=50):
            text = (msg.message or "").strip()
            if len(text) < 80:
                continue
            if not re.search(r"\bipad\b", text, re.I):
                continue
            stale = is_stale_post(text)
            rows = [
                r
                for r in parse_pricespb_pricelist(text)
                if re.search(r"\bipad\b", r.get("body") or "", re.I)
            ]
            if len(rows) > best_count:
                best_count = len(rows)
                best_text = text
            if best_count and not stale:
                break
        if not best_text or best_count == 0:
            return None, False
        return best_text, stale
    finally:
        await client.disconnect()