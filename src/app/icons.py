# -*- coding: utf-8 -*-
"""Значки техники и оружия.

Маски вырезаны из сборника условных обозначений (только контур, без номеров),
поэтому значок красится в цвет стороны: свой — красный, противник — синий.
"""
from pathlib import Path

from PIL import Image

SYMBOLS_DIR = Path(__file__).with_name("assets") / "symbols"
_MASKS = {}

NAMES = ("tank", "bmp", "btr", "car", "mg", "rpg")


def color_tuple(color: str):
    color = color.lstrip("#")
    return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4))


def mask(name: str) -> Image.Image:
    """Чёрно-белая маска значка (alpha)."""
    if name not in _MASKS:
        path = SYMBOLS_DIR / f"{name}.png"
        image = Image.open(path).convert("RGBA")
        _MASKS[name] = image.getchannel("A")
    return _MASKS[name]


def icon(name: str, color: str, height: int, angle: float = 0.0) -> Image.Image:
    """Цветной значок нужной высоты, повёрнутый на ``angle`` градусов."""
    alpha = mask(name)
    height = max(6, int(height))
    width = max(4, round(alpha.width * height / alpha.height))
    resized = alpha.resize((width, height), Image.LANCZOS)
    image = Image.new("RGBA", (width, height), color_tuple(color))
    image.putalpha(resized)
    if abs(angle) > 0.1:
        image = image.rotate(-angle, expand=True, resample=Image.BICUBIC)
    return image
