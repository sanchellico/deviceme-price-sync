"""Optional Telegram proxy from TG_PROXY env (required on blocked hosts)."""
from __future__ import annotations

import os
from urllib.parse import urlparse


def telethon_proxy():
    """
    TG_PROXY examples:
      socks5://127.0.0.1:1080
      socks5://user:pass@host:1080
      http://host:8080
      mtproxy://host:443?secret=ee...
    """
    raw = os.environ.get("TG_PROXY", "").strip()
    if not raw:
        return None

    if raw.startswith("mtproxy://"):
        # mtproxy://host:443?secret=hexsecret
        parsed = urlparse(raw)
        host = parsed.hostname
        port = parsed.port or 443
        secret = ""
        if parsed.query:
            for part in parsed.query.split("&"):
                if part.startswith("secret="):
                    secret = part.split("=", 1)[1]
        if not host or not secret:
            raise ValueError("mtproxy URL needs host and ?secret=")
        return ("mtproxy", host, port, secret)

    parsed = urlparse(raw)
    scheme = (parsed.scheme or "socks5").lower()
    host = parsed.hostname
    port = parsed.port
    if not host or not port:
        raise ValueError(f"Invalid TG_PROXY: {raw}")
    user = parsed.username or None
    password = parsed.password or None
    if scheme in ("socks5", "socks4"):
        return (scheme, host, port, True, user, password)
    if scheme in ("http", "https"):
        return (scheme, host, port, True, user, password)
    raise ValueError(f"Unsupported proxy scheme: {scheme}")
