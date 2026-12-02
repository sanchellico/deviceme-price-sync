"""Shared Telegram Bot API helpers for DeviceMe channel → WooCommerce price sync."""
from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
log = logging.getLogger("channel_sync")

WP_DOCKER = os.environ.get("WP_DOCKER", "deviceme-wp")
# Service channel for temporary copy/delete while reading price posts (not personal chat).
DUMP_CHAT_ID = int(os.environ.get("TG_DUMP_CHAT_ID", "-1004387129714"))
TG_PROXY_BASE = os.environ.get(
    "TELEGRAM_API_BASE", "https://tg-proxy.sanchellico.workers.dev/bot"
).rstrip("/")
UA = "Mozilla/5.0 DeviceMeChannelSync/1.0"

PRICE_RE = re.compile(
    r"(?:[\U0001F1E0-\U0001F1FF]{2}|[\s—–-])"
    r"\s*"
    r"(\d{1,3}[.\s]\d{3}|\d{5,6})"
    r"(?:\s*(?:₽|руб\.?))?\s*$",
    re.I,
)


def load_bot_token() -> str:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if token:
        return token
    for path in (
        Path("/root/avito-bot/.env"),
        Path("/root/seo-indexing/secrets/env"),
        SCRIPT_DIR / "secrets" / "env",
    ):
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("TELEGRAM_BOT_TOKEN="):
                return line.split("=", 1)[1].strip().strip("'\"")
    raise SystemExit("TELEGRAM_BOT_TOKEN not found")


def tg_api(token: str, method: str, **params) -> dict:
    url = f"{TG_PROXY_BASE}{token}/{method}"
    data = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None}).encode()
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        raise RuntimeError(f"Telegram HTTP {e.code}: {body[:300]}") from e


def fetch_channel_message_text(token: str, dest_id: int, message_id: int) -> str:
    """Read channel post via forward to service dump chat, then delete copy."""
    res = tg_api(
        token,
        "forwardMessage",
        chat_id=DUMP_CHAT_ID,
        from_chat_id=dest_id,
        message_id=message_id,
        disable_notification="true",
    )
    if not res.get("ok"):
        desc = res.get("description", "")
        if "protected content" in desc.lower():
            raise SystemExit(
                "Channel Protect Content is ON — turn it off for Deviceme.ru_ price"
            )
        raise RuntimeError(f"forwardMessage #{message_id}: {desc}")
    msg = res.get("result") or {}
    text = msg.get("text") or msg.get("caption") or ""
    mid = msg.get("message_id")
    if mid:
        try:
            tg_api(token, "deleteMessage", chat_id=DUMP_CHAT_ID, message_id=mid)
        except Exception as e:
            log.warning("cleanup deleteMessage failed: %s", e)
    if not text:
        raise RuntimeError(f"Message #{message_id} empty")
    return text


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
    if 3_000 <= val <= 2_000_000:
        return val
    return None


def extract_price_from_line(line: str) -> tuple[str, int | None]:
    clean = line.replace("**", "")
    m = PRICE_RE.search(clean)
    if not m:
        nums = list(re.finditer(r"\b(\d{1,3}[.\s]\d{3}|\d{4,6})\b", clean))
        if not nums:
            return line.strip(), None
        m = nums[-1]
    price = parse_price_token(m.group(1))
    model = clean[: m.start()].strip()
    model = re.sub(r"[\U0001F1E0-\U0001F1FF]{2}", "", model)
    model = re.sub(r"\s+", " ", model).strip(" -—|")
    return model, price


def docker_exec(cmd: str, timeout: int = 180) -> str:
    result = subprocess.run(
        f"docker exec {WP_DOCKER} {cmd}",
        shell=True,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip())
    return result.stdout.strip()


def get_wp_products(php_name: str) -> list[dict]:
    php = SCRIPT_DIR / php_name
    subprocess.run(
        ["docker", "cp", str(php), f"{WP_DOCKER}:/tmp/{php_name}"],
        check=True,
        timeout=30,
    )
    out = docker_exec(f"wp eval-file /tmp/{php_name} --allow-root")
    return json.loads(out)


def apply_product_sync(payload: dict, dry_run: bool, tag: str) -> dict:
    local_path = SCRIPT_DIR / f"{tag}_sync_payload.json"
    local_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    if dry_run:
        return {
            "dry_run": True,
            "created": len(payload.get("create", [])),
            "updated": len(payload.get("update", [])),
            "outofstock": len(payload.get("outofstock", [])),
        }
    payload_path = f"/tmp/{tag}_sync_payload.json"
    subprocess.run(
        ["docker", "cp", str(local_path), f"{WP_DOCKER}:{payload_path}"],
        check=True,
        timeout=30,
    )
    apply_php = SCRIPT_DIR / "wp_apply_product_sync.php"
    subprocess.run(
        ["docker", "cp", str(apply_php), f"{WP_DOCKER}:/tmp/wp_apply_product_sync.php"],
        check=True,
        timeout=30,
    )
    out = subprocess.run(
        [
            "docker",
            "exec",
            "-e",
            f"SYNC_PAYLOAD_FILE={payload_path}",
            WP_DOCKER,
            "wp",
            "eval-file",
            "/tmp/wp_apply_product_sync.php",
            "--allow-root",
        ],
        capture_output=True,
        text=True,
        timeout=180,
    )
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip() or out.stdout.strip())
    docker_exec("wp cache flush --allow-root", timeout=60)
    return json.loads(out.stdout.strip())


def merge_by_key(items: list[dict]) -> dict[str, dict]:
    catalog: dict[str, dict] = {}
    for item in items:
        key = item["match_key"]
        cur = catalog.get(key)
        if not cur or item["price"] < cur["price"]:
            catalog[key] = item
    return catalog


def build_price_updates(
    catalog: dict[str, dict],
    wp_products: list[dict],
    key_fn,
    category_id: int,
    *,
    create_missing: bool = False,
    outofstock_missing: bool = False,
    managed_key_fn=None,
    format_create_item=None,
) -> dict:
    """Match channel catalog to WP products; optionally create/OOS MacBook gaps.

    managed_key_fn(key) -> bool: which keys participate in create/OOS (MacBook only).
    format_create_item(item) -> dict: build WooCommerce create payload from channel item.
    """
    wp_by_key: dict[str, list[dict]] = {}
    wp_key_by_id: dict[int, str] = {}
    for p in wp_products:
        key = key_fn(p["name"])
        if not key:
            continue
        wp_by_key.setdefault(key, []).append(p)
        wp_key_by_id[p["id"]] = key

    used: set[int] = set()
    updates: list[dict] = []
    matched = 0
    matched_catalog_keys: set[str] = set()

    for key, item in catalog.items():
        cands = [p for p in wp_by_key.get(key, []) if p["id"] not in used]
        if not cands:
            log.warning("No WP match for %s (%s)", key, item["source_line"][:90])
            continue
        wp = sorted(cands, key=lambda x: x["id"])[0]
        used.add(wp["id"])
        matched += 1
        matched_catalog_keys.add(key)

        upd: dict = {"id": wp["id"]}
        changed = False
        if int(wp.get("price") or 0) != item["price"]:
            upd["price"] = item["price"]
            changed = True
        if wp.get("stock_status") != "instock":
            upd["stock_status"] = "instock"
            changed = True
        if changed:
            updates.append(upd)

    create: list[dict] = []
    if create_missing:
        for key, item in catalog.items():
            if key in matched_catalog_keys:
                continue
            if managed_key_fn and not managed_key_fn(key):
                continue
            if format_create_item:
                create.append(format_create_item(item))
            else:
                create.append(
                    {
                        "name": item["name"],
                        "price": item["price"],
                    }
                )

    outofstock: list[int] = []
    if outofstock_missing:
        for p in wp_products:
            if p["id"] in used:
                continue
            key = wp_key_by_id.get(p["id"]) or key_fn(p["name"])
            if not key:
                continue
            if managed_key_fn and not managed_key_fn(key):
                continue
            if p.get("stock_status") == "outofstock":
                continue
            outofstock.append(p["id"])

    log.info(
        "Matched %d / %d channel keys; create=%d update=%d outofstock=%d",
        matched,
        len(catalog),
        len(create),
        len(updates),
        len(outofstock),
    )
    return {
        "category_id": category_id,
        "create": create,
        "update": sorted(updates, key=lambda x: x["id"]),
        "outofstock": outofstock,
    }
