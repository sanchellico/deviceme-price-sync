"""Telegram channel IDs for DeviceMe retail price posts."""

# Retail price channel (final marked-up prices)
DEST_ID = -1004367295800

# Fixed message IDs (fallback; auto-discovery overrides when stale)
MSG_IPHONE_17 = 67
MSG_IPHONE_16 = 66
MSG_IPHONE_18 = 116
MSG_IPHONE_15 = 65
MSG_IPHONE_13_14 = 63

# Also scan these if primary IDs fail
MSG_IPHONE_IDS = [116, 67, 66, 68, 65, 63]

# Apple Watch
MSG_WATCH_SE_S10_S11 = 55
MSG_WATCH_ULTRA = 56
MSG_WATCH_IDS = [55, 56]

# Other categories (for later)
MSG_IPAD = 59
MSG_AIRPODS = 61
MSG_MAC = 64
MSG_OTHER_IDS = [MSG_IPAD, MSG_AIRPODS, MSG_MAC]
