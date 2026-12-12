# -*- coding: utf-8 -*-
"""Геометрия тактических знаков и экспорт схемы в PNG.

Все фигуры считаются в координатах картинки. Одни и те же примитивы рисует
холст (Tk) и экспорт (Pillow), поэтому картинка в окне совпадает с PNG.
"""
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

import icons
from model import (KIND_ATTACK, KIND_FNP, KIND_KNP, KIND_LANDMARK,
                   KIND_PATROL, KIND_MEMBER, ROLE_GLYPHS, SIDE_COLORS,
                   TEXT_COLOR, VEHICLE_KINDS)

WHITE = "#ffffff"
RED = SIDE_COLORS["ally"]
BLUE = SIDE_COLORS["enemy"]
GRID = "#e8ecf1"

_FONT_CACHE = {}
_FONT_FILES = [
    r"C:\Windows\Fonts\arialbd.ttf",
    r"C:\Windows\Fonts\segoeuib.ttf",
    r"C:\Windows\Fonts\arial.ttf",
]


def font(px: int):
    px = max(6, int(px))
    cached = _FONT_CACHE.get(px)
    if cached is not None:
        return cached
    loaded = None
    for name in _FONT_FILES:
        if Path(name).is_file():
            try:
                loaded = ImageFont.truetype(name, px)
                break
            except OSError:
                continue
    if loaded is None:
        try:
            loaded = ImageFont.load_default(size=px)
        except TypeError:
            loaded = ImageFont.load_default()
    _FONT_CACHE[px] = loaded
    return loaded


def measure(text: str, px: int):
    if not text:
        return 0, 0
    box = font(px).getbbox(text)
    return box[2] - box[0], box[3] - box[1]


def color_of(marker) -> str:
    return SIDE_COLORS.get(marker.side, RED)


def direction(deg: float):
    rad = math.radians(deg)
    return math.sin(rad), -math.cos(rad)


def point_at(x, y, deg, dist):
    dx, dy = direction(deg)
    return x + dx * dist, y + dy * dist


def smooth(points, samples: int = 12):
    """Сглаженная кривая (Catmull-Rom) по точкам — скруглённые углы."""
    pts = [(float(p[0]), float(p[1])) for p in points]
    if len(pts) < 3:
        return pts
    ext = [pts[0]] + pts + [pts[-1]]
    out = []
    for i in range(1, len(ext) - 2):
        p0, p1, p2, p3 = ext[i - 1], ext[i], ext[i + 1], ext[i + 2]
        for s in range(samples):
            t = s / samples
            t2, t3 = t * t, t * t * t
            out.append((
                0.5 * (2 * p1[0] + (-p0[0] + p2[0]) * t
                       + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2
                       + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3),
                0.5 * (2 * p1[1] + (-p0[1] + p2[1]) * t
                       + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2
                       + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3),
            ))
    out.append(pts[-1])
    return out


# ----------------------------------------------------------------------
# боец отделения
# ----------------------------------------------------------------------
def member_font_px(label: str, radius: float) -> int:
    if not label:
        return int(max(6, radius))
    px = int(max(8, radius * 1.25))
    while px > 6:
        w, h = measure(label, px)
        if w <= radius * 1.45 and h <= radius * 1.40:
            return px
        px -= 1
    return 6


def member_geometry(x, y, size, label, color=RED):
    r = max(3.0, size)
    width = max(2.0, r * 0.15)
    glyph = ROLE_GLYPHS.get(label, "none")
    prims = [
        ("oval", (x - r, y - r, x + r, y + r), WHITE, color, width),
    ]

    def line(pts):
        prims.append(("line", pts, width, color, False))

    if glyph == "line":
        line([(x, y - 1.45 * r), (x, y - r)])
    elif glyph == "arrow":
        line([(x, y - 1.30 * r), (x, y - r)])
        prims.append(("poly", [(x, y - 2.25 * r),
                               (x - 0.33 * r, y - 1.30 * r),
                               (x + 0.33 * r, y - 1.30 * r)], color, None, 0))
    elif glyph == "wheels":
        rc = 0.17 * r
        for shift in (-0.85, -0.28, 0.28, 0.85):
            cx, cy = x + shift * r, y + 1.02 * r
            prims.append(("oval", (cx - rc, cy - rc, cx + rc, cy + rc),
                          None, color, max(2.0, width * 0.8)))
    elif glyph == "mg":
        line([(x, y - 1.45 * r), (x, y - r)])
        line([(x, y + r), (x, y + 1.50 * r)])
        line([(x - 0.72 * r, y + 1.50 * r), (x + 0.72 * r, y + 1.50 * r)])
        line([(x - 0.72 * r, y + 1.50 * r), (x - 0.72 * r, y + 1.20 * r)])
        line([(x + 0.72 * r, y + 1.50 * r), (x + 0.72 * r, y + 1.20 * r)])
    elif glyph == "bipod":
        line([(x, y - 1.45 * r), (x, y - r)])
        line([(x, y + r), (x, y + 1.55 * r)])
        line([(x, y + 1.55 * r), (x - 0.55 * r, y + 2.15 * r)])
        line([(x, y + 1.55 * r), (x + 0.55 * r, y + 2.15 * r)])

    if label:
        prims.append(("text", (x, y), label, member_font_px(label, r),
                      TEXT_COLOR, "mm"))
    bbox = (x - r, y - 2.3 * r, x + r, y + 2.2 * r)
    return prims, bbox


# ----------------------------------------------------------------------
# КНП: треугольник, стойка и засечки уровня
# ----------------------------------------------------------------------
def knp_geometry(x, y, size, level="squad", label="", color=RED):
    s = max(4.0, size)
    w = max(2.0, s * 0.16)
    prims = [
        ("poly", [(x, y - 1.35 * s), (x - 1.15 * s, y + 0.9 * s),
                  (x + 1.15 * s, y + 0.9 * s)], None, color, w),
        ("line", [(x, y - 1.35 * s), (x, y - 3.0 * s)], w, color, False),
    ]
    if level == "platoon":
        prims.append(("line", [(x - 0.6 * s, y - 2.65 * s),
                               (x + 0.6 * s, y - 2.65 * s)], w, color, False))
        prims.append(("line", [(x - 0.6 * s, y - 2.05 * s),
                               (x + 0.6 * s, y - 2.05 * s)], w, color, False))
    else:
        prims.append(("line", [(x - 0.6 * s, y - 2.2 * s),
                               (x + 0.6 * s, y - 2.2 * s)], w, color, False))
    if label:
        prims.append(("text", (x, y + 1.05 * s), label, max(9, 0.55 * s),
                      TEXT_COLOR, "ma"))
    bbox = (x - 1.3 * s, y - 3.1 * s, x + 1.3 * s, y + 1.9 * s)
    return prims, bbox


# ----------------------------------------------------------------------
# ориентир
# ----------------------------------------------------------------------
def landmark_geometry(x, y, size, data, color=RED):
    s = max(6.0, size)
    number = str(data.get("number", "1"))
    name = str(data.get("name", ""))
    distance = str(data.get("distance", ""))
    top = f"Ор. {number}" + (f" ({name})" if name else "")
    px = max(9, int(s * 0.8))
    prims = [("text", (x, y - 0.9 * s), top, px, TEXT_COLOR, "ma")]
    line_y = y + 0.15 * s
    prims.append(("line", [(x - 1.25 * s, line_y), (x + 1.25 * s, line_y)],
                  max(1.5, s * 0.08), TEXT_COLOR, False))
    if distance:
        prims.append(("text", (x, y + 0.45 * s), f"{distance} м",
                      max(9, int(s * 0.75)), TEXT_COLOR, "ma"))
    bbox = (x - 1.4 * s, y - 1.5 * s, x + 1.4 * s, y + 1.28 * s)
    return prims, bbox


# ----------------------------------------------------------------------
# направление атаки: фигурная скобка со стрелкой
# ----------------------------------------------------------------------
def attack_geometry(x, y, size, angle=0.0, color=BLUE, span=1.5):
    """Фигурная скобка со стрелкой. ``span`` тянет скобку по длине,
    не меняя толщину линий и размер самой стрелки."""
    s = max(6.0, size)
    h = 1.7 * s * max(0.4, float(span))
    b = 0.55 * s
    ctrl = [(x + b, y - h), (x - b, y - 0.85 * h), (x - b, y - 0.3 * h),
            (x - 1.6 * b, y), (x - b, y + 0.3 * h), (x - b, y + 0.85 * h),
            (x + b, y + h)]
    brace = smooth(ctrl, 12)
    width = max(2.0, s * 0.16)
    prims = [("line", brace, width, color, False)]
    shaft_start = (x - 1.6 * b, y)
    shaft_end = (x - 2.4 * b - 0.9 * s, y)
    prims.append(("line", [shaft_start, shaft_end], width, color, False))
    head = (shaft_end[0] - 0.55 * s, y)
    prims.append(("poly", [(head[0], y), (shaft_end[0] + 0.1 * s, y - 0.42 * s),
                           (shaft_end[0] + 0.1 * s, y + 0.42 * s)],
                  color, None, 0))

    if abs(angle) > 0.1:
        prims = rotate_prims(prims, (x, y), angle)
    bbox = (x - 3.4 * s, y - h - 0.5 * s, x + 1.0 * s, y + h + 0.5 * s)
    return prims, bbox


# ----------------------------------------------------------------------
# передовой наблюдательный пункт и патруль
# ----------------------------------------------------------------------
def fnp_geometry(x, y, size, label="", color=RED):
    s = max(5.0, size)
    w = max(2.0, s * 0.15)
    prims = [
        ("poly", [(x, y - 1.15 * s), (x - 1.1 * s, y + 0.95 * s),
                  (x + 1.1 * s, y + 0.95 * s)], None, color, w),
        ("oval", (x - 0.32 * s, y - 0.05 * s, x + 0.32 * s, y + 0.6 * s),
         None, color, w),
    ]
    if label:
        prims.append(("text", (x, y + 1.15 * s), label, max(9, 0.55 * s),
                      TEXT_COLOR, "ma"))
    bbox = (x - 1.2 * s, y - 1.3 * s, x + 1.2 * s, y + 1.9 * s)
    return prims, bbox


def _arrow_head(prims, tip, direction, size, color):
    """Треугольная стрелка на конце дуги (направление — касательная)."""
    dx, dy = direction
    norm = math.hypot(dx, dy) or 1.0
    dx, dy = dx / norm, dy / norm
    px, py = -dy, dx
    base = (tip[0] - dx * size, tip[1] - dy * size)
    left = (base[0] + px * size * 0.62, base[1] + py * size * 0.62)
    right = (base[0] - px * size * 0.62, base[1] - py * size * 0.62)
    prims.append(("poly", [tip, left, right], color, None, 0))


def patrol_geometry(x, y, size, label="", color=RED):
    """Патруль: полый круг в центре и два дуговых «крючка»-стрелки,
    направленных в противоположные стороны; прямых линий нет."""
    s = max(5.0, size)
    w = max(2.0, s * 0.15)
    ring = 0.42 * s
    radius = 1.02 * s
    prims = [("oval", (x - ring, y - ring, x + ring, y + ring),
              None, color, w)]

    for start, end in ((188, 352), (8, 172)):
        points = []
        for step in range(start, end + 1, 4):
            a = math.radians(step)
            points.append((x + radius * math.cos(a), y + radius * math.sin(a)))
        prims.append(("line", points, w, color, False))
        a = math.radians(end)
        tangent = (-math.sin(a), math.cos(a))
        _arrow_head(prims, points[-1], tangent, s * 0.55, color)

    if label:
        prims.append(("text", (x, y + radius + 0.55 * s), label,
                      max(9, 0.55 * s), TEXT_COLOR, "ma"))
    bbox = (x - radius - 0.8 * s, y - radius - 0.8 * s,
            x + radius + 0.8 * s, y + radius + 1.1 * s)
    return prims, bbox


# ----------------------------------------------------------------------
# оборона и секторы огня
# ----------------------------------------------------------------------
def defense_geometry(marker, color=None):
    s = marker.size
    color = color or color_of(marker)
    angle = float(marker.data.get("defense_angle", 90.0))
    radius = s * 2.4
    prims = []
    w = max(2.0, s * 0.14)

    arc = []
    for step in range(0, 181, 6):
        a = angle - 90 + step
        arc.append(point_at(marker.x, marker.y, a, radius))
    prims.append(("line", arc, w, color, False))

    tooth = s * 0.55
    for step in range(0, 181, 18):
        a = angle - 90 + step
        base = point_at(marker.x, marker.y, a, radius)
        tip = point_at(marker.x, marker.y, a, radius + tooth)
        prims.append(("line", [base, tip], w * 0.9, color, False))
    return prims


def sector_geometry(marker, sector, color=None, dim=False):
    color = color or color_of(marker)
    if dim:
        color = "#d9a7a7" if marker.side == "ally" else "#a9bfe0"
    s = marker.size
    axis = marker.angle + float(sector.get("rot", 0.0))
    left = float(sector.get("left", 35.0))
    right = float(sector.get("right", 35.0))
    length = float(sector.get("length", max(60.0, s * 6)))
    near = s * 0.55
    extra = bool(sector.get("extra"))
    w = max(1.5, s * (0.10 if extra else 0.13))

    nl = point_at(marker.x, marker.y, axis - left, near)
    nr = point_at(marker.x, marker.y, axis + right, near)
    fl = point_at(marker.x, marker.y, axis - left, length)
    fr = point_at(marker.x, marker.y, axis + right, length)
    return [
        ("line", [nl, fl], w, color, extra),
        ("line", [nr, fr], w, color, extra),
        ("line", [fl, fr], w, color, extra),
    ]


def rotate_prims(prims, center, angle):
    """Повернуть примитивы вокруг точки (текст не поворачиваем)."""
    cx, cy = center
    rad = math.radians(angle)
    cos_a, sin_a = math.cos(rad), math.sin(rad)

    def turn(pt):
        x, y = pt[0] - cx, pt[1] - cy
        return (cx + x * cos_a - y * sin_a, cy + x * sin_a + y * cos_a)

    out = []
    for prim in prims:
        kind = prim[0]
        if kind == "line":
            out.append(("line", [turn(p) for p in prim[1]], prim[2], prim[3],
                        prim[4]))
        elif kind == "poly":
            out.append(("poly", [turn(p) for p in prim[1]], prim[2], prim[3],
                        prim[4]))
        elif kind == "oval":
            x0, y0, x1, y1 = prim[1]
            corners = [turn((x0, y0)), turn((x1, y0)), turn((x1, y1)),
                       turn((x0, y1))]
            xs = [p[0] for p in corners]
            ys = [p[1] for p in corners]
            out.append(("oval", (min(xs), min(ys), max(xs), max(ys)),
                        prim[2], prim[3], prim[4]))
        else:
            out.append(prim)
    return out


# ----------------------------------------------------------------------
# рубеж обороны
# ----------------------------------------------------------------------
def area_geometry(area):
    """Примитивы рубежа: заливка, толстая линия с зубчиками, тонкая тыльная."""
    front = smooth(area.front) if len(area.front) > 1 else list(area.front)
    back = smooth(area.back) if len(area.back) > 1 else list(area.back)
    if not front:
        return [], [], []

    size = max(1.0, area.size)
    thick = max(4.0, size * 1.15)
    tooth_len = size * 1.8
    spacing = max(12.0, size * 2.6)
    color = RED

    fills = []
    polygon = list(front)
    if back:
        polygon += list(back)
    fills.append(("fill", polygon, (198, 40, 40, 64)))

    lines = [("line", front, thick, color, False)]
    if back:
        lines.append(("line", back, max(1.5, size * 0.22), color, False))
    elif len(front) > 1:
        lines.append(("line", [front[-1], front[0]],
                      max(1.5, size * 0.22), color, False))

    # зубчики по фронту
    if len(front) > 2:
        side = 1 if area.teeth_side >= 0 else -1
        total = 0.0
        next_at = spacing
        for i in range(1, len(front)):
            x0, y0 = front[i - 1]
            x1, y1 = front[i]
            seg = math.hypot(x1 - x0, y1 - y0)
            while total + seg >= next_at and seg > 0.01:
                t = (next_at - total) / seg
                px, py = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
                tx, ty = (x1 - x0) / seg, (y1 - y0) / seg
                nx, ny = -ty * side, tx * side
                lines.append(("line", [(px, py),
                                       (px + nx * tooth_len, py + ny * tooth_len)],
                              max(2.0, size * 0.5), color, False))
                next_at += spacing
            total += seg
    return fills, lines


# ----------------------------------------------------------------------
# отрисовка в PNG
# ----------------------------------------------------------------------
def _dash_segments(points, dash=12.0, gap=8.0):
    """Нарезать ломаную на штрихи для пунктира."""
    segments = []
    for i in range(len(points) - 1):
        x0, y0 = points[i]
        x1, y1 = points[i + 1]
        length = math.hypot(x1 - x0, y1 - y0)
        if length < 0.01:
            continue
        ux, uy = (x1 - x0) / length, (y1 - y0) / length
        pos = 0.0
        while pos < length:
            end = min(pos + dash, length)
            segments.append(((x0 + ux * pos, y0 + uy * pos),
                             (x0 + ux * end, y0 + uy * end)))
            pos += dash + gap
    return segments


def _draw_prim(draw: ImageDraw.ImageDraw, prim) -> None:
    kind = prim[0]
    if kind == "line":
        pts, width, color, dashed = prim[1], prim[2], prim[3], prim[4]
        line_width = max(1, int(round(width)))
        if dashed:
            for a, b in _dash_segments(pts, 12.0, 8.0):
                draw.line([a, b], fill=color, width=line_width)
        else:
            draw.line(pts, fill=color, width=line_width, joint="curve")
    elif kind == "poly":
        pts, fill, outline, width = prim[1], prim[2], prim[3], prim[4]
        draw.polygon(pts, fill=fill, outline=outline,
                     width=max(0, int(round(width))))
    elif kind == "oval":
        draw.ellipse(prim[1], fill=prim[2], outline=prim[3],
                     width=max(1, int(round(prim[4]))))
    elif kind == "text":
        (x, y), text, px, color, anchor = prim[1], prim[2], prim[3], prim[4], prim[5]
        draw.text((x, y), text, font=font(px), fill=color, anchor=anchor)


def body_geometry(marker):
    """Примитивы самого значка (без секторов и обороны)."""
    color = color_of(marker)
    kind = marker.kind
    if kind == KIND_MEMBER:
        return member_geometry(marker.x, marker.y, marker.size, marker.label,
                               color)
    if kind == KIND_KNP:
        return knp_geometry(marker.x, marker.y, marker.size,
                            marker.data.get("level", "squad"),
                            marker.label, color)
    if kind == KIND_LANDMARK:
        return landmark_geometry(marker.x, marker.y, marker.size,
                                 marker.data, color)
    if kind == KIND_ATTACK:
        return attack_geometry(marker.x, marker.y, marker.size, marker.angle,
                               color, marker.data.get("span", 1.5))
    if kind == KIND_FNP:
        return fnp_geometry(marker.x, marker.y, marker.size, marker.label,
                            color)
    if kind == KIND_PATROL:
        return patrol_geometry(marker.x, marker.y, marker.size, marker.label,
                               color)
    if kind in VEHICLE_KINDS:
        height = marker.size * 2.2
        bbox = (marker.x - marker.size * 1.4, marker.y - height / 2,
                marker.x + marker.size * 1.4, marker.y + height / 2)
        return [("icon", kind, (marker.x, marker.y), height, marker.angle,
                 color)], bbox
    return [], (marker.x - 5, marker.y - 5, marker.x + 5, marker.y + 5)


def render_export(background, markers, areas=None, fallback=(1600, 1000)):
    """Собрать PNG: подложка, рубежи, секторы и значки."""
    if background is None:
        image = empty_canvas(*fallback)
    else:
        image = background.convert("RGB").copy()

    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    for area in areas or []:
        fills, _lines = area_geometry(area)
        for prim in fills:
            odraw.polygon(prim[1], fill=prim[2])
    image = Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")
    draw = ImageDraw.Draw(image)

    for area in areas or []:
        _fills, lines = area_geometry(area)
        for prim in lines:
            _draw_prim(draw, prim)

    for marker in markers:
        if marker.data.get("defense"):
            for prim in defense_geometry(marker):
                _draw_prim(draw, prim)
    for marker in markers:
        for sector in marker.data.get("sectors", []):
            for prim in sector_geometry(marker, sector):
                _draw_prim(draw, prim)

    for marker in markers:
        prims, _bbox = body_geometry(marker)
        for prim in prims:
            if prim[0] == "icon":
                _name, center, height, angle, color = prim[1:]
                icon = icons.icon(_name, color, int(height), angle)
                image.paste(icon, (int(center[0] - icon.width / 2),
                                   int(center[1] - icon.height / 2)), icon)
            else:
                _draw_prim(draw, prim)
    return image


def empty_canvas(width: int = 1600, height: int = 1000) -> Image.Image:
    im = Image.new("RGB", (max(200, width), max(200, height)), WHITE)
    draw = ImageDraw.Draw(im)
    for x in range(0, im.width, 100):
        draw.line([(x, 0), (x, im.height)], fill=GRID, width=1)
    for y in range(0, im.height, 100):
        draw.line([(0, y), (im.width, y)], fill=GRID, width=1)
    return im
