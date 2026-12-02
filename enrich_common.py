"""Shared WooCommerce enrichment helpers."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from iphone_matching import normalize_wp_product_name

WP_DOCKER = "deviceme-wp"
SCRIPT_DIR = Path(__file__).resolve().parent


def is_managed_iphone(name: str) -> bool:
    """iPhone 16/17 lines synced from Telegram (aw-store enrichment)."""
    low = normalize_wp_product_name(name).lower()
    if not low.startswith("iphone"):
        return False
    return bool(re.search(r"\biphone\s+(1[678]e?|1[78]\s+air)\b", low))


def is_enrichable_iphone(name: str) -> bool:
    """Any iPhone in catalog that can receive specs from external sources."""
    return normalize_wp_product_name(name).lower().startswith("iphone")


def needs_enrichment(wp: dict, force: bool) -> bool:
    if force:
        return True
    desc = (wp.get("description") or "").strip()
    short = (wp.get("short_description") or "").strip()
    if "dm-specs" in desc and "Актуальная цена" not in short:
        return False
    return True


def docker_exec(cmd: str, timeout: int = 120, env: dict | None = None) -> str:
    env_parts = ""
    if env:
        env_parts = " ".join(f"-e {k}={v}" for k, v in env.items()) + " "
    result = subprocess.run(
        f"docker exec {env_parts}{WP_DOCKER} {cmd}",
        shell=True,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip())
    return result.stdout.strip()


def get_wp_iphone_products() -> list[dict]:
    subprocess.run(
        f"docker cp {SCRIPT_DIR}/wp_products_iphone.php {WP_DOCKER}:/tmp/wp_products_iphone.php",
        shell=True,
        check=True,
        timeout=30,
    )
    out = docker_exec("wp eval-file /tmp/wp_products_iphone.php --allow-root")
    return json.loads(out)


def get_wp_category_products(php_filename: str, docker_tmp_name: str) -> list[dict]:
    subprocess.run(
        f"docker cp {SCRIPT_DIR}/{php_filename} {WP_DOCKER}:/tmp/{docker_tmp_name}",
        shell=True,
        check=True,
        timeout=30,
    )
    out = docker_exec(f"wp eval-file /tmp/{docker_tmp_name} --allow-root")
    return json.loads(out)


def get_wp_mac_products() -> list[dict]:
    return get_wp_category_products("wp_products_mac.php", "wp_products_mac.php")


def get_wp_watch_products() -> list[dict]:
    return get_wp_category_products("wp_products_watch.php", "wp_products_watch.php")


def get_wp_airpods_products() -> list[dict]:
    return get_wp_category_products("wp_products_airpods.php", "wp_products_airpods.php")


def get_wp_ipad_products() -> list[dict]:
    return get_wp_category_products("wp_products_ipad.php", "wp_products_ipad.php")


def apply_updates(
    updates: list[dict],
    payload_name: str = "enrich_payload.json",
    category_id: int = 16,
) -> dict:
    payload = {
        "category_id": category_id,
        "create": [],
        "update": updates,
        "outofstock": [],
    }
    payload_path = f"/tmp/{payload_name}"
    local_payload = SCRIPT_DIR / payload_name
    local_payload.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    subprocess.run(
        f"docker cp {local_payload} {WP_DOCKER}:{payload_path}",
        shell=True,
        check=True,
        timeout=30,
    )
    apply_php = SCRIPT_DIR / "wp_apply_product_sync.php"
    subprocess.run(
        f"docker cp {apply_php} {WP_DOCKER}:/tmp/wp_apply_product_sync.php",
        shell=True,
        check=True,
        timeout=30,
    )
    out = docker_exec(
        "wp eval-file /tmp/wp_apply_product_sync.php --allow-root",
        timeout=300,
        env={"SYNC_PAYLOAD_FILE": payload_path},
    )
    return json.loads(out)
