# -*- coding: utf-8 -*-
"""Цвета и мелкие виджеты тактического редактора."""
import tkinter as tk
from tkinter import ttk

PANEL_BG = "#ffffff"
APP_BG = "#eceef2"
CANVAS_BG = "#22262c"
ACCENT = "#8b1a1a"
ACCENT_SOFT = "#f3e2e2"
TEXT = "#20242a"
DIM = "#6b7280"
LINE = "#dfe3e8"
CHIP_BG = "#f4f5f7"
CHIP_ON = "#e9d3d3"
SELECT = "#3b82f6"
WHITE = "#ffffff"

UI_FONT = "Segoe UI"
WINDOW_TITLE = "Тактика — редактор схем"

_ready = False


def build_style():
    """Настроить ttk один раз на всё приложение."""
    global _ready
    st = ttk.Style()
    try:
        st.theme_use("clam")
    except tk.TclError:
        pass
    if _ready:
        return st

    st.configure("TFrame", background=APP_BG)
    st.configure("Panel.TFrame", background=PANEL_BG)
    st.configure("Bar.TFrame", background=PANEL_BG)
    st.configure("Group.TLabel", background=PANEL_BG, foreground=ACCENT,
                 font=(UI_FONT, 9, "bold"))
    st.configure("Group8.TLabel", background=PANEL_BG, foreground=ACCENT,
                 font=(UI_FONT, 8, "bold"))
    st.configure("Lbl.TLabel", background=PANEL_BG, foreground=TEXT,
                 font=(UI_FONT, 9))
    st.configure("Dim.TLabel", background=PANEL_BG, foreground=DIM,
                 font=(UI_FONT, 8))
    st.configure("Title.TLabel", background=PANEL_BG, foreground="#16181c",
                 font=(UI_FONT, 13, "bold"))
    st.configure("Panel.TButton", font=(UI_FONT, 9))
    st.configure("TScale", background=PANEL_BG, troughcolor="#e4e4e4")
    st.configure("TCheckbutton", background=PANEL_BG, font=(UI_FONT, 9))
    st.configure("Status.TLabel", background="#f6f7f9", foreground=DIM,
                 font=(UI_FONT, 8))
    _ready = True
    return st


def chip(parent, text, command, active=False, width=None, tip=None):
    """Кнопка-«чип» в стиле редактора."""
    btn = tk.Button(parent, text=text, command=command,
                    font=(UI_FONT, 9), cursor="hand2",
                    relief="sunken" if active else "raised",
                    bg=CHIP_ON if active else CHIP_BG,
                    activebackground="#efe0e0", bd=1, padx=5, pady=4,
                    highlightthickness=0)
    if width:
        btn.configure(width=width)
    if tip:
        btn.configure(text=text)
    return btn


def set_chip(button, active):
    button.configure(relief="sunken" if active else "raised",
                     bg=CHIP_ON if active else CHIP_BG)


class ScrollFrame(tk.Frame):
    """Прокручиваемая колонка: внутренний фрейм ``body``."""

    def __init__(self, master, bg=PANEL_BG):
        super().__init__(master, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.scrollbar = ttk.Scrollbar(self, orient="vertical",
                                       command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)

        self.body = tk.Frame(self.canvas, bg=bg)
        self._window = self.canvas.create_window((0, 0), window=self.body,
                                                 anchor="nw")
        self.body.bind("<Configure>", self._on_body)
        self.canvas.bind("<Configure>", self._on_canvas)
        self.canvas.bind("<Enter>", self._bind_wheel)
        self.canvas.bind("<Leave>", self._unbind_wheel)

    def _on_body(self, _event=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas(self, event):
        self.canvas.itemconfigure(self._window, width=event.width)

    def _bind_wheel(self, _event=None):
        self.canvas.bind_all("<MouseWheel>", self._on_wheel)

    def _unbind_wheel(self, _event=None):
        self.canvas.unbind_all("<MouseWheel>")

    def _on_wheel(self, event):
        self.canvas.yview_scroll(int(-event.delta / 120), "units")


class Tooltip:
    """Всплывающая подсказка к чипу: расшифровка должности."""

    def __init__(self, widget, text, delay=450):
        self.widget = widget
        self.text = text
        self.delay = delay
        self.tip = None
        self._after = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, _event=None):
        self._cancel()
        self._after = self.widget.after(self.delay, self._show)

    def _cancel(self):
        if self._after is not None:
            self.widget.after_cancel(self._after)
            self._after = None

    def _show(self):
        if self.tip is not None or not self.text:
            return
        try:
            if not self.widget.winfo_exists():
                return
        except tk.TclError:
            return
        x = self.widget.winfo_rootx() + 12
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        self.tip = tk.Toplevel(self.widget)
        self.tip.wm_overrideredirect(True)
        self.tip.wm_geometry(f"+{x}+{y}")
        tk.Label(self.tip, text=self.text, justify="left", bg="#2b2f36",
                 fg="#ffffff", padx=8, pady=5, font=(UI_FONT, 8),
                 relief="flat").pack()

    def _hide(self, _event=None):
        self._cancel()
        if self.tip is not None:
            self.tip.destroy()
            self.tip = None
