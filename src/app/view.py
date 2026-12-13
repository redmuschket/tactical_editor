# -*- coding: utf-8 -*-
"""Холст схемы: подложка, зум, панорама, объекты и рубежи."""
import math
import tkinter as tk
from tkinter import font as tkfont

import icons
import render
from model import KIND_MEMBER, VEHICLE_KINDS
from theme import CANVAS_BG, DIM, SELECT, WHITE

from PIL import Image


class CanvasView(tk.Canvas):
    MIN_ZOOM = 0.02
    MAX_ZOOM = 12.0

    def __init__(self, master, app, **kw):
        super().__init__(master, bg=CANVAS_BG, highlightthickness=0, bd=0, **kw)
        self.app = app
        self.photo = None
        self._photo_small = None
        self._small_scale = 1.0
        self.zoom = 1.0
        self.ox = 0.0
        self.oy = 0.0
        self.pending = None
        self.hover_id = None
        self._tk_photo = None
        self._view_key = None
        self._fonts = {}
        self._icon_cache = {}
        self._drag = None
        self._pan = None
        self._lmb = None
        self._fit_pending = True

        self.bind("<Configure>", self._on_configure)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Double-Button-1>", self._on_double)
        self.bind("<ButtonPress-2>", self._on_pan_start)
        self.bind("<B2-Motion>", self._on_pan)
        self.bind("<ButtonRelease-2>", self._on_pan_end)
        self.bind("<ButtonPress-3>", self._on_right)
        self.bind("<MouseWheel>", self._on_wheel)
        self.bind("<Motion>", self._on_motion)
        self.bind("<Leave>", self._on_leave)

    # ------------------------------------------------------------------
    def to_screen(self, x, y):
        return self.ox + x * self.zoom, self.oy + y * self.zoom

    def to_image(self, sx, sy):
        return (sx - self.ox) / self.zoom, (sy - self.oy) / self.zoom

    def image_size(self):
        if self.photo is None:
            return None
        return self.photo.width, self.photo.height

    def center_point(self):
        return self.to_image(self.winfo_width() / 2, self.winfo_height() / 2)

    def clamp_point(self, x, y):
        size = self.image_size()
        if size is None:
            return x, y
        w, h = size
        return min(max(x, 0), w), min(max(y, 0), h)

    # ------------------------------------------------------------------
    def set_photo(self, image):
        self.photo = image
        self._tk_photo = None
        self._view_key = None
        self._fit_pending = True
        # уменьшенная копия: при сильном отдалении не режем и не масштабируем
        # многомегапиксельную картинку целиком (иначе лаги на каждом зуме)
        self._photo_small = None
        self._small_scale = 1.0
        if image is not None:
            w, h = image.size
            limit = 2048
            if max(w, h) > limit:
                scale = limit / max(w, h)
                size = (max(1, int(w * scale)), max(1, int(h * scale)))
                self._photo_small = image.resize(size, Image.LANCZOS)
                self._small_scale = self._photo_small.width / w
        self.update_idletasks()
        self.fit()
        self.after(40, self.fit)

    def fit(self):
        w, h = self.image_size() or (0, 0)
        cw, ch = self.winfo_width(), self.winfo_height()
        if cw < 10 or ch < 10:
            self._fit_pending = True
            self.after(40, self.fit)
            return
        self._fit_pending = False
        if not w or not h:
            self.zoom = 1.0
            self.ox = self.oy = 0.0
            self.redraw()
            return
        self.zoom = min(cw / w, ch / h) * 0.97
        self.ox = (cw - w * self.zoom) / 2
        self.oy = (ch - h * self.zoom) / 2
        self.redraw()

    def zoom_at(self, factor, sx=None, sy=None):
        if sx is None:
            sx, sy = self.winfo_width() / 2, self.winfo_height() / 2
        new_zoom = min(self.MAX_ZOOM, max(self.MIN_ZOOM, self.zoom * factor))
        if abs(new_zoom - self.zoom) < 1e-9:
            return
        ix, iy = self.to_image(sx, sy)
        self.zoom = new_zoom
        self.ox = sx - ix * self.zoom
        self.oy = sy - iy * self.zoom
        self.redraw()

    def zoom_by(self, factor):
        self.zoom_at(factor)

    def set_zoom(self, zoom):
        self.zoom_at(zoom / self.zoom)

    # ------------------------------------------------------------------
    # рисование
    # ------------------------------------------------------------------
    def redraw(self):
        self.delete("all")
        self._draw_background()
        for area in self.app.scheme.areas:
            self._draw_area(area)
        for marker in self.app.scheme.markers:
            if marker.data.get("defense"):
                self._draw_prim_list(render.defense_geometry(marker))
        for marker in self.app.scheme.markers:
            sectors = marker.data.get("sectors", [])
            if not sectors:
                continue
            dim = self.hover_id is not None and marker.id != self.hover_id
            for sector in sectors:
                self._draw_prim_list(
                    render.sector_geometry(marker, sector, dim=dim))
        for marker in self.app.scheme.markers:
            self._draw_marker(marker)

        self._draw_selection()
        self._draw_preview()
        self._update_cursor()

    def _draw_background(self):
        if self.photo is None:
            cw, ch = self.winfo_width(), self.winfo_height()
            self.create_text(cw / 2, ch / 2,
                             text="Ctrl+O — открыть картинку\n"
                                  "Ctrl+V — вставить из буфера",
                             fill=DIM, justify="center",
                             font=("Segoe UI", 11))
            return

        w, h = self.photo.size
        cw, ch = max(self.winfo_width(), 1), max(self.winfo_height(), 1)
        x0 = max(0.0, -self.ox / self.zoom)
        y0 = max(0.0, -self.oy / self.zoom)
        x1 = min(float(w), (cw - self.ox) / self.zoom)
        y1 = min(float(h), (ch - self.oy) / self.zoom)
        if x1 <= x0 or y1 <= y0:
            return

        tw = max(1, int(round((x1 - x0) * self.zoom)))
        th = max(1, int(round((y1 - y0) * self.zoom)))
        use_small = (self._photo_small is not None
                     and (x1 - x0) > self._photo_small.width)
        key = (round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1),
               tw, th, use_small)
        if key != self._view_key or self._tk_photo is None:
            if use_small:
                scale = self._small_scale
                box = (int(x0 * scale), int(y0 * scale),
                       int(x1 * scale) + 1, int(y1 * scale) + 1)
                crop = self._photo_small.crop(box)
            else:
                crop = self.photo.crop((int(x0), int(y0),
                                        int(x1) + 1, int(y1) + 1))
            crop = crop.resize((tw, th), Image.BILINEAR)
            from PIL import ImageTk
            self._tk_photo = ImageTk.PhotoImage(crop)
            self._view_key = key
        self.create_image(self.ox + x0 * self.zoom, self.oy + y0 * self.zoom,
                          anchor="nw", image=self._tk_photo)

    def _font(self, px):
        px = max(6, int(px))
        f = self._fonts.get(px)
        if f is None:
            f = tkfont.Font(root=self, family="Segoe UI", size=-px,
                            weight="bold")
            self._fonts[px] = f
        return f

    # --- рубежи -------------------------------------------------------
    def _draw_area(self, area):
        fills, lines = render.area_geometry(area)
        for prim in fills:
            pts = []
            for x, y in prim[1]:
                pts.extend(self.to_screen(x, y))
            if len(pts) >= 6:
                self.create_polygon(*pts, fill="#cf6b6b", outline="",
                                    stipple="gray12")
        self._draw_prim_list(lines)
        if self.app.sel_area_id == area.id:
            for x, y in area.front + area.back:
                sx, sy = self.to_screen(x, y)
                self.create_oval(sx - 4, sy - 4, sx + 4, sy + 4,
                                 outline=SELECT, width=2)

    # --- значки -------------------------------------------------------
    def _draw_marker(self, marker):
        prims, _bbox = render.body_geometry(marker)
        self._draw_prim_list(prims)

    def _icon_photo(self, name, color, height, angle):
        key = (name, color, int(height), round(angle, 1))
        cached = self._icon_cache.get(key)
        if cached is None:
            from PIL import ImageTk
            image = icons.icon(name, color, int(height), angle)
            cached = ImageTk.PhotoImage(image)
            self._icon_cache[key] = cached
        return cached

    def _draw_prim_list(self, prims):
        for prim in prims:
            kind = prim[0]
            if kind == "line":
                pts = []
                for x, y in prim[1]:
                    pts.extend(self.to_screen(x, y))
                if len(pts) < 4:
                    continue
                width = max(1, int(round(prim[2] * self.zoom)))
                if prim[4]:
                    self.create_line(*pts, fill=prim[3], width=width,
                                     dash=(6, 4))
                else:
                    self.create_line(*pts, fill=prim[3], width=width,
                                     capstyle="round", joinstyle="round")
            elif kind == "poly":
                pts = []
                for x, y in prim[1]:
                    pts.extend(self.to_screen(x, y))
                if len(pts) < 6:
                    continue
                self.create_polygon(*pts, fill=prim[2] or "",
                                    outline=prim[3] or "",
                                    width=max(0, int(round(prim[4] * self.zoom))))
            elif kind == "oval":
                x0, y0 = self.to_screen(prim[1][0], prim[1][1])
                x1, y1 = self.to_screen(prim[1][2], prim[1][3])
                self.create_oval(x0, y0, x1, y1, fill=prim[2] or "",
                                 outline=prim[3] or "",
                                 width=max(1, int(round(prim[4] * self.zoom))))
            elif kind == "text":
                sx, sy = self.to_screen(prim[1][0], prim[1][1])
                px = max(6, int(round(prim[3] * self.zoom)))
                self.create_text(sx, sy, text=prim[2], fill=prim[4],
                                 font=("Segoe UI", -px, "bold"),
                                 anchor=self._anchor(prim[5]))
            elif kind == "icon":
                name, center, height, angle, color = prim[1:]
                screen_h = max(4, int(round(height * self.zoom)))
                photo = self._icon_photo(name, color, screen_h, angle)
                sx, sy = self.to_screen(*center)
                self.create_image(sx, sy, image=photo, anchor="center")

    @staticmethod
    def _anchor(name):
        return {"ma": "n", "mm": "center", "la": "nw", "lm": "w"}.get(name, "n")

    # --- выделение ----------------------------------------------------
    def _draw_selection(self):
        marker = self.app.scheme.find(self.app.sel_id) if self.app.sel_id else None
        if marker is None:
            return
        _prims, bbox = render.body_geometry(marker)
        x0, y0 = self.to_screen(bbox[0], bbox[1])
        x1, y1 = self.to_screen(bbox[2], bbox[3])
        if marker.kind == KIND_MEMBER:
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            rx, ry = (x1 - x0) / 2 + 6, (y1 - y0) / 2 + 6
            self.create_oval(cx - rx, cy - ry, cx + rx, cy + ry,
                             outline=SELECT, width=2, dash=(5, 3))
        else:
            self.create_rectangle(x0 - 4, y0 - 4, x1 + 4, y1 + 4,
                                  outline=SELECT, width=2, dash=(5, 3))

    # --- предпросмотр рубежа ------------------------------------------
    def _draw_preview(self):
        app = self.app
        points = list(app.draw_front)
        current = app.draw_back if app.draw_mode == "back" else points
        if app.draw_mode is None:
            return
        all_pts = points + current
        for x, y in all_pts:
            sx, sy = self.to_screen(x, y)
            self.create_oval(sx - 3, sy - 3, sx + 3, sy + 3, fill=SELECT,
                             outline="")
        if len(points) > 1:
            pts = []
            for x, y in render.smooth(points):
                pts.extend(self.to_screen(x, y))
            self.create_line(*pts, fill="#c62828", width=4)
        if len(current) > 1:
            pts = []
            for x, y in render.smooth(current):
                pts.extend(self.to_screen(x, y))
            self.create_line(*pts, fill="#c62828", width=1, dash=(6, 4))
        if points:
            sx, sy = self.to_screen(*points[0])
            self.create_oval(sx - 8, sy - 8, sx + 8, sy + 8,
                             outline=SELECT, width=2, dash=(3, 2))

    # --- попадание ----------------------------------------------------
    def hit(self, sx, sy):
        ix, iy = self.to_image(sx, sy)
        for marker in reversed(self.app.scheme.markers):
            _prims, bbox = render.body_geometry(marker)
            if (bbox[0] - 4 / self.zoom <= ix <= bbox[2] + 4 / self.zoom
                    and bbox[1] - 4 / self.zoom <= iy <= bbox[3] + 4 / self.zoom):
                return marker
        return None

    def hit_area(self, sx, sy):
        ix, iy = self.to_image(sx, sy)
        for area in reversed(self.app.scheme.areas):
            polygon = render.smooth(area.front) + render.smooth(area.back or [])
            if len(polygon) >= 3 and _inside(ix, iy, polygon):
                return area
        return None

    # ------------------------------------------------------------------
    # события
    # ------------------------------------------------------------------
    def _on_configure(self, _event):
        if self._fit_pending:
            self.fit()
        else:
            self.redraw()

    def _on_press(self, event):
        self.focus_set()
        if self.app.draw_mode is not None:
            ix, iy = self.to_image(event.x, event.y)
            self.app.add_draw_point(ix, iy)
            return
        if self.pending is not None:
            kind, label = self.pending
            ix, iy = self.to_image(event.x, event.y)
            ix, iy = self.clamp_point(ix, iy)
            self.app.place_marker(kind, label, ix, iy)
            return

        marker = self.hit(event.x, event.y)
        if marker is None:
            # пустое место: тянем карту левой кнопкой, а по клику выбираем рубеж
            self._lmb = {"x": event.x, "y": event.y, "ox": self.ox,
                         "oy": self.oy, "moved": False}
            self.configure(cursor="fleur")
            return
        self.app.select(marker.id)
        ix, iy = self.to_image(event.x, event.y)
        self._drag = {
            "snapshot": self.app.scheme.snapshot(),
            "marker": marker,
            "dx": marker.x - ix,
            "dy": marker.y - iy,
            "moved": False,
        }

    def _on_drag(self, event):
        if self._lmb is not None:
            dx = event.x - self._lmb["x"]
            dy = event.y - self._lmb["y"]
            if abs(dx) > 2 or abs(dy) > 2:
                self._lmb["moved"] = True
            self.ox = self._lmb["ox"] + dx
            self.oy = self._lmb["oy"] + dy
            self.redraw()
            return
        if self._drag is None:
            return
        marker = self._drag["marker"]
        ix, iy = self.to_image(event.x, event.y)
        nx, ny = marker.x, marker.y
        marker.x, marker.y = self.clamp_point(ix + self._drag["dx"],
                                              iy + self._drag["dy"])
        if (marker.x, marker.y) != (nx, ny):
            self._drag["moved"] = True
            self.redraw()
            self.app.show_coords(marker.x, marker.y)
            self.app.refresh_selection_info()

    def _on_release(self, event):
        if self._lmb is not None:
            if not self._lmb["moved"]:
                area = self.hit_area(event.x, event.y)
                self.app.select_area(area.id if area else None)
            self._lmb = None
            self._update_cursor()
            return
        if self._drag is not None:
            if self._drag["moved"]:
                self.app.commit_drag(self._drag["snapshot"])
            self._drag = None

    def _on_double(self, event):
        marker = self.hit(event.x, event.y)
        if marker is not None:
            self.app.select(marker.id)
            self.app.focus_label()

    def _on_pan_start(self, event):
        self._pan = (event.x, event.y, self.ox, self.oy)
        self.configure(cursor="fleur")

    def _on_pan(self, event):
        if self._pan is None:
            return
        x0, y0, ox0, oy0 = self._pan
        self.ox = ox0 + (event.x - x0)
        self.oy = oy0 + (event.y - y0)
        self.redraw()

    def _on_pan_end(self, _event):
        self._pan = None
        self._update_cursor()

    def _on_wheel(self, event):
        factor = 1.15 ** (event.delta / 120.0)
        self.zoom_at(factor, event.x, event.y)
        self.app.show_zoom()

    def _on_right(self, event):
        marker = self.hit(event.x, event.y)
        if marker is not None:
            self.app.select(marker.id)
            self.app.marker_menu(event.x_root, event.y_root, marker)
            return
        area = self.hit_area(event.x, event.y)
        if area is not None:
            self.app.select_area(area.id)
            self.app.area_menu(event.x_root, event.y_root)

    def _on_motion(self, event):
        if self._drag is not None:
            return
        ix, iy = self.to_image(event.x, event.y)
        self.app.show_coords(ix, iy)
        marker = self.hit(event.x, event.y)
        hover = marker.id if (marker is not None and marker.data.get("sectors")) else None
        if hover != self.hover_id:
            self.hover_id = hover
            self.redraw()
        self._update_cursor(event.x, event.y)

    def _on_leave(self, _event=None):
        if self.hover_id is not None:
            self.hover_id = None
            self.redraw()
        self.app.clear_coords()

    def _update_cursor(self, x=None, y=None):
        if self.pending is not None or self.app.draw_mode is not None:
            self.configure(cursor="crosshair")
        elif x is not None and self.hit(x, y) is not None:
            self.configure(cursor="hand2")
        else:
            self.configure(cursor="")

    # ------------------------------------------------------------------
    def start_place(self, kind, label):
        self.pending = (kind, label)
        self.configure(cursor="crosshair")

    def cancel_place(self):
        self.pending = None
        self.configure(cursor="")


def _inside(x, y, polygon):
    """Точка внутри многоугольника (алгоритм трассировки луча)."""
    inside = False
    n = len(polygon)
    j = n - 1
    for i in range(n):
        xi, yi = polygon[i]
        xj, yj = polygon[j]
        if ((yi > y) != (yj > y)) and (
                x < (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi):
            inside = not inside
        j = i
    return inside
