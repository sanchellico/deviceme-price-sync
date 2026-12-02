"""Fixed Telegram channel message IDs for Deviceme price channel."""

# BIGBAG OPT / Гига Опт — глобально отключён из парсинга
BIGBAG_ID = -1001561197447
USE_BIGBAG = False


async def empty_bigbag_messages():
    """Async iterator used when USE_BIGBAG is False."""
    if False:
        yield None


DEST_ID = -1004367295800
CHANNEL_LINK = "https://t.me/c/4367295800"

MSG_WATCH_SE_S10_S11 = 55
MSG_WATCH_MAIN = 55
MSG_WATCH_ULTRA = 56
MSG_WATCH_IDS = [55, 56]
MSG_IPAD = 59
MSG_IPAD_2 = 57
MSG_MAC = 64           # MacBook (migrated from 111; was iPhone 14)
MSG_AIRPODS = 61
MSG_DYSON = 62
MSG_RAYBAN = 117
MSG_PAYMENT = 69
MSG_IPHONE_17 = 67
MSG_IPHONE_16 = 66
MSG_IPHONE_18 = 116
MSG_IPHONE_DUO = MSG_IPHONE_18
MSG_IPHONE_13_14 = 63
MSG_IPHONE_15 = 65
MSG_IPHONE_IDS = [116, 67, 66, 68, 65, 63]
MSG_UCENKA = 91
MSG_MENU = 95
MSG_OTHER_IDS = [MSG_IPAD, MSG_AIRPODS, MSG_MAC]

# АйДаСервис — канал запчастей / витрина iPhone
PARTS_CHANNEL_ID = -1001931122451
PARTS_CHANNEL_LINK = "https://t.me/c/1931122451"
PARTS_MSG_MENU = 33
PARTS_MSG_IPHONE_STOCK = 5
PARTS_MSG_JCID = 6
PARTS_MSG_DISPLAY = 7
PARTS_MSG_BODY = 8
PARTS_MSG_BOARD_SWAP = 9
PARTS_MSG_CAMERA = 10
PARTS_MSG_BATTERY = 11
PARTS_MSG_BOARD_WORK = 13
PARTS_MSG_FLEX = 24

# Б/у iPhone — источник лотов
TECHNICA_APPLE_CHANNEL = "technica_Apple"