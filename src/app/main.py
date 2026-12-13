# -*- coding: utf-8 -*-
"""Тактический редактор: подложка, знаки, секторы и рубежи обороны."""
import copy
import os
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import model
import render
import theme
from model import (KIND_ATTACK, KIND_FNP, KIND_KNP, KIND_LANDMARK,
                   KIND_MEMBER, KIND_PATROL, KIND_TITLES, MAX_LABEL, ROLES,
                   SECTOR_KINDS, SIDE_ENEMY, SIGN_PALETTE, TEXT_KINDS,
                   VEHICLE_PALETTE, VEHICLE_KINDS, Scheme, load_scheme,
                   save_scheme)
from view import CanvasView

MIN_W, MIN_H = 1180, 740
REFERENCE = Path(__file__).with_name("assets") / "reference.png"


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        theme.build_style()

        self.scheme = Scheme()
        self.scheme_path = None
        self.bg = None
        self.bg_path = ""
        self.dirty = False
        self.sel_id = None
        self.sel_area_id = None
        self.pending = None
        self.draw_mode = None
        self.draw_front = []
        self.draw_back = []
        self.undo_stack = []
        self.redo_stack = []
        self._last_dir = str(Path.home() / "Downloads")

        self._build_window()
        self._build_menu()
        self._build_toolbar()
        self._build_body()
        self._build_status()
        self._bind_keys()

        self.refresh_all()
        self.update_title()

    # ------------------------------------------------------------------
    # окно
    # ------------------------------------------------------------------
    def _build_window(self):
        root = self.root
        root.title(theme.WINDOW_TITLE)
        root.configure(bg=theme.APP_BG)
        root.minsize(MIN_W, MIN_H)
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        w, h = min(1500, sw - 60), min(950, sh - 60)
        root.geometry(f"{w}x{h}+{max((sw - w) // 2, 0)}+{max((sh - h) // 2, 0)}")
        root.rowconfigure(1, weight=1)
        root.columnconfigure(0, weight=1)

    def _build_menu(self):
        bar = tk.Menu(self.root)
        file_menu = tk.Menu(bar, tearoff=0)
        file_menu.add_command(label="Открыть картинку…", accelerator="Ctrl+O",
                              command=self.open_image_dialog)
        file_menu.add_command(label="Вставить из буфера", accelerator="Ctrl+V",
                              command=self.paste_image)
        file_menu.add_separator()
        file_menu.add_command(label="Открыть схему…", accelerator="Ctrl+Shift+O",
                              command=self.open_scheme_dialog)
        file_menu.add_command(label="Сохранить", accelerator="Ctrl+S",
                              command=self.save_scheme)
        file_menu.add_command(label="Сохранить как…",
                              command=lambda: self.save_scheme(save_as=True))
        file_menu.add_separator()
        file_menu.add_command(label="Экспорт PNG…", accelerator="Ctrl+E",
                              command=self.export_png)
        file_menu.add_separator()
        file_menu.add_command(label="Новая схема", command=self.new_scheme)
        file_menu.add_command(label="Выход", command=self.on_close)
        bar.add_cascade(label="Файл", menu=file_menu)

        edit_menu = tk.Menu(bar, tearoff=0)
        edit_menu.add_command(label="Отменить", accelerator="Ctrl+Z",
                              command=self.undo)
        edit_menu.add_command(label="Вернуть", accelerator="Ctrl+Y",
                              command=self.redo)
        edit_menu.add_separator()
        edit_menu.add_command(label="Дублировать", accelerator="Ctrl+D",
                              command=self.duplicate_selected)
        edit_menu.add_command(label="Удалить", accelerator="Delete",
                              command=self.delete_selected)
        edit_menu.add_separator()
        edit_menu.add_command(label="Снять выделение", accelerator="Esc",
                              command=lambda: self.select(None))
        bar.add_cascade(label="Правка", menu=edit_menu)

        view_menu = tk.Menu(bar, tearoff=0)
        view_menu.add_command(label="Вписать в окно", accelerator="F",
                              command=self.fit_view)
        view_menu.add_command(label="Масштаб 100%", accelerator="Ctrl+0",
                              command=lambda: self.view.set_zoom(1.0))
        view_menu.add_command(label="Приблизить", command=lambda: self.view.zoom_by(1.25))
        view_menu.add_command(label="Отдалить", command=lambda: self.view.zoom_by(0.8))
        bar.add_cascade(label="Вид", menu=view_menu)

        tools_menu = tk.Menu(bar, tearoff=0)
        tools_menu.add_command(label="Рубеж обороны", accelerator="R",
                              command=self.start_area)
        tools_menu.add_separator()
        tools_menu.add_command(label="Карта из мода…",
                              command=self.open_mod_map)
        bar.add_cascade(label="Инструменты", menu=tools_menu)

        help_menu = tk.Menu(bar, tearoff=0)
        help_menu.add_command(label="Условные обозначения отделения",
                              command=self.show_reference)
        help_menu.add_command(label="О программе", command=self.about)
        bar.add_cascade(label="Справка", menu=help_menu)

        self.root.config(menu=bar)

    def _build_toolbar(self):
        bar = ttk.Frame(self.root, style="Bar.TFrame", padding=(10, 8))
        bar.grid(row=0, column=0, sticky="ew")

        def button(text, command, width=None):
            btn = ttk.Button(bar, text=text, command=command,
                             style="Panel.TButton", takefocus=False)
            if width:
                btn.configure(width=width)
            btn.pack(side="left", padx=(0, 6))
            return btn

        def divider():
            tk.Frame(bar, width=1, bg=theme.LINE).pack(side="left", fill="y",
                                                       padx=8, pady=2)

        button("Картинка", self.open_image_dialog)
        button("Вставить", self.paste_image)
        divider()
        button("Сохранить", self.save_scheme)
        button("PNG", self.export_png)
        divider()
        button("−", lambda: self.view.zoom_by(0.8), width=2)
        self.zoom_label = ttk.Label(bar, text="100%", style="Lbl.TLabel",
                                    width=6, anchor="center")
        self.zoom_label.pack(side="left", padx=2)
        button("+", lambda: self.view.zoom_by(1.25), width=2)
        button("Вписать", self.fit_view)
        divider()
        button("Отменить", self.undo)
        button("Вернуть", self.redo)
        divider()
        self.area_button = button("Рубеж обороны", self.start_area)

    def _build_body(self):
        body = tk.Frame(self.root, bg=theme.APP_BG)
        body.grid(row=1, column=0, sticky="nsew")
        body.rowconfigure(0, weight=1)
        body.columnconfigure(1, weight=1)

        left = tk.Frame(body, bg=theme.PANEL_BG, width=250)
        left.grid(row=0, column=0, sticky="ns")
        left.pack_propagate(False)
        self._build_left(left)

        centre = tk.Frame(body, bg=theme.CANVAS_BG)
        centre.grid(row=0, column=1, sticky="nsew")
        centre.rowconfigure(0, weight=1)
        centre.columnconfigure(0, weight=1)
        self.view = CanvasView(centre, self)
        self.view.grid(row=0, column=0, sticky="nsew")

        right = tk.Frame(body, bg=theme.PANEL_BG, width=290)
        right.grid(row=0, column=2, sticky="ns")
        right.pack_propagate(False)
        self._build_right(right)

    # ------------------------------------------------------------------
    # левая панель
    # ------------------------------------------------------------------
    def _build_left(self, parent):
        scroller = theme.ScrollFrame(parent, bg=theme.PANEL_BG)
        scroller.pack(fill="both", expand=True)
        body = scroller.body
        pad = {"padx": 12}

        ttk.Label(body, text="ОБЪЕКТЫ", style="Group.TLabel").pack(
            anchor="w", pady=(14, 6), **pad)

        knp = tk.Button(body, text="КНП", command=lambda: self.start_place(
            KIND_KNP, ""), bg=theme.ACCENT, fg="#ffffff",
            activebackground="#a02222", activeforeground="#ffffff",
            relief="flat", font=(theme.UI_FONT, 11, "bold"), cursor="hand2",
            bd=0, pady=8)
        knp.pack(fill="x", **pad)

        head = tk.Frame(body, bg=theme.PANEL_BG)
        head.pack(fill="x", pady=(14, 4), **pad)
        ttk.Label(head, text="СОСТАВ ОТДЕЛЕНИЯ",
                  style="Group8.TLabel").pack(side="left")
        HelpDot(head, self.show_reference).pack(side="right")

        grid = tk.Frame(body, bg=theme.PANEL_BG)
        grid.pack(fill="x", **pad)
        for i in range(2):
            grid.columnconfigure(i, weight=1, uniform="role")
        self.role_buttons = {}
        for i, (label, title, _glyph) in enumerate(ROLES):
            btn = theme.chip(grid, label,
                             lambda l=label: self.start_place(KIND_MEMBER, l))
            btn.configure(width=7)
            btn.grid(row=i // 2, column=i % 2, sticky="ew", padx=(0, 4), pady=3)
            theme.Tooltip(btn, title)
            self.role_buttons[("member", label)] = btn

        ttk.Label(body, text="ТЕХНИКА И ОРУЖИЕ",
                  style="Group.TLabel").pack(anchor="w", pady=(16, 4), **pad)
        grid2 = tk.Frame(body, bg=theme.PANEL_BG)
        grid2.pack(fill="x", **pad)
        for i in range(2):
            grid2.columnconfigure(i, weight=1, uniform="veh")
        for i, (label, kind) in enumerate(VEHICLE_PALETTE):
            btn = theme.chip(grid2, label,
                             lambda k=kind: self.start_place(k, ""))
            btn.grid(row=i // 2, column=i % 2, sticky="ew", padx=(0, 4), pady=3)
            theme.Tooltip(btn, KIND_TITLES[kind].capitalize())
            self.role_buttons[(kind, "")] = btn

        ttk.Label(body, text="ЗНАКИ", style="Group.TLabel").pack(
            anchor="w", pady=(16, 4), **pad)
        grid3 = tk.Frame(body, bg=theme.PANEL_BG)
        grid3.pack(fill="x", **pad)
        grid3.columnconfigure(0, weight=1)
        for i, (label, kind) in enumerate(SIGN_PALETTE):
            btn = theme.chip(grid3, label,
                             lambda k=kind: self.start_place(k, ""))
            btn.grid(row=i, column=0, sticky="ew", pady=2)
            self.role_buttons[(kind, "")] = btn

        ttk.Label(body, text="РУБЕЖ", style="Group.TLabel").pack(
            anchor="w", pady=(16, 4), **pad)
        ttk.Button(body, text="Нарисовать рубеж",
                   style="Panel.TButton", command=self.start_area).pack(
            fill="x", **pad)

        ttk.Separator(body, orient="horizontal").pack(fill="x", pady=14, **pad)
        ttk.Label(body, text="ПОДСКАЗКИ", style="Group.TLabel").pack(
            anchor="w", pady=(0, 4), **pad)
        ttk.Label(body, justify="left", style="Dim.TLabel",
                  text="Esc — отмена\n"
                       "Delete — удалить объект\n"
                       "Ctrl+Z / Ctrl+Y — отмена\n"
                       "F — вписать картинку\n"
                       "Enter — закончить линию").pack(anchor="w", **pad)

    # ------------------------------------------------------------------
    # правая панель
    # ------------------------------------------------------------------
    def _build_right(self, parent):
        scroller = theme.ScrollFrame(parent, bg=theme.PANEL_BG)
        scroller.pack(fill="both", expand=True)
        body = scroller.body
        pad = {"padx": 12}

        ttk.Label(body, text="СВОЙСТВА", style="Group.TLabel").pack(
            anchor="w", pady=(14, 6), **pad)
        self.props_body = tk.Frame(body, bg=theme.PANEL_BG)
        self.props_body.pack(fill="x", **pad)

        ttk.Separator(body, orient="horizontal").pack(fill="x", pady=12, **pad)
        ttk.Label(body, text="ОБЪЕКТЫ НА СХЕМЕ",
                  style="Group.TLabel").pack(anchor="w", pady=(0, 6), **pad)
        self.listbox = tk.Listbox(body, activestyle="none", relief="solid",
                                  bd=1, font=(theme.UI_FONT, 9), height=10,
                                  highlightthickness=0, exportselection=False)
        self.listbox.pack(fill="x", **pad)
        self.listbox.bind("<<ListboxSelect>>", self._on_list_select)
        self._list_items = []

    def _build_status(self):
        bar = tk.Frame(self.root, bg="#f6f7f9", height=26)
        bar.grid(row=2, column=0, sticky="ew")
        bar.pack_propagate(False)
        self.status_var = tk.StringVar(value="Откройте картинку: Ctrl+O")
        ttk.Label(bar, textvariable=self.status_var,
                  style="Status.TLabel").pack(side="left", padx=12)
        self.coords_var = tk.StringVar(value="")
        ttk.Label(bar, textvariable=self.coords_var,
                  style="Status.TLabel").pack(side="right", padx=12)
        ttk.Label(bar, text="ЛКМ — двигать · колесо — зум · СКМ — панорама",
                  style="Status.TLabel").pack(side="right", padx=(12, 18))

    # ------------------------------------------------------------------
    # клавиши
    # ------------------------------------------------------------------
    def _bind_keys(self):
        r = self.root
        r.bind("<Control-o>", lambda _e: self.open_image_dialog())
        r.bind("<Control-O>", lambda _e: self.open_scheme_dialog())
        r.bind("<Control-v>", lambda _e: self.paste_image())
        r.bind("<Control-s>", lambda _e: self.save_scheme())
        r.bind("<Control-S>", lambda _e: self.save_scheme(save_as=True))
        r.bind("<Control-e>", lambda _e: self.export_png())
        r.bind("<Control-z>", lambda _e: self._hotkey(self.undo))
        r.bind("<Control-y>", lambda _e: self._hotkey(self.redo))
        r.bind("<Control-d>", lambda _e: self._hotkey(self.duplicate_selected))
        r.bind("<Delete>", lambda _e: self._hotkey(self.delete_selected))
        r.bind("<Escape>", self._on_escape)
        r.bind("<Return>", lambda _e: self._hotkey(self._on_enter))
        r.bind("<KP_Enter>", lambda _e: self._hotkey(self._on_enter))
        r.bind("<f>", lambda _e: self._hotkey(self.fit_view))
        r.bind("<F>", lambda _e: self._hotkey(self.fit_view))
        r.bind("<r>", lambda _e: self._hotkey(self.start_area))
        r.bind("<R>", lambda _e: self._hotkey(self.start_area))
        r.bind("<Control-0>", lambda _e: self._hotkey(lambda: self.view.set_zoom(1.0)))
        r.bind("<plus>", lambda _e: self._hotkey(lambda: self.view.zoom_by(1.25)))
        r.bind("<KP_Add>", lambda _e: self._hotkey(lambda: self.view.zoom_by(1.25)))
        r.bind("<minus>", lambda _e: self._hotkey(lambda: self.view.zoom_by(0.8)))
        r.bind("<KP_Subtract>", lambda _e: self._hotkey(lambda: self.view.zoom_by(0.8)))
        r.protocol("WM_DELETE_WINDOW", self.on_close)

    def _is_typing(self):
        widget = self.root.focus_get()
        return isinstance(widget, (tk.Entry, ttk.Entry, tk.Text,
                                   ttk.Combobox, tk.Spinbox))

    def _hotkey(self, action):
        if self._is_typing():
            return
        action()

    def _on_escape(self, _event=None):
        if self.draw_mode is not None:
            self.cancel_draw()
        elif self.pending is not None:
            self.cancel_place()
        else:
            self.select(None)

    def _on_enter(self):
        if self.draw_mode == "front":
            self.finish_front()
        elif self.draw_mode == "back":
            self.finish_area()

    # ------------------------------------------------------------------
    # выделение
    # ------------------------------------------------------------------
    def select(self, marker_id):
        self.sel_id = marker_id
        self.sel_area_id = None
        self.view.redraw()
        self.refresh_props()
        self.refresh_list_selection()

    def select_area(self, area_id):
        self.sel_area_id = area_id
        self.sel_id = None
        self.view.redraw()
        self.refresh_props()
        self.refresh_list_selection()

    def clear_selection(self):
        self.sel_id = None
        self.sel_area_id = None

    # ------------------------------------------------------------------
    # свойства
    # ------------------------------------------------------------------
    def refresh_all(self):
        self.refresh_props()
        self.refresh_list()
        self.refresh_list_selection()
        self.show_zoom()

    def refresh_props(self):
        for child in self.props_body.winfo_children():
            child.destroy()

        if self.sel_area_id is not None:
            area = self.scheme.find_area(self.sel_area_id)
            if area is not None:
                self._area_props(area)
                return
        marker = self.scheme.find(self.sel_id) if self.sel_id else None
        if marker is not None:
            self._marker_props(marker)
            return
        ttk.Label(self.props_body, text="Выберите объект на схеме",
                  style="Dim.TLabel").pack(anchor="w")

    def _small(self, parent, text, value, apply, frm=None, to=None, inc=1,
               width=6, is_float=True):
        row = tk.Frame(parent, bg=theme.PANEL_BG)
        row.pack(fill="x", pady=2)
        ttk.Label(row, text=text, style="Lbl.TLabel", width=16).pack(side="left")
        var = tk.StringVar(value=str(value))
        spin = tk.Spinbox(row, from_=frm, to=to, increment=inc,
                          textvariable=var, width=width, font=(theme.UI_FONT, 9),
                          relief="solid", bd=1, justify="center")
        spin.pack(side="right")

        def commit(_event=None):
            try:
                if not spin.winfo_exists():
                    return
                number = float(str(var.get()).replace(",", "."))
            except (ValueError, tk.TclError):
                return
            if not is_float:
                number = int(round(number))
            self.change(lambda: apply(number))

        spin.configure(command=commit)
        spin.bind("<Return>", commit)
        spin.bind("<FocusOut>", commit)
        return spin

    def _entry(self, parent, text, value, apply, width=18):
        row = tk.Frame(parent, bg=theme.PANEL_BG)
        row.pack(fill="x", pady=2)
        ttk.Label(row, text=text, style="Lbl.TLabel", width=16).pack(side="left")
        var = tk.StringVar(value=str(value))
        entry = tk.Entry(row, textvariable=var, width=width,
                         font=(theme.UI_FONT, 9), relief="solid", bd=1)
        entry.pack(side="right", fill="x", expand=True)

        def commit(_event=None):
            try:
                if not entry.winfo_exists():
                    return
            except tk.TclError:
                return
            self.change(lambda: apply(var.get()))

        entry.bind("<Return>", commit)
        entry.bind("<FocusOut>", commit)
        return entry

    def _check(self, parent, text, value, apply, refresh=False):
        var = tk.BooleanVar(value=bool(value))
        cb = ttk.Checkbutton(
            parent, text=text, variable=var,
            command=lambda: self.change(lambda: apply(var.get()), refresh=refresh))
        cb.pack(anchor="w", pady=2)
        return cb

    def _radio(self, parent, text, value, options, apply):
        frame = tk.Frame(parent, bg=theme.PANEL_BG)
        frame.pack(fill="x", pady=2)
        ttk.Label(frame, text=text, style="Lbl.TLabel").pack(anchor="w")
        var = tk.StringVar(value=value)
        for label, val in options:
            ttk.Radiobutton(frame, text=label, value=val, variable=var,
                            command=lambda: self.change(
                                lambda: apply(var.get()))).pack(anchor="w")
        return frame

    def _marker_props(self, marker):
        body = self.props_body
        ttk.Label(body, text=KIND_TITLES.get(marker.kind, marker.kind).upper(),
                  style="Title.TLabel").pack(anchor="w", pady=(0, 6))

        if marker.kind in TEXT_KINDS and marker.kind != KIND_KNP:
            self._entry(body, "Подпись", marker.label,
                        lambda v: setattr(marker, "label", v[:MAX_LABEL]))

        if marker.kind == KIND_KNP:
            ttk.Label(body, text="Уровень", style="Lbl.TLabel").pack(
                anchor="w", pady=(4, 0))
            self._radio(body, "", marker.data.get("level", "squad"),
                        [("отделение", "squad"), ("взвод", "platoon")],
                        lambda v: marker.data.__setitem__("level", v))
            self._entry(body, "Подпись", marker.label,
                        lambda v: setattr(marker, "label", v[:MAX_LABEL]))

        if marker.kind == KIND_LANDMARK:
            self._entry(body, "Номер", marker.data.get("number", "1"),
                        lambda v: marker.data.__setitem__("number", v), width=6)
            self._entry(body, "Название", marker.data.get("name", ""),
                        lambda v: marker.data.__setitem__("name", v))
            self._entry(body, "Дальность, м", marker.data.get("distance", ""),
                        lambda v: marker.data.__setitem__("distance", v), width=6)

        self._small(body, "Размер", int(round(marker.size)),
                    lambda v: setattr(marker, "size", max(6.0, v)),
                    6, 90, 1)
        self._small(body, "Поворот знака", int(round(marker.angle)),
                    lambda v: setattr(marker, "angle", v), -180, 180, 15)
        if marker.kind == KIND_ATTACK:
            self._small(body, "Длина скобки",
                        round(float(marker.data.get("span", 1.5)), 1),
                        lambda v: marker.data.__setitem__(
                            "span", max(0.4, min(8.0, float(v)))),
                        0.5, 8, 0.5)
        self._check(body, "Противник (синий)",
                    marker.side == SIDE_ENEMY,
                    lambda v: setattr(marker, "side",
                                      SIDE_ENEMY if v else "ally"))

        self._check(body, "В обороне", marker.data.get("defense", False),
                    lambda v: marker.data.__setitem__("defense", bool(v)),
                    refresh=True)
        if marker.data.get("defense"):
            self._small(body, "Угол обороны",
                        int(marker.data.get("defense_angle", 90)),
                        lambda v: marker.data.__setitem__("defense_angle", v),
                        0, 359, 15)

        if marker.kind in SECTOR_KINDS:
            ttk.Label(body, text="СЕКТОРЫ ОГНЯ",
                      style="Group.TLabel").pack(anchor="w", pady=(10, 2))
            self._sector_editor(body, marker, False)
            self._sector_editor(body, marker, True)

        ttk.Separator(body, orient="horizontal").pack(fill="x", pady=10)
        for text, cmd in (("Дублировать", self.duplicate_selected),
                          ("Выше", lambda: self.raise_selected(1)),
                          ("Ниже", lambda: self.raise_selected(-1)),
                          ("Удалить", self.delete_selected)):
            ttk.Button(body, text=text, style="Panel.TButton",
                       command=cmd, takefocus=False).pack(fill="x", pady=2)
        self.refresh_selection_info()

    def _sector_editor(self, parent, marker, extra):
        sector = model.sector_of(marker, extra)
        title = "Доп. сектор (пунктир)" if extra else "Сектор огня"

        def toggle(value):
            if value:
                marker.data.setdefault("sectors", []).append({
                    "extra": extra,
                    "left": 35.0,
                    "right": 35.0,
                    "length": max(70.0, marker.size * 6),
                    "rot": 0.0,
                })
            else:
                marker.data["sectors"] = [
                    s for s in marker.data.get("sectors", [])
                    if bool(s.get("extra")) is not bool(extra)]

        self._check(parent, title, sector is not None, toggle, refresh=True)
        if sector is None:
            return
        self._small(parent, "Угол левой", int(sector.get("left", 35)),
                    lambda v: sector.__setitem__("left", max(2, min(170, v))),
                    2, 170, 5)
        self._small(parent, "Угол правой", int(sector.get("right", 35)),
                    lambda v: sector.__setitem__("right", max(2, min(170, v))),
                    2, 170, 5)
        self._small(parent, "Длина", int(sector.get("length", 100)),
                    lambda v: sector.__setitem__("length", max(10, v)),
                    10, 2000, 20)
        self._small(parent, "Поворот сектора", int(sector.get("rot", 0)),
                    lambda v: sector.__setitem__("rot", v), -180, 180, 15)

    def _area_props(self, area):
        body = self.props_body
        ttk.Label(body, text="РУБЕЖ ОБОРОНЫ", style="Title.TLabel").pack(
            anchor="w", pady=(0, 6))
        self._radio(body, "Зубчики", "left" if area.teeth_side >= 0 else "right",
                    [("влево", "left"), ("вправо", "right")],
                    lambda v: setattr(area, "teeth_side", 1 if v == "left" else -1))
        self._small(body, "Толщина", int(round(area.size)),
                    lambda v: setattr(area, "size", max(2.0, v)), 2, 40, 1)
        ttk.Separator(body, orient="horizontal").pack(fill="x", pady=10)
        ttk.Button(body, text="Удалить рубеж", style="Panel.TButton",
                   command=self.delete_selected).pack(fill="x")

    def refresh_selection_info(self):
        marker = self.scheme.find(self.sel_id) if self.sel_id else None
        if marker is not None:
            self.status_var.set(
                f"{KIND_TITLES.get(marker.kind, marker.kind)} · "
                f"x {marker.x:.0f}, y {marker.y:.0f}")

    def focus_label(self):
        marker = self.scheme.find(self.sel_id) if self.sel_id else None
        if marker is None:
            return
        self.refresh_props()

    # ------------------------------------------------------------------
    # список
    # ------------------------------------------------------------------
    def refresh_list(self):
        self.listbox.delete(0, "end")
        self._list_items = []
        for marker in self.scheme.markers:
            self._list_items.append(("marker", marker.id))
            title = KIND_TITLES.get(marker.kind, marker.kind)
            self.listbox.insert("end", f"{marker.label or '—'}   ·   {title}")
        for area in self.scheme.areas:
            self._list_items.append(("area", area.id))
            self.listbox.insert("end", "рубеж обороны")

    def refresh_list_selection(self):
        self.listbox.selection_clear(0, "end")
        for index, (kind, item_id) in enumerate(self._list_items):
            if kind == "marker" and item_id == self.sel_id:
                self.listbox.selection_set(index)
                self.listbox.see(index)
            elif kind == "area" and item_id == self.sel_area_id:
                self.listbox.selection_set(index)
                self.listbox.see(index)

    def _on_list_select(self, _event):
        sel = self.listbox.curselection()
        if not sel:
            return
        index = sel[0]
        if 0 <= index < len(self._list_items):
            kind, item_id = self._list_items[index]
            if kind == "marker":
                self.select(item_id)
            else:
                self.select_area(item_id)

    # ------------------------------------------------------------------
    # изменения
    # ------------------------------------------------------------------
    def change(self, action, refresh=False):
        self.push_undo()
        action()
        self.view.redraw()
        self.mark_dirty()
        if refresh:
            self.refresh_props()
        self.refresh_list()
        self.refresh_list_selection()
        self.refresh_selection_info()

    def push_undo(self, snapshot=None):
        self.undo_stack.append(snapshot if snapshot is not None
                               else self.scheme.snapshot())
        if len(self.undo_stack) > 100:
            self.undo_stack.pop(0)
        self.redo_stack.clear()

    def undo(self):
        if not self.undo_stack:
            return
        self.redo_stack.append(self.scheme.snapshot())
        self.scheme.restore(self.undo_stack.pop())
        self.after_restore()

    def redo(self):
        if not self.redo_stack:
            return
        self.undo_stack.append(self.scheme.snapshot())
        self.scheme.restore(self.redo_stack.pop())
        self.after_restore()

    def after_restore(self):
        if self.sel_id and self.scheme.find(self.sel_id) is None:
            self.sel_id = None
        if self.sel_area_id and self.scheme.find_area(self.sel_area_id) is None:
            self.sel_area_id = None
        self.view.redraw()
        self.refresh_props()
        self.refresh_list()
        self.refresh_list_selection()
        self.mark_dirty()

    def commit_drag(self, snapshot):
        self.push_undo(snapshot)
        self.mark_dirty()

    # ------------------------------------------------------------------
    # постановка объектов
    # ------------------------------------------------------------------
    def default_size(self, kind):
        size = self.view.image_size()
        base = max(10.0, min(46.0, round(min(size) / 48))) if size else 20.0
        if kind in VEHICLE_KINDS:
            return base * 1.3
        if kind == KIND_LANDMARK:
            return base * 1.1
        if kind == KIND_ATTACK:
            return base * 1.4
        if kind == KIND_PATROL:
            return base * 1.25
        return base

    def start_place(self, kind, label):
        if self.pending == (kind, label):
            x, y = self.view.center_point()
            self.place_marker(kind, label, x, y)
            return
        self.pending = (kind, label)
        self.view.start_place(kind, label)
        self.status_var.set(f"Кликните по схеме: {KIND_TITLES.get(kind, kind)}"
                            " · Esc — отмена")

    def cancel_place(self):
        self.pending = None
        self.view.cancel_place()
        self.status_var.set("Постановка отменена")

    def place_marker(self, kind, label, x, y):
        self.push_undo()
        marker = self.scheme.add(kind, x, y, label, self.default_size(kind))
        if kind == KIND_KNP:
            marker.data["level"] = "squad"
        if kind == KIND_LANDMARK:
            marker.data.update({"number": "1", "name": "", "distance": ""})
        self.pending = None
        self.view.cancel_place()
        self.refresh_list()
        self.select(marker.id)
        self.mark_dirty()
        self.status_var.set(f"Добавлено: {KIND_TITLES.get(kind, kind)}")

    def delete_selected(self):
        if self.sel_area_id is not None:
            self.push_undo()
            self.scheme.remove_area(self.sel_area_id)
            self.sel_area_id = None
            self.view.redraw()
            self.refresh_props()
            self.refresh_list()
            self.mark_dirty()
            self.status_var.set("Рубеж удалён")
            return
        marker = self.scheme.find(self.sel_id) if self.sel_id else None
        if marker is None:
            return
        self.push_undo()
        self.scheme.remove(marker.id)
        self.sel_id = None
        self.view.redraw()
        self.refresh_props()
        self.refresh_list()
        self.mark_dirty()
        self.status_var.set("Удалено")

    def duplicate_selected(self):
        marker = self.scheme.find(self.sel_id) if self.sel_id else None
        if marker is None:
            return
        self.push_undo()
        clone = self.scheme.add(marker.kind, marker.x + marker.size * 1.8,
                                marker.y + marker.size * 1.8, marker.label,
                                marker.size, marker.angle, marker.side,
                                copy.deepcopy(marker.data))
        self.refresh_list()
        self.select(clone.id)
        self.mark_dirty()

    def raise_selected(self, delta):
        marker = self.scheme.find(self.sel_id) if self.sel_id else None
        if marker is None:
            return
        index = self.scheme.index_of(marker.id)
        target = index + delta
        if not 0 <= target < len(self.scheme.markers):
            return
        self.push_undo()
        markers = self.scheme.markers
        markers[index], markers[target] = markers[target], markers[index]
        self.view.redraw()
        self.refresh_list()
        self.refresh_list_selection()
        self.mark_dirty()

    # ------------------------------------------------------------------
    # рубеж обороны
    # ------------------------------------------------------------------
    def start_area(self):
        self.pending = None
        self.view.cancel_place()
        self.draw_mode = "front"
        self.draw_front = []
        self.draw_back = []
        self.clear_selection()
        self.view.redraw()
        self.refresh_props()
        self.status_var.set("Клики — точки передней линии. Enter или клик "
                            "у первой точки — перейти к тыльной линии")

    def cancel_draw(self):
        self.draw_mode = None
        self.draw_front = []
        self.draw_back = []
        self.view.redraw()
        self.status_var.set("Рисование отменено")

    def add_draw_point(self, x, y):
        if self.draw_mode is None:
            return
        points = self.draw_front if self.draw_mode == "front" else self.draw_back
        first = self.draw_front[0] if self.draw_front else None
        threshold = 14 / max(self.view.zoom, 0.01)
        if self.draw_mode == "back" and first is not None:
            if len(self.draw_back) >= 0 and (
                    (x - first[0]) ** 2 + (y - first[1]) ** 2) < threshold ** 2:
                self.finish_area()
                return
        if self.draw_mode == "front" and len(self.draw_front) >= 3:
            if ((x - first[0]) ** 2 + (y - first[1]) ** 2) < threshold ** 2:
                self.finish_front()
                return
        points.append((x, y))
        self.view.redraw()
        count = len(self.draw_front) + len(self.draw_back)
        self.status_var.set(f"Точек: {count}. Enter — закончить линию")

    def finish_front(self):
        if len(self.draw_front) < 2:
            self.status_var.set("Нужно хотя бы две точки передней линии")
            return
        self.draw_mode = "back"
        self.view.redraw()
        self.status_var.set("Тыльная линия: клики от последней точки к "
                            "первой. Enter или клик у первой точки — готово")

    def finish_area(self):
        if len(self.draw_front) < 2:
            self.cancel_draw()
            return
        self.push_undo()
        area = self.scheme.add_area(self.draw_front, self.draw_back)
        self.draw_mode = None
        self.draw_front = []
        self.draw_back = []
        self.refresh_list()
        self.select_area(area.id)
        self.mark_dirty()
        self.status_var.set("Рубеж обороны готов")

    # ------------------------------------------------------------------
    # файлы
    # ------------------------------------------------------------------
    def _ask_open(self, title, types):
        path = filedialog.askopenfilename(title=title, initialdir=self._last_dir,
                                          filetypes=types)
        if path:
            self._last_dir = str(Path(path).parent)
        return path or None

    def open_image_dialog(self):
        path = self._ask_open("Открыть картинку", [
            ("Картинки", "*.png *.jpg *.jpeg *.bmp *.gif *.webp *.tif *.tiff"),
            ("Все файлы", "*.*"),
        ])
        if path:
            self.open_image(path)

    def open_image(self, path):
        try:
            from PIL import Image, ImageOps
            image = Image.open(path)
            image = ImageOps.exif_transpose(image).convert("RGB")
        except Exception as error:  # noqa: BLE001
            messagebox.showerror("Картинка", f"Не удалось открыть файл:\n{error}")
            return
        self.set_background(image, path)

    def paste_image(self):
        try:
            from PIL import ImageGrab
            data = ImageGrab.grabclipboard()
        except Exception as error:  # noqa: BLE001
            messagebox.showerror("Буфер обмена", str(error))
            return
        if data is None:
            self.status_var.set("В буфере обмена нет картинки")
            return
        if isinstance(data, list):
            for item in data:
                candidate = Path(item)
                if candidate.suffix.lower() in {".png", ".jpg", ".jpeg",
                                                ".bmp", ".gif", ".webp"}:
                    self.open_image(str(candidate))
                    return
            self.status_var.set("В буфере обмена нет картинки")
            return
        self.set_background(data.convert("RGB"), "")

    def set_background(self, image, path, label=None):
        self.bg = image
        self.bg_path = path
        self.view.set_photo(image)
        self.mark_dirty()
        name = label or (Path(path).name if path else "из буфера")
        self.status_var.set(f"Картинка: {name} · {image.width}×{image.height}")
        self.show_zoom()

    def open_scheme_dialog(self):
        path = self._ask_open("Открыть схему", [
            ("Схема", "*.tactical.json *.json"),
            ("Все файлы", "*.*"),
        ])
        if path:
            self.open_scheme_file(Path(path))

    def open_scheme_file(self, path):
        try:
            scheme = load_scheme(Path(path))
        except Exception as error:  # noqa: BLE001
            messagebox.showerror("Схема", f"Не удалось открыть схему:\n{error}")
            return

        self.scheme = scheme
        self.scheme_path = Path(path)
        self.sel_id = None
        self.sel_area_id = None
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.bg = None
        self.bg_path = ""
        if scheme.background:
            image_path = Path(scheme.background)
            if not image_path.is_absolute():
                image_path = self.scheme_path.parent / image_path
            if image_path.is_file():
                try:
                    from PIL import Image, ImageOps
                    picture = Image.open(image_path)
                    self.bg = ImageOps.exif_transpose(picture).convert("RGB")
                    self.bg_path = str(image_path)
                except Exception:  # noqa: BLE001
                    self.bg = None
            else:
                messagebox.showwarning(
                    "Схема", "Картинка-подложка не найдена:\n"
                             f"{image_path}\n\nОбъекты загружены без фона.")
        self.view.set_photo(self.bg)
        self.refresh_all()
        self.dirty = False
        self.update_title()
        self.status_var.set(f"Открыта схема: {Path(path).name}")

    def open_initial(self, path):
        target = Path(path)
        if not target.is_file():
            self.status_var.set(f"Файл не найден: {target}")
            return
        if target.suffix.lower() == ".json":
            self.open_scheme_file(target)
        else:
            self.open_image(str(target))

    def save_scheme(self, save_as=False):
        path = self.scheme_path
        if path is None or save_as:
            initial = (str(Path(self.bg_path).with_suffix(".tactical.json"))
                       if self.bg_path
                       else str(Path(self._last_dir) / "схема.tactical.json"))
            chosen = filedialog.asksaveasfilename(
                title="Сохранить схему", defaultextension=".tactical.json",
                initialfile=Path(initial).name,
                initialdir=str(Path(initial).parent),
                filetypes=[("Схема", "*.tactical.json"), ("JSON", "*.json")])
            if not chosen:
                return False
            path = Path(chosen)
            self._last_dir = str(path.parent)

        if self.bg is not None and not self.bg_path:
            sidecar = path.with_name(path.stem.replace(".tactical", "") + "_фон.png")
            try:
                self.bg.save(sidecar)
                self.bg_path = str(sidecar)
            except Exception:  # noqa: BLE001
                pass
        if self.bg_path:
            try:
                self.scheme.background = os.path.relpath(self.bg_path, path.parent)
            except ValueError:
                self.scheme.background = self.bg_path

        try:
            save_scheme(self.scheme, path)
        except Exception as error:  # noqa: BLE001
            messagebox.showerror("Сохранение", f"Не удалось сохранить:\n{error}")
            return False
        self.scheme_path = path
        self.dirty = False
        self.update_title()
        self.status_var.set(f"Сохранено: {path.name}")
        return True

    def export_png(self):
        if not self.scheme.markers and not self.scheme.areas and self.bg is None:
            self.status_var.set("Нечего экспортировать")
            return
        default = "схема.png"
        if self.scheme_path:
            default = self.scheme_path.stem.replace(".tactical", "") + ".png"
        chosen = filedialog.asksaveasfilename(
            title="Экспорт PNG", defaultextension=".png",
            initialfile=default, initialdir=self._last_dir,
            filetypes=[("PNG", "*.png")])
        if not chosen:
            return
        path = Path(chosen)
        self._last_dir = str(path.parent)
        image = render.render_export(self.bg, self.scheme.markers,
                                     self.scheme.areas)
        try:
            image.save(path)
        except Exception as error:  # noqa: BLE001
            messagebox.showerror("Экспорт", f"Не удалось сохранить:\n{error}")
            return
        self.status_var.set(f"PNG сохранён: {path.name} · "
                            f"{image.width}×{image.height}")

    def new_scheme(self):
        if not self._confirm_discard():
            return
        self.scheme = Scheme()
        self.scheme_path = None
        self.bg = None
        self.bg_path = ""
        self.sel_id = None
        self.sel_area_id = None
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.view.set_photo(None)
        self.refresh_all()
        self.dirty = False
        self.update_title()
        self.status_var.set("Новая схема")

    # ------------------------------------------------------------------
    # окно, справка
    # ------------------------------------------------------------------
    def fit_view(self):
        self.view.fit()
        self.show_zoom()

    def show_zoom(self):
        self.zoom_label.configure(text=f"{round(self.view.zoom * 100)}%")

    def show_coords(self, x, y):
        self.coords_var.set(f"x {x:.0f} · y {y:.0f}")

    def clear_coords(self):
        self.coords_var.set("")

    def marker_menu(self, x_root, y_root, marker):
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label="Дублировать", command=self.duplicate_selected)
        menu.add_command(label="Выше", command=lambda: self.raise_selected(1))
        menu.add_command(label="Ниже", command=lambda: self.raise_selected(-1))
        menu.add_separator()
        menu.add_command(label="Удалить", command=self.delete_selected)
        menu.tk_popup(x_root, y_root)

    def area_menu(self, x_root, y_root):
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label="Удалить рубеж", command=self.delete_selected)
        menu.tk_popup(x_root, y_root)

    def show_reference(self):
        ReferenceWindow(self.root)

    def open_mod_map(self):
        """Отдельное окно: один квадрат карты, извлечённый из мода."""
        try:
            from modmap import ModMapWindow
        except Exception as exc:
            messagebox.showerror("Карта из мода", str(exc), parent=self.root)
            return
        win = getattr(self, "_modmap_win", None)
        if win is not None and win.winfo_exists():
            win.lift()
            win.focus_force()
            return
        self._modmap_win = ModMapWindow(self)

    def mark_dirty(self):
        self.dirty = True
        self.update_title()

    def update_title(self):
        name = self.scheme_path.stem if self.scheme_path else "без имени"
        name = name.replace(".tactical", "")
        star = " *" if self.dirty else ""
        self.root.title(f"{theme.WINDOW_TITLE} — {name}{star}")

    def _confirm_discard(self):
        if not self.dirty:
            return True
        return messagebox.askyesno("Не сохранено",
                                   "Изменения не сохранены. Продолжить?")

    def on_close(self):
        if not self._confirm_discard():
            return
        self.root.destroy()

    def about(self):
        messagebox.showinfo(
            "О программе",
            "Тактический редактор\n\n"
            "Подложка, знаки отделения и техники, секторы огня,\n"
            "рубежи обороны, ориентиры и направление атаки.")


class HelpDot(tk.Canvas):
    """Бледно-серый кружок с «?» — открывает картинку-шпаргалку."""

    def __init__(self, master, command):
        super().__init__(master, width=20, height=20, bg=theme.PANEL_BG,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.command = command
        color = "#aab2bd"
        self.create_oval(1, 1, 19, 19, outline=color, width=2)
        self.create_text(10, 10, text="?", fill=color,
                         font=(theme.UI_FONT, 9, "bold"))
        self.bind("<Button-1>", lambda _e: self.command())


class ReferenceWindow(tk.Toplevel):
    """Окно с эталонными условными обозначениями отделения."""

    def __init__(self, master):
        super().__init__(master)
        self.title("Условные обозначения отделения")
        self.configure(bg="#ffffff")
        self.resizable(False, False)
        image_path = Path(__file__).with_name("assets") / "reference.png"
        if not image_path.is_file():
            ttk.Label(self, text="Картинка не найдена").pack(padx=20, pady=20)
            return
        try:
            from PIL import Image, ImageTk
            image = Image.open(image_path)
            max_w = 980
            if image.width > max_w:
                ratio = max_w / image.width
                image = image.resize((max_w, int(image.height * ratio)),
                                     Image.LANCZOS)
            self._photo = ImageTk.PhotoImage(image)
        except Exception:  # noqa: BLE001
            ttk.Label(self, text="Не удалось открыть картинку").pack(
                padx=20, pady=20)
            return
        tk.Label(self, image=self._photo, bg="#ffffff").pack(padx=8, pady=8)
        self.transient(master)
        self.lift()
