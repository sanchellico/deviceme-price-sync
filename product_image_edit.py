#!/usr/bin/env python3
"""Prepare product photos: remove white backdrop, transparent square canvas."""
from __future__ import annotations

import io
from pathlib import Path
from urllib.request import Request, urlopen

from PIL import Image, ImageOps

CANVAS_SIZE = 1200
MARGIN_RATIO = 0.04
WHITE_THRESHOLD = 248
BG_COLOR = (255, 255, 255)


def _load_image(source: str | Path | bytes) -> Image.Image:
    if isinstance(source, bytes):
        return Image.open(io.BytesIO(source))
    path = Path(source)
    if path.is_file():
        return Image.open(path)
    url = str(source)
    req = Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; DeviceMeBot/1.0)"})
    with urlopen(req, timeout=45) as resp:
        return Image.open(io.BytesIO(resp.read()))


def remove_white_background(img: Image.Image, threshold: int = WHITE_THRESHOLD) -> Image.Image:
    """Turn near-white pixels transparent (removes pitergsm white box around product)."""
    rgba = img.convert("RGBA")
    pixels = rgba.load()
    w, h = rgba.size
    for y in range(h):
        for x in range(w):
            r, g, b, a = pixels[x, y]
            if r >= threshold and g >= threshold and b >= threshold:
                pixels[x, y] = (255, 255, 255, 0)
    return rgba


def trim_transparent(img: Image.Image, pad: int = 2) -> Image.Image:
    bbox = img.getbbox()
    if not bbox:
        return img
    l, t, r, b = bbox
    l = max(0, l - pad)
    t = max(0, t - pad)
    r = min(img.size[0], r + pad)
    b = min(img.size[1], b + pad)
    return img.crop((l, t, r, b))


def fit_on_transparent_canvas(
    img: Image.Image,
    *,
    canvas_size: int = CANVAS_SIZE,
    margin_ratio: float = MARGIN_RATIO,
) -> Image.Image:
    """Center product on square transparent canvas (like legacy deviceme PNGs)."""
    img = ImageOps.exif_transpose(img)
    if img.mode != "RGBA":
        img = img.convert("RGBA")

    max_dim = max(1, int(canvas_size * (1 - 2 * margin_ratio)))
    w, h = img.size
    scale = min(max_dim / w, max_dim / h)
    new_w = max(1, int(w * scale))
    new_h = max(1, int(h * scale))
    resized = img.resize((new_w, new_h), Image.Resampling.LANCZOS)

    canvas = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
    x = (canvas_size - new_w) // 2
    y = (canvas_size - new_h) // 2
    canvas.paste(resized, (x, y), resized)
    return canvas


def prepare_product_image(
    source: str | Path | bytes,
    dest: str | Path,
    *,
    canvas_size: int = CANVAS_SIZE,
    margin_ratio: float = MARGIN_RATIO,
    white_threshold: int = WHITE_THRESHOLD,
) -> Path:
    img = _load_image(source)
    img = remove_white_background(img, white_threshold)
    img = trim_transparent(img)
    out = fit_on_transparent_canvas(img, canvas_size=canvas_size, margin_ratio=margin_ratio)
    dest_path = Path(dest)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    out.save(dest_path, format="PNG", optimize=True)
    return dest_path
