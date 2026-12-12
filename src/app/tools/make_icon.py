# -*- coding: utf-8 -*-
"""Иконка приложения: карта + красный кружок и флажок КНП.

Запуск:  python code\\tactical_editor\\src\\app\\tools\\make_icon.py
Результат: src/app/assets/app_icon.png и app_icon.ico
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

APP = Path(__file__).resolve().parents[1]
ASSETS = APP / "assets"
ASSETS.mkdir(parents=True, exist_ok=True)

RED = "#c62828"
WHITE = "#ffffff"


def font(px):
    for name in (r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\segoeuib.ttf"):
        if Path(name).is_file():
            return ImageFont.truetype(name, px)
    return ImageFont.load_default()


def draw_icon(size=256):
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    k = size / 256

    d.rounded_rectangle([6 * k, 6 * k, 250 * k, 250 * k], radius=44 * k,
                        fill="#f2f0e5", outline="#d5cfbc", width=max(2, int(5 * k)))

    grid = "#dedac9"
    for i in range(1, 4):
        d.line([(6 * k + i * 61 * k, 6 * k), (6 * k + i * 61 * k, 250 * k)],
               fill=grid, width=max(1, int(2 * k)))
        d.line([(6 * k, 6 * k + i * 61 * k), (250 * k, 6 * k + i * 61 * k)],
               fill=grid, width=max(1, int(2 * k)))

    d.ellipse([14 * k, 128 * k, 108 * k, 222 * k], fill="#bcd3a6")
    d.line([(14 * k, 196 * k), (120 * k, 214 * k), (250 * k, 190 * k)],
           fill="#b9dcee", width=max(3, int(10 * k)))

    cx, cy, r = 86 * k, 150 * k, 50 * k
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=RED, outline=WHITE,
              width=max(2, int(8 * k)))
    text = "КО"
    f = font(int(38 * k))
    box = d.textbbox((0, 0), text, font=f)
    d.text((cx - (box[2] - box[0]) / 2, cy - (box[3] - box[1]) / 2 - box[1]),
           text, font=f, fill=WHITE)

    pole_x = 176 * k
    d.line([(pole_x, 206 * k), (pole_x, 56 * k)], fill=RED,
           width=max(3, int(10 * k)))
    d.rectangle([176 * k, 56 * k, 246 * k, 98 * k], fill=RED, outline=WHITE,
                width=max(2, int(4 * k)))
    f2 = font(int(22 * k))
    box = d.textbbox((0, 0), "КНП", font=f2)
    d.text((211 * k - (box[2] - box[0]) / 2,
            77 * k - (box[3] - box[1]) / 2 - box[1]), "КНП", font=f2, fill=WHITE)
    return im


icon = draw_icon(256)
icon.save(ASSETS / "app_icon.png")
icon.save(ASSETS / "app_icon.ico",
          sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64),
                 (128, 128), (256, 256)])
print("saved:", ASSETS / "app_icon.png", ASSETS / "app_icon.ico")
