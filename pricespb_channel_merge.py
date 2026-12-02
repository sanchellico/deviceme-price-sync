"""Merge PriceSpb wholesale lines into DeviceMe retail iPhone channel post."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from iphone_matching import infer_channel_sim
from merge_iphone import (
    clean_display,
    collapse_iphone18_us_jp_lines,
    detect_sim_type,
    format_iphone18_channel_name,
    markup,
    normalize_iphone18_retail_line,
    normalize_model,
)

import pricespb_common as spb

SCRIPT_DIR = Path(__file__).resolve().parent
STATE_PATH = SCRIPT_DIR / "state" / "spb_channel_keys.json"

HEADER_RE = re.compile(r"^\*{0,2}\s*iPhone\b", re.I)
SEP_RE = re.compile(r"^[▬➖#]")
LEGEND_RE = re.compile(r"^(🇺🇸|🇯🇵|🇪🇺|🇨🇳).*(eSim|nanoSim|dualSim)", re.I)
PRICE_NUM_RE = re.compile(r"\b(\d{1,3}[.\s]\d{3}|\d{4,6})\b")
SEPARATOR_LINE = "▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬"


def _load_state() -> set[str]:
    if not STATE_PATH.exists():
        return set()
    try:
        data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        return set(data.get("keys") or [])
    except (json.JSONDecodeError, OSError):
        return set()


def save_spb_channel_state(keys: set[str]) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(
        json.dumps(
            {
                "keys": sorted(keys),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def normalize_channel_model_name(section: str, fragment: str) -> str:
    section = re.sub(r"^\*\*|\*\*$", "", section).strip()
    fragment = fragment.strip(" -—|+")
    fragment = re.sub(r"^iPhone\s+", "", fragment, flags=re.I)
    if not fragment:
        return section
    if re.match(r"^iPhone\b", fragment, re.I):
        return fragment
    if re.match(r"^\d", fragment):
        return f"iPhone {fragment}"
    base = re.sub(r"^iPhone\s+", "", section, flags=re.I)
    if fragment.lower().startswith(base.lower()):
        return f"iPhone {fragment}"
    return f"{section} {fragment}".replace("  ", " ").strip()


def channel_dedup_key(section_title: str, model_fragment: str, sim_line: str) -> str | None:
    if not model_fragment and not section_title:
        return None
    full = normalize_channel_model_name(section_title.replace("**", ""), model_fragment)
    if "duo" in full.lower() or re.search(r"\biphone\b", full, re.I):
        pass
    elif re.match(r"^\d", full):
        full = f"iPhone {full}"
    sim = detect_sim_type(sim_line) or infer_channel_sim(sim_line) or "sim+esim"
    return normalize_model(full) + "|" + sim


def _line_retail_price(line: str) -> int | None:
    clean = line.replace("**", "")
    nums = list(PRICE_NUM_RE.finditer(clean))
    if not nums:
        return None
    raw = nums[-1].group(1).replace(" ", "").replace(".", "")
    try:
        v = int(raw)
    except ValueError:
        return None
    g = nums[-1].group(1)
    if "." in g:
        parts = g.split(".")
        if len(parts) == 2 and len(parts[1]) == 3:
            v = int(parts[0]) * 1000 + int(parts[1])
    return v if 10_000 <= v <= 2_000_000 else None


def _model_fragment_from_price_line(line: str) -> str:
    clean = line.replace("**", "").strip()
    nums = list(PRICE_NUM_RE.finditer(clean))
    if not nums:
        return clean
    model = clean[: nums[-1].start()].strip(" —–-|+")
    model = re.sub(r"[\U0001F1E0-\U0001F1FF]{2}", "", model).strip()
    return model


def infer_section_title(body: str) -> str:
    low = body.lower()
    if "duo" in low:
        return "iPhone Duo"
    if "pro max" in low:
        return "iPhone 18 Pro Max"
    if re.search(r"\b18\s+pro\b", low) or (
        "pro" in low and "max" not in low
    ):
        return "iPhone 18 Pro"
    return "iPhone 18"


def _section_short(section_title: str) -> str:
    return re.sub(r"^iPhone\s+", "", section_title, flags=re.I).strip()


def _is_iphone18_section(section_title: str, body: str = "") -> bool:
    if re.search(r"\b18\b", section_title or "", re.I):
        return True
    return bool(re.search(r"\biPhone\s+18\b", body or "", re.I))


def _body_to_channel_label(section_title: str, body: str) -> str:
    sec = _section_short(section_title)
    inner = re.sub(r"^iPhone\s+", "", body, flags=re.I).strip()
    if inner.lower().startswith(sec.lower()):
        label = inner
    elif re.match(r"^\d", inner):
        label = inner
    else:
        label = f"{sec} {inner}"
    iphone18 = _is_iphone18_section(section_title, body)
    if not iphone18:
        label = re.sub(r"\b(128|256|512)\b(?!\s*[GTgt])(?=\s|\s*$)", r"\1GB", label)
    label = re.sub(r"\b(\d+)\s*[Tt]b\b", lambda m: f"{m.group(1)} Tb", label)
    label = re.sub(r"\b(\d+)Tb\b", lambda m: f"{m.group(1)}Tb", label, flags=re.I)
    label = re.sub(r"\bglacier\b", "Blue", label, flags=re.I)
    label = re.sub(r"\bburgundy\b", "Burg", label, flags=re.I)
    label = re.sub(r"\bnano\s*[-+]?\s*e?\s*sim\b", "", label, flags=re.I)
    label = re.sub(r"\besim\b", "", label, flags=re.I)
    label = re.sub(r"\s*\+\s*", " ", label)
    label = re.sub(r"(?<=\w)\+(?=\s|$)", " ", label)
    label = re.sub(r"\s+", " ", label).strip()
    label = clean_display(label)
    if iphone18:
        label = format_iphone18_channel_name(label)
    label = re.sub(r"^iPhone\s+", "", label, flags=re.I)
    return label


def _flag_prefix(ctx: str, sim: str) -> str:
    flags = re.findall(r"[\U0001F1E0-\U0001F1FF]{2}", ctx or "")
    if flags:
        return flags[0]
    if sim == "esim":
        return "🇯🇵"
    if sim == "sim+esim":
        return "🇭🇰"
    return ""


def _strip_plus_after_flag(line: str) -> str:
    """`🇭🇰 + 130.200` → `🇭🇰130.200` (only flags before price, no «+»)."""
    bare = line.strip()
    had_wrap = bare.startswith("**") and bare.endswith("**")
    inner = bare.replace("**", "").strip()
    inner = re.sub(
        r"([\U0001F1E0-\U0001F1FF]{2})\s*\+\s*",
        r"\1",
        inner,
    )
    out = f"**{inner}**"
    return out if had_wrap or line.strip().startswith("**") else inner


def format_channel_line(section_title: str, body: str, ctx: str, retail: int) -> str:
    sim = detect_sim_type(ctx) or infer_channel_sim(ctx) or "sim+esim"
    label = _body_to_channel_label(section_title, body)
    if not re.match(r"^iPhone\b", label, re.I):
        label = f"iPhone {label}"
    fp = _flag_prefix(ctx, sim)
    ps = f"{retail:,}".replace(",", ".")
    if fp:
        return f"{label} {fp}{ps} ₽"
    return f"{label} {ps} ₽"


@dataclass
class Section:
    title: str
    lines: list[str] = field(default_factory=list)


def _section_key(title: str) -> str:
    return re.sub(r"^\*\*|\*\*$", "", title).strip().lower()


def _is_section_header(stripped: str) -> bool:
    """Only `**iPhone 18 Pro**`-style headers, not product lines with storage."""
    if not HEADER_RE.match(stripped):
        return False
    plain = stripped.replace("**", "").strip()
    if PRICE_NUM_RE.search(plain):
        return False
    if re.search(r"\b(128|256|512)\s*gb\b", plain, re.I):
        return False
    if re.search(r"\b(1|2)\s*tb\b", plain, re.I):
        return False
    if re.search(r"\d{3}[.\s]\d{3}", plain):
        return False
    return True


def parse_channel_sections(text: str) -> tuple[list[Section], list[str]]:
    """Parse post; merge duplicate section headers into one block."""
    by_key: dict[str, Section] = {}
    order: list[str] = []
    footer: list[str] = []
    current_key = ""

    for raw in (text or "").splitlines():
        stripped = raw.strip()
        if not stripped:
            continue
        if _is_section_header(stripped):
            title = re.sub(r"^\*\*|\*\*$", "", stripped).strip()
            key = _section_key(title)
            if key not in by_key:
                by_key[key] = Section(title=title)
                order.append(key)
            current_key = key
            continue
        if SEP_RE.match(stripped):
            continue
        if LEGEND_RE.match(stripped.replace("**", "")):
            if stripped not in footer:
                footer.append(stripped)
            continue
        if current_key and (
            stripped.startswith("**") or PRICE_NUM_RE.search(stripped)
        ):
            line = stripped.replace("**", "").strip()
            by_key[current_key].lines.append(line)
        elif not current_key and LEGEND_RE.match(stripped):
            footer.append(stripped)

    return [by_key[k] for k in order], footer


def _model_only_key(section_title: str, model_fragment: str) -> str:
    full = normalize_channel_model_name(section_title.replace("**", ""), model_fragment)
    return normalize_model(full)


def _is_legacy_bad_line(line: str) -> bool:
    """Drop old SPB overlay: long iPhone prefix, no country flags, wrong price format."""
    clean = line.replace("**", "").strip()
    has_flags = bool(re.search(r"[\U0001F1E0-\U0001F1FF]{2}", clean))
    if has_flags:
        return False
    if not re.match(r"^iPhone\s+1[78]\b", clean, re.I):
        return False
    if "₽" in clean:
        return False
    if re.search(r"nano", clean, re.I):
        return True
    if re.search(r"\d{3}\.\d{3}\s*$", clean):
        return True
    return False


def _dedupe_section_lines(section: Section) -> dict[str, str]:
    """One line per model (SIM variants stay separate via full dkey)."""
    by_model: dict[str, tuple[str, str, int, bool]] = {}
    for line in section.lines:
        if _is_legacy_bad_line(line):
            continue
        frag = _model_fragment_from_price_line(line)
        dkey = channel_dedup_key(section.title, frag, line)
        if not dkey:
            continue
        mkey = _model_only_key(section.title, frag)
        price = _line_retail_price(line) or 10**9
        has_flags = bool(re.search(r"[\U0001F1E0-\U0001F1FF]{2}", line))
        has_rub = "₽" in line
        score = (0 if has_flags else 1, 0 if has_rub else 1, price)
        cur = by_model.get(mkey)
        if cur is None or score < cur[3]:
            by_model[mkey] = (dkey, line, price, score)
    return {v[0]: v[1] for v in by_model.values()}


def _find_line_key_for_spb(
    lines_map: dict[str, str], section: Section, spb_row: dict
) -> str | None:
    frag = re.sub(r"^iPhone\s+", "", spb_row["body"], flags=re.I)
    target = _model_only_key(section.title, frag)
    for dkey, line in lines_map.items():
        frag2 = _model_fragment_from_price_line(line)
        if _model_only_key(section.title, frag2) == target:
            return dkey
    dkey = channel_dedup_key(section.title, frag, spb_row["ctx"])
    return dkey if dkey in lines_map else None


def spb_catalog_from_post(text: str) -> dict[str, dict]:
    catalog: dict[str, dict] = {}
    for row in spb.parse_pricespb_pricelist(text):
        body = row["body"]
        ctx = row.get("sim_ctx") or row.get("source_line") or body
        section = infer_section_title(body)
        frag = re.sub(r"^iPhone\s+", "", body, flags=re.I)
        dedup = channel_dedup_key(section, frag, ctx)
        if not dedup:
            continue
        wholesale = int(row["price"])
        retail = markup(wholesale, 0.05)
        cur = catalog.get(dedup)
        if not cur or wholesale < cur["wholesale"]:
            catalog[dedup] = {
                "dedup": dedup,
                "section": section,
                "body": body,
                "ctx": ctx,
                "retail": retail,
                "wholesale": wholesale,
            }
    return catalog


def _render_sections(sections: list[Section], footer: list[str]) -> str:
    out: list[str] = []
    for i, sec in enumerate(sections):
        if i:
            out.append("")
        out.append(sec.title)
        out.append(SEPARATOR_LINE)
        for ln in sec.lines:
            out.append(ln.replace("**", "").strip())
    if footer:
        out.append("")
        out.extend(footer)
    return "\n".join(out).strip()


def merge_spb_into_channel(body: str, spb_text: str) -> tuple[str, set[str]]:
    spb_cat = spb_catalog_from_post(spb_text)
    today_keys = set(spb_cat.keys())
    prev_keys = _load_state()

    sections, footer = parse_channel_sections(body)
    sec_by_key = {_section_key(s.title): s for s in sections}

    for sec in sections:
        lines_map = _dedupe_section_lines(sec)
        for dkey, line in list(lines_map.items()):
            frag = _model_fragment_from_price_line(line)
            mkey = _model_only_key(sec.title, frag)
            spb_row = None
            for sr in spb_cat.values():
                if _section_key(sr["section"]) != _section_key(sec.title):
                    continue
                frag2 = re.sub(r"^iPhone\s+", "", sr["body"], flags=re.I)
                if _model_only_key(sec.title, frag2) == mkey:
                    spb_row = sr
                    break
            if not spb_row:
                if dkey in prev_keys and dkey not in today_keys:
                    del lines_map[dkey]
                continue
            cur_retail = _line_retail_price(line)
            if cur_retail is not None and cur_retail < spb_row["retail"]:
                continue
            frag2 = re.sub(r"^iPhone\s+", "", spb_row["body"], flags=re.I)
            new_dkey = channel_dedup_key(sec.title, frag2, spb_row["ctx"]) or dkey
            if new_dkey != dkey:
                del lines_map[dkey]
            lines_map[new_dkey] = format_channel_line(
                sec.title, spb_row["body"], spb_row["ctx"], spb_row["retail"]
            )

        for dkey, row in spb_cat.items():
            if _section_key(row["section"]) != _section_key(sec.title):
                continue
            exist = _find_line_key_for_spb(lines_map, sec, row)
            if exist and exist in lines_map:
                cur_retail = _line_retail_price(lines_map[exist])
                if cur_retail is not None and cur_retail < row["retail"]:
                    continue
                del lines_map[exist]
            slot = channel_dedup_key(
                sec.title,
                re.sub(r"^iPhone\s+", "", row["body"], flags=re.I),
                row["ctx"],
            )
            if not slot:
                continue
            lines_map[slot] = format_channel_line(
                sec.title, row["body"], row["ctx"], row["retail"]
            )

        ordered = sorted(
            lines_map.items(),
            key=lambda x: _line_retail_price(x[1]) or 10**9,
        )
        if _is_iphone18_section(sec.title):
            sec.lines = collapse_iphone18_us_jp_lines(
                [
                    _strip_plus_after_flag(normalize_iphone18_retail_line(ln))
                    for _, ln in ordered
                ]
            )
        else:
            sec.lines = [_strip_plus_after_flag(ln) for _, ln in ordered]

    for dkey, row in spb_cat.items():
        sk = _section_key(row["section"])
        if sk in sec_by_key:
            continue
        sec = Section(title=row["section"])
        sec.lines = [
            format_channel_line(
                row["section"], row["body"], row["ctx"], row["retail"]
            )
        ]
        sections.append(sec)
        sec_by_key[sk] = sec

    merged = _render_sections(sections, footer)
    save_spb_channel_state(today_keys)
    return merged, today_keys