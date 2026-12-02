#!/usr/bin/env python3
"""Sync канал ProService → DeviceMe.pro, раздел «дисплейный модуль».

- Источник: prosservice (см. deviceme_pro_parts_channel.json), посты display 3–6.
- Цена на сайте = канал + 2000 ₽.
- Строка без ❌ — в наличии; с ❌ — outofstock на сайте.
- Описания: люкс FMI off / сервисный / люкс FMI on.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, "/root/price_bot")

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("sync_prosservice_display")

WP_DOCKER = os.environ.get("WP_DOCKER", "deviceme-pro-wp")
IPHONE_PARTS_PARENT = 16
SITE_MARKUP = int(os.environ.get("PROSERVICE_DISPLAY_MARKUP", "2000"))
SKU_PREFIX = "Моби-дисплей"
TYPE_SLUG = "parts-display"
# Миниатюра для сервисных дисплеев (WP attachment id после media import).
PROSERVICE_SERVICE_DISPLAY_IMAGE_ID = int(
    os.environ.get("PROSERVICE_SERVICE_DISPLAY_IMAGE_ID", "6684")
)

CFG_PATH = Path(__file__).resolve().parent / "deviceme_pro_parts_channel.json"
PROSSERVICE_CFG = json.loads(CFG_PATH.read_text(encoding="utf-8"))
PROSSERVICE_CHANNEL_ID = int(PROSSERVICE_CFG["channel_id"])
DISPLAY_MSG_IDS = list(PROSSERVICE_CFG["sections"]["display"])
DISPLAY_DUMP_DIR = Path("/tmp/prosservice_display")

DESC_LUX_FMI_OFF = (
    "Состояние нового, без следов эксплуатации. После установки и калибровки "
    "устройство определит деталь как подлинную (б/у) в истории обслуживания."
)
DESC_SERVICE = (
    "Сервисный оригинал: абсолютно новый оригинальный дисплей, поставляется "
    "авторизованным сервис-центром для гарантийного и постгарантийного обслуживания "
    'техники Apple. После настройки и калибровки в истории будет отображаться как «подлинное».'
)
DESC_LUX_FMI_ON = (
    "Состояние нового, без следов эксплуатации. В настройках останется "
    'как «неизвестная деталь», несмотря на оригинал (можно обойти перепайкой чипа).'
)

# Model aliases → canonical display name + WP slug
MODEL_PATTERNS: list[tuple[re.Pattern, str, str]] = []


def _compile_models() -> None:
    """Longest-first model matchers covering channel abbreviations."""
    specs = [
        # (patterns that appear after optional 'iPhone', canonical, slug)
        (r"17\s*(?:pro\s*max|pm)", "iPhone 17 Pro Max", "iphone-17-pro-max"),
        (r"17\s*pro", "iPhone 17 Pro", "iphone-17-pro"),
        (r"17\s*air|air(?!\s*pods)", "iPhone 17 Air", "iphone-17-air"),
        (r"17e", "iPhone 17e", "iphone-17e"),
        (r"17", "iPhone 17", "iphone-17"),
        (r"16\s*(?:pro\s*max|pm)", "iPhone 16 Pro Max", "iphone-16-pro-max"),
        (r"16\s*pro", "iPhone 16 Pro", "iphone-16-pro"),
        (r"16e", "iPhone 16E", "iphone-16e"),
        (r"16\s*plus", "iPhone 16 Plus", "iphone-16-plus"),
        (r"16", "iPhone 16", "iphone-16"),
        (r"15\s*(?:pro\s*max|pm)", "iPhone 15 Pro Max", "iphone-15-pro-max"),
        (r"15\s*pro", "iPhone 15 Pro", "iphone-15-pro"),
        (r"15\s*plus", "iPhone 15 Plus", "iphone-15-plus"),
        (r"15", "iPhone 15", "iphone-15"),
        (r"14\s*(?:pro\s*max|pm)", "iPhone 14 Pro Max", "iphone-14-pro-max"),
        (r"14\s*pro", "iPhone 14 Pro", "iphone-14-pro"),
        (r"14\s*plus", "iPhone 14 Plus", "iphone-14-plus"),
        (r"14", "iPhone 14", "iphone-14"),
        (r"13\s*(?:pro\s*max|pm)", "iPhone 13 Pro Max", "iphone-13-pro-max"),
        (r"13\s*pro", "iPhone 13 Pro", "iphone-13-pro"),
        (r"13\s*mini", "iPhone 13 mini", "iphone-13-mini"),
        (r"13", "iPhone 13", "iphone-13"),
        (r"12\s*(?:pro\s*max|pm)", "iPhone 12 Pro Max", "iphone-12-pro-max"),
        (r"12\s*pro", "iPhone 12 Pro", "iphone-12-pro"),
        (r"12\s*mini", "iPhone 12 mini", "iphone-12-mini"),
        (r"12", "iPhone 12", "iphone-12"),
        (r"11\s*(?:pro\s*max|pm)", "iPhone 11 Pro Max", "iphone-11-pro-max"),
        (r"11\s*pro", "iPhone 11 Pro", "iphone-11-pro"),
        (r"11", "iPhone 11", "iphone-11"),
        (r"xs\s*max|xsmax", "iPhone XS Max", "iphone-xs-max"),
        (r"xs", "iPhone Xs", "iphone-xs"),
        (r"xr", "iPhone Xr", "iphone-xr"),
        (r"x(?!\s*[sr])", "iPhone X", "iphone-x"),
        (r"se\s*(?:2022|3)|se3", "iPhone SE (2020/2022)", "iphone-se-2020-2022"),
        (r"se\s*(?:2020|2)|se2", "iPhone SE (2020/2022)", "iphone-se-2020-2022"),
        (r"se\s*2016", "iPhone SE (2020/2022)", "iphone-se-2020-2022"),
        (r"8\s*plus", "iPhone 8 Plus", "iphone-8-plus"),
        (r"8", "iPhone 8", "iphone-8"),
        (r"7\s*plus", "iPhone 7 Plus", "iphone-7-plus"),
        (r"7", "iPhone 7", "iphone-7"),
        (r"6s", "iPhone 6s", "iphone-6s"),  # may not exist
        (r"6\s*plus", "iPhone 6 Plus", "iphone-6-plus"),
        (r"6", "iPhone 6", "iphone-6"),
    ]
    for pat, canon, slug in specs:
        MODEL_PATTERNS.append(
            (re.compile(rf"(?:iphone\s+)?(?:{pat})\b", re.I), canon, slug)
        )


_compile_models()

# Price: 12.000 / 12000 / 6-7.000 / 3.000-3.500
# Prices: 12.000 | 12000 | 6-7.000 | 3.000-3.500 (prefer dotted thousands)
PRICE_RE = re.compile(
    r"(?P<a>\d{1,3}(?:\.\d{3})+|\d{3,6})"
    r"(?:\s*[-–—]\s*(?P<b>\d{1,3}(?:\.\d{3})+|\d{3,6}))?"
    r"\s*₽?",
    re.U,
)
# Shorthand range without leading thousands dots: 6-7.000 / 5-8.000
PRICE_SHORT_RANGE_RE = re.compile(
    r"(?P<a>\d{1,3})\s*[-–—]\s*(?P<b>\d{1,3}\.\d{3})\s*₽?",
    re.U,
)

# Line like: [•] iPhone 16E - 12.000₽ (FMI on) 🟠
LINE_RE = re.compile(
    r"^[•\-\*]?\s*(?P<head>.+?)\s*[-–—]\s*"
    r"(?P<price>\d{1,3}(?:\.\d{3})+(?:\s*[-–—]\s*\d{1,3}(?:\.\d{3})+)?|"
    r"\d{1,3}\s*[-–—]\s*\d{1,3}(?:\.\d{3})+|"
    r"\d{3,6}(?:\s*[-–—]\s*\d{3,6})?)\s*₽?"
    r"(?P<rest>.*)$",
    re.U,
)

SOLD_RE = re.compile(r"❌")
EMOJI_COLOR_RE = re.compile(
    r"[\U0001F300-\U0001FAFF\U00002700-\U000027BF\U00002600-\U000026FF"
    r"\U0001F1E0-\U0001F1FF]+",
)


def parse_price_int(raw: str) -> int | None:
    raw = raw.strip().replace(" ", "")
    m = PRICE_SHORT_RANGE_RE.search(raw)
    if m:
        a = int(m.group("a")) * 1000
        b = int(m.group("b").replace(".", ""))
        return min(a, b)
    m = PRICE_RE.search(raw)
    if not m:
        return None
    a = int(m.group("a").replace(".", ""))
    if m.group("b"):
        b = int(m.group("b").replace(".", ""))
        return min(a, b)
    return a


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = text.encode("ascii", "ignore").decode("ascii")
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return (text or "part")[:60]


def hash6(*parts: str) -> str:
    h = hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()
    return h[:6]


def detect_model(text: str) -> tuple[str, str]:
    """Return (canonical_name, slug) or ('', '')."""
    low = text.lower().replace("ё", "е")
    # Normalize glued forms: 16PM, 17Pm, 12PM, Xsmax
    low = re.sub(r"(\d)(pm)\b", r"\1 pm", low)
    low = re.sub(r"\bpm\b", "pro max", low)
    for cre, canon, slug in MODEL_PATTERNS:
        if cre.search(low):
            return canon, slug
    return "", ""


def clean_note(rest: str) -> str:
    rest = SOLD_RE.sub("", rest)
    # Keep useful text from parentheses and words; strip leading junk
    notes = []
    for m in re.finditer(r"\(([^)]+)\)", rest):
        notes.append(m.group(1).strip())
    # Flags outside parens: FMI on/off, eSIM, sim, lost, new, ~lux, etc.
    leftover = re.sub(r"\([^)]*\)", " ", rest)
    leftover = EMOJI_COLOR_RE.sub(" ", leftover)
    leftover = re.sub(r"[•\*]+", " ", leftover)
    leftover = re.sub(r"\s+", " ", leftover).strip(" ,;.-")
    if leftover:
        # Drop pure color-circle leftovers already stripped
        if re.search(r"[a-zA-Zа-яА-Я0-9%~+]", leftover):
            notes.append(leftover)
    # Dedup preserve order
    seen = set()
    out = []
    for n in notes:
        k = n.lower()
        if k not in seen and n:
            seen.add(k)
            out.append(n)
    return "; ".join(out)


def body_kind(note: str, head: str) -> str:
    blob = f"{note} {head}".lower()
    if re.search(r"крыш|крых|зад", blob):
        return "крышка"
    if re.search(r"рам[аые]|шасси|ср\.?\s*част|средн", blob):
        return "рама"
    return "корпус"


def classify_display_grade(note: str, head: str) -> tuple[str, str]:
    blob = f"{note} {head}".lower().replace("ё", "е")
    if re.search(r"сервисн|service\s*pack", blob):
        return "service", "сервисный оригинал"
    if re.search(r"снят|под\s*привязк", blob) and not re.search(r"fmi\s*on", blob):
        return "lux_fmi_off", "люкс FMI off"
    if re.search(r"переклей", blob):
        return "lux_fmi_on", "люкс FMI on"
    lux = bool(re.search(r"(?:~?\s*lux|люкс|около\s*lux)", blob))
    fmi_off = bool(re.search(r"fmi\s*off", blob))
    fmi_on = bool(re.search(r"fmi\s*on", blob))
    if lux and fmi_off:
        return "lux_fmi_off", "люкс FMI off"
    if re.search(r"сервисн|service\s*new|\bnew\b", blob) and not fmi_on:
        return "service", "сервисный оригинал"
    if lux or fmi_on:
        return "lux_fmi_on", "люкс FMI on"
    if fmi_off:
        return "lux_fmi_off", "люкс FMI off"
    return "other", "оригинал"


def grade_description(grade: str) -> str:
    return {
        "lux_fmi_off": DESC_LUX_FMI_OFF,
        "service": DESC_SERVICE,
        "lux_fmi_on": DESC_LUX_FMI_ON,
    }.get(grade, "Оригинальный дисплейный модуль.")


def product_name(group: str, model: str, note: str, head: str) -> str:
    if group == "jcid":
        # Keep item title as-is (head before price)
        title = head.strip()
        title = re.sub(r"^[•\-\*]+\s*", "", title)
        return title[:180] or "JC ID"
    if not model:
        model = head.strip()[:40] or "iPhone"
    if group == "display":
        grade_key, grade_label = classify_display_grade(note, head)
        if grade_key == "other":
            return f"Дисплей для {model} (оригинал)"
        return f"Дисплей для {model} (оригинал, {grade_label})"
    if group == "body":
        kind = body_kind(note, head)
        if kind == "крышка":
            return f"Крышка для {model} (оригинал)"
        if kind == "рама":
            return f"Рама для {model} (оригинал)"
        return f"Корпус для {model} (оригинал)"
    if group == "camera":
        return f"Камера для {model} (оригинал)"
    if group == "flex":
        return f"Нижний шлейф для {model} (оригинал)"
    if group == "battery":
        return f"АКБ для {model} (оригинал)"
    if group in ("board_swap", "board_work"):
        return f"Плата для {model}"
    return f"Запчасть для {model}"


def short_desc(
    note: str,
    *,
    grade: str,
    sold_out: bool,
) -> str:
    bits = [grade_description(grade)]
    if note:
        bits.append(note)
    if sold_out:
        bits.append("Сейчас нет в наличии")
    bits.append("Заказ — @deviceme_ru")
    return " · ".join(bits)


def display_title_from_head(head: str) -> str:
    title = re.sub(r"^[•\-\*]+\s*", "", head.strip())
    return title[:180] or "Дисплей iPhone"


def should_skip_display_item(head: str) -> bool:
    """Только оригинальные дисплейные модули iPhone (не скотч, аналоги, Watch/iPad)."""
    h = head.lower().replace("ё", "е")
    if re.search(r"проклейк|скотч", h):
        return True
    if "аналог" in h:
        return True
    if re.search(r"шлейф\s+дисплея", h):
        return True
    if re.search(r"apple\s*watch|\bipad\b", h):
        return True
    if not re.search(r"\biphone\b", h):
        return True
    model, _ = detect_model(head)
    return not model


def should_skip_line(line: str) -> bool:
    s = line.strip()
    if not s:
        return True
    # Headers / footers
    if re.match(r"^(оригинал|состояние|важно|также|емкость|установка|начиная|для сервисов|остальн)", s, re.I):
        return True
    if "₽" not in s and not re.search(r"\d{3,}", s):
        return True
    if s.startswith("___") or s.startswith("http"):
        return True
    return False


def parse_group_text(group: str, text: str) -> list[dict]:
    items = []
    # Battery has a second section for expanded-capacity — still parse as battery
    for raw in text.splitlines():
        line = raw.strip()
        if should_skip_line(line):
            continue
        # Normalize bullet
        line_n = re.sub(r"^[•\-\*]+\s*", "", line)
        m = LINE_RE.match(line_n)
        if not m:
            # Try looser: head then price somewhere
            pm = PRICE_RE.search(line_n)
            if not pm:
                continue
            head = line_n[: pm.start()].strip(" -–—")
            price_raw = pm.group(0)
            rest = line_n[pm.end() :]
        else:
            head = m.group("head").strip()
            price_raw = m.group("price")
            rest = m.group("rest") or ""

        if group == "display" and should_skip_display_item(head):
            continue

        channel_price = parse_price_int(price_raw)
        if not channel_price or channel_price < 100:
            continue

        note = clean_note(rest)
        # For body lines like "iPhone 14 крышка - 4.500" model is in head with kind word
        model_src = head
        model, model_slug = detect_model(model_src)
        if not model and group != "jcid":
            # try rest
            model, model_slug = detect_model(f"{head} {note}")

        # Skip multi-model combo boards of "XS / XS Max" — take first match already done
        # Combined "12 / 12Pro" → detect_model gets 12 Pro if "12pro" after normalize; force first
        if "/" in head and group != "jcid":
            first = head.split("/")[0]
            m2, s2 = detect_model(first if "iphone" in first.lower() or re.search(r"\d", first) else "iPhone " + first)
            if m2:
                model, model_slug = m2, s2

        sold_out = bool(SOLD_RE.search(line))
        grade_key, _grade_label = classify_display_grade(note, head)
        if group == "display":
            name = display_title_from_head(head)
        else:
            name = product_name(group, model, note, head)
        site_price = channel_price + SITE_MARKUP
        slug_base = slugify(model or head)
        h = hash6(group, head, note, grade_key, str(channel_price))
        sku = f"{SKU_PREFIX}-{slug_base}-{h}"[:64]
        body_grade = grade_description(grade_key)
        extra = f"<p>{note}</p>" if note else ""

        items.append(
            {
                "group": group,
                "name": name,
                "sku": sku,
                "price": site_price,
                "channel_price": channel_price,
                "short_description": short_desc(
                    note,
                    grade=grade_key,
                    sold_out=sold_out,
                ),
                "description": (
                    f"<p><strong>{name}</strong></p>"
                    f"<p>{body_grade}</p>"
                    f"{extra}"
                    f'<p>Заказ: <a href="https://t.me/deviceme_ru">@deviceme_ru</a></p>'
                ),
                "model": model,
                "model_slug": model_slug,
                "note": note,
                "type_slug": TYPE_SLUG,
                "stock_status": "outofstock" if sold_out else "instock",
                "sold_out": sold_out,
            }
        )
    return items


def parse_jcid_text(text: str) -> list[dict]:
    """JCID post mixes programmers, plates, and flex lists — keep titles as-is."""
    items = []
    section = ""
    for raw in text.splitlines():
        line = raw.strip()
        if not line or SOLD_RE.search(line):
            continue
        if re.match(r"^(👁|jcid|для сервисов|остальн)", line, re.I):
            continue
        # Section headers without price
        if "₽" not in line and not re.search(r"\d{3,}\s*$", line):
            if re.search(r"шлейф|плашк|програм|акб|face", line, re.I):
                section = line.strip(" :")
            continue
        m = LINE_RE.match(re.sub(r"^[•\-\*]+\s*", "", line))
        if not m:
            pm = PRICE_RE.search(line)
            if not pm:
                continue
            head = line[: pm.start()].strip(" -–—•")
            price_raw = pm.group(0)
            rest = line[pm.end() :]
        else:
            head = m.group("head").strip()
            price_raw = m.group("price")
            rest = m.group("rest") or ""

        channel_price = parse_price_int(price_raw)
        if not channel_price or channel_price < 100:
            continue

        # Prepend section context for model-only lines
        title = head
        model, model_slug = detect_model(head)
        if model and section and not re.search(r"плашк|програм|адаптер|шлейф", head, re.I):
            # e.g. "iPhone 11 - 700₽" under "Шлейфа-обманки для АКБ"
            title = f"{section}: {model}"
        elif section and len(head) < 40 and model:
            title = f"{section}: {model}"

        note = clean_note(rest)
        if section and section.lower() not in title.lower():
            note = "; ".join(x for x in [section, note] if x)

        site_price = channel_price + SITE_MARKUP
        slug_base = slugify(title)
        h = hash6("jcid", title, note, str(channel_price))
        sku = f"ayda-jcid-{slug_base}-{h}"[:64]
        items.append(
            {
                "group": "jcid",
                "name": title[:180],
                "sku": sku,
                "price": site_price,
                "channel_price": channel_price,
                "short_description": short_desc(note, grade="other", sold_out=False),
                "description": (
                    f"<p><strong>{title}</strong></p>"
                    f"<p>{note or 'JC ID / расходники АйДаСервис.'}</p>"
                    f"<p>Заказ: Telegram <a href=\"https://t.me/deviceme_ru\">@deviceme_ru</a></p>"
                ),
                "model": model,
                "model_slug": model_slug,
                "note": note,
                "type_slug": "jcid",
                "stock_status": "instock",
            }
        )
    return items


def read_dump(path: str) -> str:
    p = Path(path)
    if not p.exists():
        return ""
    return p.read_text(encoding="utf-8")


def refresh_dumps() -> None:
    """Telethon: скачать посты display из ProService."""
    try:
        import asyncio

        from telethon import TelegramClient

        sys.path.insert(0, "/root/price_bot")
        from tg_client import make_client
    except Exception as e:
        log.warning("Telethon unavailable, using existing dumps: %s", e)
        return

    os.environ.setdefault("TG_PROXY", "socks5://127.0.0.1:9050")
    API_ID = 30002618
    API_HASH = "c51c73ce98cfa1355b19ef9c0eb6bac0"
    SESSION = "/root/price_bot/price_updater_session"
    DISPLAY_DUMP_DIR.mkdir(parents=True, exist_ok=True)

    async def _run() -> None:
        client = make_client(SESSION, API_ID, API_HASH)
        await client.connect()
        if not await client.is_user_authorized():
            log.error("TG session not authorized")
            await client.disconnect()
            return
        for mid in DISPLAY_MSG_IDS:
            msg = await client.get_messages(PROSSERVICE_CHANNEL_ID, ids=mid)
            if not msg:
                log.warning("No message %s", mid)
                continue
            text = msg.message or ""
            path = DISPLAY_DUMP_DIR / f"{mid}.txt"
            path.write_text(text, encoding="utf-8")
            log.info("Refreshed %s (%d chars)", path, len(text))
        await client.disconnect()

    try:
        asyncio.run(_run())
    except Exception as e:
        log.warning("Dump refresh failed, using cached files: %s", e)


def get_term_map() -> dict:
    php = r"""<?php
$slugs = array(
  'tip-zapchasti','parts-display','parts-body','parts-camera','parts-flex',
  'parts-battery','parts-board','jcid',
  'iphone-7','iphone-7-plus','iphone-8','iphone-8-plus',
  'iphone-x','iphone-xr','iphone-xs','iphone-xs-max',
  'iphone-se-2020-2022',
  'iphone-11','iphone-11-pro','iphone-11-pro-max',
  'iphone-12','iphone-12-mini','iphone-12-pro','iphone-12-pro-max',
  'iphone-13','iphone-13-mini','iphone-13-pro','iphone-13-pro-max',
  'iphone-14','iphone-14-plus','iphone-14-pro','iphone-14-pro-max',
  'iphone-15','iphone-15-plus','iphone-15-pro','iphone-15-pro-max',
  'iphone-16','iphone-16-plus','iphone-16-pro','iphone-16-pro-max','iphone-16e',
  'iphone-17','iphone-17-air','iphone-17-pro','iphone-17-pro-max',
);
$map = array();
foreach ($slugs as $slug) {
  $t = get_term_by('slug', $slug, 'product_cat');
  if ($t) $map[$slug] = (int)$t->term_id;
}
echo json_encode($map);
"""
    remote = "/tmp/ayda_term_map.php"
    Path(remote).write_text(php, encoding="utf-8")
    subprocess.run(["docker", "cp", remote, f"{WP_DOCKER}:{remote}"], check=True, timeout=30)
    r = subprocess.run(
        ["docker", "exec", WP_DOCKER, "wp", "eval-file", remote, "--allow-root"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    return json.loads((r.stdout or "").strip() or "{}")


def get_existing_ayda_products() -> dict[str, dict]:
    """SKU → {id, price, name} for prosvc-display-* products."""
    php = r"""<?php
$q = new WP_Query(array(
  'post_type' => 'product',
  'post_status' => array('publish','draft','private'),
  'posts_per_page' => -1,
  'meta_query' => array(array(
    'key' => '_sku',
    'value' => '^(prosvc-display-|Моби-дисплей-)',
    'compare' => 'REGEXP',
  )),
  'fields' => 'ids',
));
$out = array();
foreach ($q->posts as $pid) {
  $p = wc_get_product($pid);
  if (!$p) continue;
  $sku = $p->get_sku();
  $out[$sku] = array(
    'id' => (int)$pid,
    'price' => (int)$p->get_regular_price(),
    'name' => $p->get_name(),
  );
}
echo json_encode($out);
"""
    remote = "/tmp/ayda_existing.php"
    Path(remote).write_text(php, encoding="utf-8")
    subprocess.run(["docker", "cp", remote, f"{WP_DOCKER}:{remote}"], check=True, timeout=30)
    r = subprocess.run(
        ["docker", "exec", WP_DOCKER, "wp", "eval-file", remote, "--allow-root"],
        capture_output=True,
        text=True,
        timeout=120,
    )
    out = (r.stdout or "").strip()
    try:
        data = json.loads(out)
    except json.JSONDecodeError:
        log.error("Bad existing JSON: %s", out[:400])
        return {}
    if isinstance(data, list):
        return {}
    return data if isinstance(data, dict) else {}


def assign_categories(item: dict, term_map: dict) -> list[int]:
    cats = []
    type_slug = item["type_slug"]
    tid = term_map.get(type_slug)
    if tid:
        cats.append(tid)
    model_slug = item.get("model_slug") or ""
    mid = term_map.get(model_slug) if model_slug else None
    if mid:
        cats.append(mid)
    else:
        cats.append(IPHONE_PARTS_PARENT)
    # unique preserve order
    seen = set()
    out = []
    for c in cats:
        if c and c not in seen:
            seen.add(c)
            out.append(c)
    return out


def dedupe_by_title(dry_run: bool) -> dict:
    """Оставить одну карточку на точное название; приоритет SKU Моби-дисплей (ProService)."""
    dedupe_src = Path(__file__).resolve().parent / "wp_dedupe_products_by_title.php"
    if not dedupe_src.is_file():
        dedupe_src = Path("/root/price_bot/wp_dedupe_products_by_title.php")
    remote = "/tmp/wp_dedupe_products_by_title.php"
    subprocess.run(
        ["docker", "cp", str(dedupe_src), f"{WP_DOCKER}:{remote}"],
        check=True,
        timeout=30,
    )
    r = subprocess.run(
        [
            "docker",
            "exec",
            "-e",
            f"DEDUPE_DRY_RUN={1 if dry_run else 0}",
            "-e",
            "DEDUPE_TITLE_LIKE=Дисплей для iPhone%",
            WP_DOCKER,
            "wp",
            "eval-file",
            remote,
            "--allow-root",
        ],
        capture_output=True,
        text=True,
        timeout=300,
    )
    out = (r.stdout or "").strip()
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        return {"error": out[:500], "stderr": (r.stderr or "")[:300]}


def apply_sync(payload: dict, dry_run: bool) -> dict:
    payload_path = "/tmp/ayda_parts_sync_payload.json"
    with open(payload_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)
    subprocess.run(
        ["docker", "cp", payload_path, f"{WP_DOCKER}:{payload_path}"],
        check=True,
        timeout=30,
    )
    apply_src = Path(__file__).resolve().parent / "wp_apply_product_sync.php"
    if not apply_src.is_file():
        apply_src = Path("/root/price_bot/wp_apply_product_sync.php")
    subprocess.run(
        ["docker", "cp", str(apply_src), f"{WP_DOCKER}:/tmp/wp_apply_product_sync.php"],
        check=True,
        timeout=30,
    )
    r = subprocess.run(
        [
            "docker",
            "exec",
            "-e",
            f"SYNC_PAYLOAD_FILE={payload_path}",
            "-e",
            f"SYNC_DRY_RUN={1 if dry_run else 0}",
            WP_DOCKER,
            "wp",
            "eval-file",
            "/tmp/wp_apply_product_sync.php",
            "--allow-root",
        ],
        capture_output=True,
        text=True,
        timeout=600,
    )
    out = (r.stdout or "").strip()
    if r.returncode != 0 and not out:
        return {"error": (r.stderr or "")[:800]}
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        return {"error": out[:800], "stderr": (r.stderr or "")[:400]}


def build_catalog(refresh: bool) -> list[dict]:
    if refresh:
        refresh_dumps()
    catalog: list[dict] = []
    for mid in DISPLAY_MSG_IDS:
        path = DISPLAY_DUMP_DIR / f"{mid}.txt"
        text = read_dump(str(path))
        if not text:
            log.warning("Empty dump %s", path)
            continue
        rows = parse_group_text("display", text)
        log.info("Parsed msg %s: %d items", mid, len(rows))
        catalog.extend(rows)
    seen: set[str] = set()
    uniq: list[dict] = []
    for it in catalog:
        if it["sku"] in seen:
            continue
        seen.add(it["sku"])
        uniq.append(it)
    return uniq


def main() -> None:
    dry_run = "--dry-run" in sys.argv
    refresh = "--refresh" in sys.argv

    catalog = build_catalog(refresh=refresh)
    log.info("Catalog unique: %d", len(catalog))

    term_map = get_term_map()
    log.info("Term map keys: %d (display=%s jcid=%s)", len(term_map), term_map.get("parts-display"), term_map.get("jcid"))

    existing = get_existing_ayda_products()
    log.info("Existing ayda products: %d", len(existing))

    create, update = [], []
    by_group_plan: dict[str, dict] = {}

    touched_skus: set[str] = set()
    for it in catalog:
        cats = assign_categories(it, term_map)
        row = {
            "name": it["name"],
            "sku": it["sku"],
            "price": it["price"],
            "short_description": it["short_description"],
            "description": it["description"],
            "category_ids": cats,
            "stock_status": it.get("stock_status") or "instock",
        }
        if (
            PROSERVICE_SERVICE_DISPLAY_IMAGE_ID
            and "Сервисный/Оригинал" in it["name"]
            and "Service Pack" in it["name"]
        ):
            row["image_id"] = PROSERVICE_SERVICE_DISPLAY_IMAGE_ID
        if it.get("sold_out"):
            row["stock_status"] = "outofstock"
        g = it["group"]
        by_group_plan.setdefault(g, {"create": 0, "update": 0, "oos": 0})
        touched_skus.add(it["sku"])
        if it["sku"] in existing:
            row["id"] = existing[it["sku"]]["id"]
            update.append(row)
            by_group_plan[g]["update"] += 1
            if it.get("sold_out"):
                by_group_plan[g]["oos"] += 1
        else:
            create.append(row)
            by_group_plan[g]["create"] += 1
            if it.get("sold_out"):
                by_group_plan[g]["oos"] += 1

    outofstock: list[int] = []
    for sku, meta in existing.items():
        if sku in touched_skus:
            continue
        outofstock.append(int(meta["id"]))

    log.info("Plan: %s", json.dumps(by_group_plan, ensure_ascii=False))
    log.info(
        "Totals create=%d update=%d retire_oos=%d",
        len(create),
        len(update),
        len(outofstock),
    )

    for sample in create[:5] + update[:3]:
        log.info(
            "  %s | %s | %s | %s | cats=%s",
            "UPD" if "id" in sample else "NEW",
            sample["name"][:55],
            sample["price"],
            sample.get("stock_status"),
            sample["category_ids"],
        )

    payload = {
        "category_id": IPHONE_PARTS_PARENT,
        "create": create,
        "update": update,
        "outofstock": outofstock,
    }
    result = apply_sync(payload, dry_run=dry_run)
    log.info("Result: %s", json.dumps(result, ensure_ascii=False))
    dedupe = dedupe_by_title(dry_run=dry_run)
    log.info("Dedupe: trashed=%s", dedupe.get("trashed_count", dedupe.get("error")))
    print(
        json.dumps(
            {
                "plan": by_group_plan,
                "create": len(create),
                "update": len(update),
                "result": result,
                "dedupe": dedupe,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
