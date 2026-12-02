"""Resolve TOP PRICE channel posts (message IDs change on repost)."""
from __future__ import annotations

import re

TOP_PRICE_ID = -1001880830141

_CHECKS = {
    "airpods": lambda t: (
        "airpod" in t.lower()[:500]
        or "наушник" in t.lower()[:300]
        or ("🎧" in t[:120] and "apple" in t.lower()[:400])
    ),
    "ipad": lambda t: bool(re.search(r"\bipad\b", t[:300], re.I))
    or t.lstrip().startswith("**iPad"),
    "mac": lambda t: (
        "macbook" in t.lower()[:500]
        or t.lstrip().startswith("**Mac")
        or re.match(r"\*\*Mac", t.lstrip()[:24], re.I)
    ),
    "watch": lambda t: (
        bool(
            re.search(
                r"\b(AW\s+(?:Ultra|SE|S1[012])|Apple\s*Watch)\b",
                t,
                re.I,
            )
        )
        and not re.search(r"\b(tab\s+s\d|z\s+fold|samsung|sm-[a-z]\d)\b", t[:1200], re.I)
    ),
}


async def fetch_top_section(client, section: str, *, channel_id: int = TOP_PRICE_ID, limit: int = 120):
    check = _CHECKS.get(section)
    if check is None:
        raise ValueError(f"unknown section: {section}")
    async for msg in client.iter_messages(channel_id, limit=limit):
        text = msg.text or ""
        if not text.strip():
            continue
        if check(text):
            return text, msg.id
    return "", None