#!/bin/bash
# WooCommerce price sync (every 5h). iPhone: AMT priority via price_bot.
set -euo pipefail
set -a
. /root/deviceme-enrich/secrets/env
set +a
cd /root/deviceme-enrich
VENV=./venv/bin/python
# iPhone: retail channel is AMT-first (merge_iphone.py); push those prices to WC
$VENV sync_iphone_prices.py --apply >> /var/log/iphone_price_sync.log 2>&1
$VENV sync_watch_prices.py --apply >> /var/log/watch_price_sync.log 2>&1
$VENV sync_other_prices.py --category all --apply >> /var/log/other_price_sync.log 2>&1
# Nikita’s Apple availability — best-effort; must not fail iPhone/watch/other cron
export TG_PROXY="${TG_PROXY:-socks5://127.0.0.1:9050}"
$VENV sync_nikita_apple.py --apply >> /var/log/nikita_apple_sync.log 2>&1 \
  || echo "$(date -u) - Nikita sync failed (non-fatal)" >> /var/log/nikita_apple_sync.log
# PriceSpb (СПб) — best-effort; empty/stale channel must not fail cron
$VENV sync_pricespb_apple.py --apply >> /var/log/pricespb_sync.log 2>&1 \
  || echo "$(date -u) - PriceSpb sync failed (non-fatal)" >> /var/log/pricespb_sync.log
