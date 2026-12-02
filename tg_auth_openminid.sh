#!/bin/bash
# One-time: authorize @openminid for PriceSpb (run on wp-server).
set -euo pipefail
cd /root/deviceme-enrich
set -a
. secrets/env
set +a
export TG_PROXY="${TG_PROXY:-socks5://127.0.0.1:9050}"
export TG_SESSION_PATH=/root/price_bot/openminid
export PRICESPB_SESSION=/root/price_bot/openminid
exec ./venv/bin/python tg_auth.py "$@"