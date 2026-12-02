#!/usr/bin/env python3
"""Б/у iPhone для витрины АйДаСервис — активные лоты продавца из БД avito-bot."""
from __future__ import annotations

import argparse
import html
import json
import re
import sys


def _strip_html(text: str) -> str:
    t = html.unescape(text or "")
    t = re.sub(r"<[^>]+>", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def _format_price(value: int) -> str:
    return f"{value:,}".replace(",", ".")


def _grade_from_description(description: str) -> str | None:
    plain = _strip_html(description)
    low = plain.lower()
    m = re.search(r"\(\s*([345])\s*([-–])?\s*\)", plain)
    if m:
        return f" ({m.group(1)}-)" if m.group(2) else f" ({m.group(1)})"
    if re.search(r"отличн\w*\s+состояни", low):
        return " (5)"
    if re.search(r"очень\s+хорош", low):
        return " (5-)"
    if re.search(r"идеальн\w*\s+состояни|близк\w*\s+к\s+идеал", low):
        return " (5)"
    if re.search(r"хорош\w*\s+состояни|в\s+хорошем\s+состояни", low):
        return " (4)"
    if re.search(r"прекрасн\w*\s+состояни", low):
        return " (5-)"
    if re.search(r"удовлетворительн", low):
        return " (3)"
    return None


def _grade_from_avito_condition(condition: str) -> str:
    c = (condition or "").strip().lower()
    if not c:
        return ""
    if "отлич" in c:
        return " (5)"
    if "хорош" in c:
        return " (4)"
    if "удовлетвор" in c:
        return " (3)"
    if "требует" in c or "плох" in c:
        return " (2)"
    return ""


def format_showcase_line(*, title: str, price_rub: int, condition: str, description: str) -> str:
    name = (title or "").strip()
    grade = _grade_from_description(description) or _grade_from_avito_condition(condition)
    return f"• {name} - {_format_price(int(price_rub))}₽{grade}"


async def fetch_used_iphone_lines(*, total: int = 10) -> list[str]:
    from sqlalchemy import select

    from app.core.database import async_session_maker
    from app.models import Item
    from app.services.faq_rules import is_phone_listing

    async with async_session_maker() as session:
        result = await session.execute(
            select(Item)
            .where(Item.is_active == 1)
            .order_by(Item.avito_item_id.desc())
        )
        rows = result.scalars().all()

    phones = [
        it
        for it in rows
        if is_phone_listing(it.category or "", it.title or "")
        and (it.price_rub or 0) > 0
    ]
    lines: list[str] = []
    for it in phones[:total]:
        lines.append(
            format_showcase_line(
                title=it.title or "",
                price_rub=int(it.price_rub),
                condition=it.condition or "",
                description=it.description or "",
            )
        )
    return lines


async def _main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true", help="Print JSON array of showcase lines")
    ap.add_argument(
        "--first",
        type=int,
        default=5,
        help="How many top Avito phone listings to export (default 5)",
    )
    args = ap.parse_args()

    lines = await fetch_used_iphone_lines(total=max(args.first, 1))
    if len(lines) < args.first:
        raise RuntimeError(
            f"need at least {args.first} Avito phone listings, got {len(lines)}"
        )
    block = lines[: args.first]
    if args.json:
        print(json.dumps(block, ensure_ascii=False))
    else:
        for line in block:
            print(line)
    return 0


if __name__ == "__main__":
    import asyncio

    raise SystemExit(asyncio.run(_main()))