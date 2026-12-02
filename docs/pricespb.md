# PriceSpb → канал и сайт

## Доступ

Канал должен быть в диалогах Telethon-сессии (`price_updater_session` / `@deviceme_ru` или отдельная сессия `@openminid`).

В `/root/deviceme-enrich/secrets/env`:

```bash
PRICESPB_CHANNEL=-1002589331721      # numeric id (канал без @username)

### Формат строк PriceSpb
- Секции: `iPhone 18 Pro`, `iPhone Duo` и т.д.
- Строка: `18 Pro 256 black eSim-110200🇺🇸` или `Duo 256 night sky-194000`
- `⛔️` / пустая цена после `-` — пропуск
- Канал: merge в msg iPhone 18 — **ниже цена побеждает**, ключи только-SPbed на след. день убираются (`state/spb_channel_keys.json`)
- Сайт: `spb-` SKU, owned-OOS если нет в завтрашнем прайсе, на карточках не-SPbed цена снижается если SPb дешевле
PRICESPB_SESSION=/root/price_bot/openminid   # сессия @openminid (не .session в значении)
export TG_PROXY=socks5://127.0.0.1:9050
```

### Первичная авторизация @openminid (один раз на wp-server)

```bash
ssh wp-server
cd /root/deviceme-enrich
./tg_auth_openminid.sh send-code --phone +7XXXXXXXXXX
./tg_auth_openminid.sh sign-in --phone +7XXXXXXXXXX --code 12345
# при 2FA: добавить --password '...'
```

Проверка:

```bash
source secrets/env
export TG_PROXY=socks5://127.0.0.1:9050
./venv/bin/python -c "
import asyncio
from pricespb_common import fetch_latest_pricespb_post
print(asyncio.run(fetch_latest_pricespb_post()))
"
```

## Поведение

- **Сайт:** `sync_pricespb_apple.py` — как Nikita, SKU `spb-…`, state `state/spb_owned_ids.json`.
- **«Прайс не актуален»** в конце поста → синк пропускается, OOS не трогаем; в канале блок PriceSpb снимается (`publish_pricespb_quiet.py`).
- **Крон:** оба шага с `|| echo ... (non-fatal)` — не краснят job.

## Крон публикации

`update_channel.sh` вызывает `publish_pricespb_quiet.py` после Duo / до AirPods.

## Ручной прогон

```bash
cd /root/deviceme-enrich && source secrets/env
./venv/bin/python sync_pricespb_apple.py --dry-run
./venv/bin/python publish_pricespb_quiet.py
```