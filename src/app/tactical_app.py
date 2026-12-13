# -*- coding: utf-8 -*-
"""Тактический редактор — точка входа.

Запуск:
    python code\\tactical_editor\\src\\app\\tactical_app.py [картинка|схема]
"""
import ctypes
import sys
import tkinter as tk

from PIL import Image

# карты из модов бывают больше 90 Мпикс — предупреждение PIL здесь не нужно
Image.MAX_IMAGE_PIXELS = None

from main import App


def enable_dpi_awareness():
    """Чёткая картинка на экранах с масштабированием Windows."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:  # noqa: BLE001 - не критично для работы
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:  # noqa: BLE001
            pass


def main():
    enable_dpi_awareness()
    root = tk.Tk()
    app = App(root)
    if len(sys.argv) > 1:
        root.after(60, lambda: app.open_initial(sys.argv[1]))
    root.mainloop()


if __name__ == "__main__":
    main()
