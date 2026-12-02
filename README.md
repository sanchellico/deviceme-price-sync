# DeviceMe — синхронизация цен в Telegram

Скрипты на `wp-server` в `/root/deviceme-enrich/`: цены с WordPress (WooCommerce) → посты в канале.

## Деплой

```bash
# на сервере
cd /root/deviceme-enrich
source secrets/env   # не в git
./sync_all_prices.sh
```

## Локально

- `tg_auth.py` — один раз получить `secrets/telegram.session`, затем `scp` на сервер.
- `sync_*_prices.py`, `wp_products_*.php` — вызываются cron/systemd на wp-server.

Секреты: каталог `secrets/` (см. `.gitignore`).