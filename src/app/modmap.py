# -*- coding: utf-8 -*-
"""Карта из мода Arma Reforger.

Мод — это папка с data.pak. Внутри лежит мир, террейн и сетка
спутниковых тайлов `<Карта>_<N>_supertexture.edds`. Модуль читает pak,
декодирует EDDS-квадраты (COPY/LZ4-мипы, BC1/BC3/BC7) и собирает их
в одну карту (индекс = ряд × ширина + колонка). Существующая загрузка
картинки-подложки не затрагивается.
"""
import json
import math
import mmap
import os
import queue
import re
import struct
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

import rawmap

Image.MAX_IMAGE_PIXELS = None  # карты бывают больше 90 Мпикс — это не бомба

from theme import APP_BG, CANVAS_BG, DIM, LINE, PANEL_BG, TEXT, UI_FONT

try:
    import texture2ddecoder
except Exception:  # пакет не обязателен для остального редактора
    texture2ddecoder = None


ADDONS_DIR = os.path.join(
    os.path.expanduser("~"), "Documents", "My Games", "ArmaReforger", "addons")


class PakError(Exception):
    pass


class PakReader:
    """Чтение контейнера PAC1 (Arma Reforger .pak)."""

    def __init__(self, path):
        self.path = path
        self._file = open(path, "rb")
        self._mm = mmap.mmap(self._file.fileno(), 0, access=mmap.ACCESS_READ)
        self.entries = {}
        self._data_start = 0
        self._parse()

    def close(self):
        try:
            self._mm.close()
        finally:
            self._file.close()

    def _u32be(self, off):
        return struct.unpack_from(">I", self._mm, off)[0]

    def _parse(self):
        d = self._mm
        if d[:4] != b"FORM" or d[8:12] != b"PAC1":
            raise PakError("это не .pak Arma Reforger")
        pos = 12
        while pos < len(d):
            tag = d[pos:pos + 4]
            pos += 4
            if tag == b"HEAD":
                pos += 4 + self._u32be(pos)
            elif tag == b"DATA":
                length = self._u32be(pos)
                pos += 4
                self._data_start = pos
                pos += length
            elif tag == b"FILE":
                length = self._u32be(pos)
                pos += 4
                self._parse_tree(pos, pos + length)
                return
            else:
                raise PakError(f"неизвестный блок {tag!r}")

    def _parse_tree(self, pos, end):
        root, pos = self._entry(pos)
        self._walk(root, "")

    def _entry(self, pos):
        d = self._mm
        kind = d[pos]
        name_len = d[pos + 1]
        pos += 2
        name = bytes(d[pos:pos + name_len]).decode("utf-8", "replace")
        pos += name_len
        if kind == 0:
            count = struct.unpack_from("<I", d, pos)[0]
            pos += 4
            children = []
            for _ in range(count):
                child, pos = self._entry(pos)
                children.append(child)
            return ("dir", name, children), pos
        if kind == 1:
            offset, clen, dlen, _unk, _unk2, comp, _level, _ts = struct.unpack_from(
                "<IIIIHBBI", d, pos)
            return ("file", name, offset, clen, dlen, comp), pos + 24
        raise PakError(f"неизвестный тип записи {kind}")

    def _walk(self, node, prefix):
        if node[0] == "dir":
            for child in node[2]:
                self._walk(child, prefix + node[1] + "/" if node[1] else prefix)
        else:
            _, name, offset, clen, dlen, comp = node
            self.entries[prefix + name] = (offset, clen, dlen, comp)

    def read(self, name):
        offset, clen, dlen, comp = self.entries[name]
        raw = self._mm[self._data_start + offset:self._data_start + offset + clen]
        if comp:
            import zlib
            raw = zlib.decompress(raw)
        return bytes(raw)


def _lz4_block(src, hist=b""):
    """Один LZ4-блок с 64-КиБ историей (linked blocks)."""
    out = bytearray()
    win = bytearray(hist)
    i, n = 0, len(src)
    while i < n:
        token = src[i]
        i += 1
        lit = token >> 4
        if lit == 15:
            while True:
                b = src[i]
                i += 1
                lit += b
                if b != 255:
                    break
        out += src[i:i + lit]
        win += src[i:i + lit]
        i += lit
        if i >= n:
            break
        offset = src[i] | (src[i + 1] << 8)
        i += 2
        mlen = token & 0x0F
        if mlen == 15:
            while True:
                b = src[i]
                i += 1
                mlen += b
                if b != 255:
                    break
        mlen += 4
        for _ in range(mlen):
            p = len(win) - offset
            byte = win[p] if p >= 0 else 0
            win.append(byte)
            out.append(byte)
    return bytes(out), bytes(win[-65536:])


def _srgb_lut():
    """Перевод линейных значений текстуры в sRGB для показа на экране."""
    lut = []
    for i in range(256):
        c = i / 255.0
        v = 12.92 * c if c <= 0.0031308 else 1.055 * (c ** (1 / 2.4)) - 0.055
        lut.append(max(0, min(255, int(round(v * 255)))))
    return lut


_SRGB_LUT = _srgb_lut()


def decode_edds(raw):
    """EDDS (Enfusion DDS) -> PIL.Image. Поддержка COPY/LZ4 mip-потоков."""
    if len(raw) < 0x60:
        raise ValueError("файл слишком мал для EDDS")
    dxgi, _dim, _misc, _array, _misc2 = struct.unpack_from("<IIIII", raw, 0x48)
    pos = 0x5C
    tags = []
    while pos + 8 <= len(raw):
        tag = raw[pos:pos + 4]
        if tag not in (b"COPY", b"LZ4 "):
            break
        size = struct.unpack_from("<i", raw, pos + 4)[0]
        tags.append((tag, size))
        pos += 8
    if not tags:
        raise ValueError("не найдены mip-блоки EDDS")

    offsets = []
    off = pos
    for tag, size in tags:
        offsets.append((tag, off, size))
        off += size
    # для карты нужен только самый большой мип (он последний в файле)
    tag, off, size = offsets[-1]
    block = raw[off:off + size]
    if tag == b"COPY":
        top = block
    else:
        total = struct.unpack_from("<I", block, 0)[0]
        i, hist = 4, b""
        data = bytearray()
        while i < len(block):
            ln = struct.unpack_from("<i", block, i)[0] & 0x7FFFFFFF
            i += 4
            chunk, hist = _lz4_block(block[i:i + ln], hist)
            data += chunk
            i += ln
        if len(data) != total:
            raise ValueError("не удалось распаковать LZ4-мип")
        top = bytes(data)

    bpp = {98: 16, 99: 16, 71: 8, 72: 8, 77: 16, 78: 16, 74: 16, 75: 16}.get(dxgi)
    if bpp is None:
        raise ValueError(f"неизвестный формат текстуры DXGI {dxgi}")
    blocks = len(top) // bpp
    side = int(round(blocks ** 0.5))
    if side * side != blocks:
        raise ValueError("не удалось определить размер тайла")
    w = h = side * 4

    if texture2ddecoder is None:
        raise RuntimeError(
            "не установлен пакет texture2ddecoder:\n"
            "python -m pip install texture2ddecoder")
    if dxgi in (98, 99):
        data = texture2ddecoder.decode_bc7(top, w, h)
    elif dxgi in (71, 72):
        data = texture2ddecoder.decode_bc1(top, w, h)
    elif dxgi in (74, 75):
        data = texture2ddecoder.decode_bc2(top, w, h)
    else:
        data = texture2ddecoder.decode_bc3(top, w, h)
    image = Image.frombytes("RGBA", (w, h), data, "raw", "BGRA")
    image = image.point(_SRGB_LUT * 3 + [0] * 256)
    return image.convert("RGB")


def find_maps(entries):
    """Карты в паке: префикс -> {индекс: имя ресурса `*_supertexture.edds`}."""
    maps = {}
    for name in entries:
        low = name.lower()
        if not low.endswith("_supertexture.edds"):
            continue
        stem = name.rsplit("/", 1)[-1]
        parts = stem.split("_")
        try:
            index = int(parts[-2])
        except (ValueError, IndexError):
            continue
        prefix = "_".join(parts[:-2]) or stem
        maps.setdefault(prefix, {})[index] = name
    return maps


GENERIC_TITLES = {
    "terrain", "terrain2", "terraindoa", "test", "bctest", "map", "world",
    "addon", "mod", "untitled", "new mod", "new project",
}


def clean_folder_name(folder):
    name = os.path.basename(folder.rstrip("\\/"))
    name = re.sub(r"_[0-9A-Fa-f]{16}$", "", name)
    return name.replace("_", " ")


def human_title(folder):
    """Читаемое название аддона: TITLE из addon.gproj, meta.name или папка."""
    gproj = os.path.join(folder, "addon.gproj")
    try:
        text = open(gproj, encoding="utf-8", errors="ignore").read()
        match = re.search(r'TITLE\s+"([^"]+)"', text)
        if match:
            title = match.group(1).strip()
            if title and title.lower() not in GENERIC_TITLES:
                return title
    except OSError:
        pass
    meta = os.path.join(folder, "meta")
    try:
        with open(meta, encoding="utf-8-sig") as handle:
            data = json.load(handle)
        name = (data.get("name") or "").strip()
        if name and name.lower() not in GENERIC_TITLES:
            return name
    except (OSError, ValueError):
        pass
    return clean_folder_name(folder)


def scan_addon(folder):
    """Все карты в аддоне: {префикс: {индекс: ресурс}}."""
    maps = {}
    try:
        names = os.listdir(folder)
    except OSError:
        return maps
    for name in names:
        if not name.lower().endswith(".pak"):
            continue
        pak_path = os.path.join(folder, name)
        try:
            pak = PakReader(pak_path)
        except Exception:
            continue
        try:
            for prefix, tiles in find_maps(pak.entries).items():
                maps.setdefault(prefix, {}).update(tiles)
        finally:
            pak.close()
    return maps


def scan_map_addons(base_dir, progress=None):
    """Список установленных аддонов, в которых есть спутниковая карта."""
    result = []
    try:
        folders = sorted(os.listdir(base_dir))
    except OSError:
        return result
    total = len(folders)
    for number, name in enumerate(folders, 1):
        folder = os.path.join(base_dir, name)
        if os.path.isdir(folder):
            maps = scan_addon(folder)
            if maps:
                result.append({
                    "folder": folder,
                    "title": human_title(folder),
                    "maps": maps,
                    "tiles": sum(len(tiles) for tiles in maps.values()),
                })
        if progress and number % 10 == 0:
            progress(number, total)
    result.sort(key=lambda item: item["title"].lower())
    return result


class ModMapWindow(tk.Toplevel):
    """Рабочая область: квадраты карты из мода и сборка их в одну карту."""

    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.title("Карта из мода — квадраты и сборка")
        self.configure(bg=APP_BG)
        self.geometry("1000x820")
        self.minsize(780, 620)

        self._pak = None
        self._pak_path = None
        self._maps = {}
        self._map_keys = []
        self._tiles = {}
        self._photo = None
        self._tile_index = 0
        self._map_image = None
        self._assembling = False
        self._queue = None
        self._grid_n = 0

        self._mods = []
        self._scanning = False
        self._scan_queue = None
        self._current_folder = ""

        self._build()
        self.after(80, self._start_scan)

    def _build(self):
        top = tk.Frame(self, bg=PANEL_BG, padx=10, pady=8)
        top.pack(fill="x")

        row1 = tk.Frame(top, bg=PANEL_BG)
        row1.pack(fill="x")
        tk.Label(row1, text="Мод-карта:", bg=PANEL_BG, fg=TEXT,
                 font=(UI_FONT, 9)).pack(side="left")
        self.mod_var = tk.StringVar()
        self.mod_box = ttk.Combobox(row1, textvariable=self.mod_var, state="readonly",
                                    font=(UI_FONT, 9), width=46)
        self.mod_box.pack(side="left", padx=(8, 6))
        self.mod_box.bind("<<ComboboxSelected>>", lambda _e: self._select_mod())
        tk.Button(row1, text="Обновить", command=self._start_scan,
                  font=(UI_FONT, 9)).pack(side="left")
        tk.Button(row1, text="Папка…", command=self._browse,
                  font=(UI_FONT, 9)).pack(side="left", padx=(6, 0))

        row2 = tk.Frame(top, bg=PANEL_BG)
        row2.pack(fill="x", pady=(8, 0))
        tk.Label(row2, text="Карта:", bg=PANEL_BG, fg=TEXT,
                 font=(UI_FONT, 9)).pack(side="left")
        self.map_var = tk.StringVar()
        self.map_box = ttk.Combobox(row2, textvariable=self.map_var, state="readonly",
                                    font=(UI_FONT, 9), width=44)
        self.map_box.pack(side="left", padx=(8, 6))
        self.map_box.bind("<<ComboboxSelected>>", lambda _e: self._select_map())

        row3 = tk.Frame(top, bg=PANEL_BG)
        row3.pack(fill="x", pady=(8, 0))
        tk.Label(row3, text="Квадрат:", bg=PANEL_BG, fg=TEXT,
                 font=(UI_FONT, 9)).pack(side="left")
        self.tile_var = tk.IntVar(value=0)
        self.spin = tk.Spinbox(row3, from_=0, to=0, textvariable=self.tile_var,
                               width=8, font=(UI_FONT, 9), command=self.show_tile)
        self.spin.pack(side="left", padx=(8, 12))
        tk.Button(row3, text="Показать", command=self.show_tile,
                  font=(UI_FONT, 9)).pack(side="left", padx=(0, 6))
        tk.Button(row3, text="Случайный", command=self._random_tile,
                  font=(UI_FONT, 9)).pack(side="left")

        row4 = tk.Frame(top, bg=PANEL_BG)
        row4.pack(fill="x", pady=(8, 0))
        self.assemble_btn = tk.Button(row4, text="Собрать карту",
                                      command=self.assemble_map, font=(UI_FONT, 9))
        self.assemble_btn.pack(side="left")
        self.save_btn = tk.Button(row4, text="Сохранить PNG…",
                                  command=self.save_map, font=(UI_FONT, 9),
                                  state="disabled")
        self.save_btn.pack(side="left", padx=(6, 0))
        self.import_btn = tk.Button(row4, text="В схему",
                                    command=self.import_to_scheme,
                                    font=(UI_FONT, 9), state="disabled")
        self.import_btn.pack(side="left", padx=(6, 0))
        self.relief_var = tk.BooleanVar(value=False)
        tk.Checkbutton(row4, text="Рельеф (эксперим.)", variable=self.relief_var,
                       bg=PANEL_BG, font=(UI_FONT, 9)).pack(side="left", padx=(10, 0))
        self.objects_var = tk.BooleanVar(value=False)
        tk.Checkbutton(row4, text="Объекты", variable=self.objects_var,
                       bg=PANEL_BG, font=(UI_FONT, 9)).pack(side="left", padx=(6, 0))
        self.progress = ttk.Progressbar(row4, mode="determinate", length=240)
        self.progress.pack(side="left", padx=(14, 0))

        self.canvas = tk.Canvas(self, bg=CANVAS_BG, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, padx=10, pady=(0, 6))
        self.canvas.bind("<Configure>", lambda _e: self._redraw())

        self.status = tk.Label(self, text="", bg=PANEL_BG, fg=DIM, anchor="w",
                               font=(UI_FONT, 8), padx=10, pady=4)
        self.status.pack(fill="x", side="bottom")

    def _browse(self):
        path = filedialog.askdirectory(
            title="Папка аддона (внутри data.pak)", initialdir=ADDONS_DIR)
        if path:
            self._load_pak(path)

    def _start_scan(self):
        """Найти установленные аддоны, в которых есть спутниковая карта."""
        if self._scanning:
            return
        self._scanning = True
        self.mod_box["values"] = []
        self.mod_var.set("")
        self._mods = []
        self._scan_queue = queue.Queue()
        self._set_status("Поиск карт в аддонах…")
        threading.Thread(target=self._scan_worker, daemon=True).start()
        self.after(100, self._poll_scan)

    def _scan_worker(self):
        def progress(done, total):
            self._scan_queue.put(("progress", done, total))
        items = scan_map_addons(ADDONS_DIR, progress)
        self._scan_queue.put(("done", items))

    def _poll_scan(self):
        if self._scan_queue is None:
            return
        try:
            msg = self._scan_queue.get_nowait()
        except queue.Empty:
            self.after(100, self._poll_scan)
            return
        if msg[0] == "progress":
            self._set_status(f"Поиск карт: {msg[1]} из {msg[2]} аддонов…")
            self.after(100, self._poll_scan)
            return
        self._scanning = False
        self._mods = msg[1]
        if not self._mods:
            self._set_status("Моды-карты не найдены")
            return
        titles = [item["title"] for item in self._mods]
        counts = {}
        for title in titles:
            counts[title] = counts.get(title, 0) + 1
        labels = []
        for item in self._mods:
            label = item["title"]
            if counts[label] > 1:
                short = os.path.basename(item["folder"]).split("_")[0]
                label = f"{label} ({short})"
            labels.append(label)
        self.mod_box["values"] = labels
        self.mod_box.current(0)
        self._set_status(f"Найдено модов-карт: {len(self._mods)}")
        self._select_mod()

    def _select_mod(self):
        index = self.mod_box.current()
        if index < 0 or index >= len(self._mods):
            return
        item = self._mods[index]
        self._current_folder = item["folder"]
        self._load_pak(item["folder"], item["maps"])

    def _load_pak(self, path, maps=None):
        pak_path = os.path.join(path, "data.pak")
        if not os.path.isfile(pak_path):
            self._set_status("В выбранной папке нет data.pak")
            return
        if self._pak is not None:
            try:
                self._pak.close()
            except Exception:
                pass
            self._pak = None
        try:
            self._pak = PakReader(pak_path)
        except Exception as exc:
            self._pak_path = None
            self._tiles = {}
            self._set_status(f"Не удалось прочитать pak: {exc}")
            return
        self._pak_path = pak_path
        self._maps = maps if maps else find_maps(self._pak.entries)
        if not self._maps:
            self._set_status("В паке нет спутниковых тайлов (*_supertexture.edds)")
            return
        self._map_keys = sorted(
            self._maps, key=lambda p: (-len(self._maps[p]), p.lower()))
        self.map_box["values"] = [
            f"{p} — {len(self._maps[p])} кв." for p in self._map_keys]
        self.map_box.current(0)
        self._select_map()

    def _select_map(self):
        """Выбрать карту внутри аддона (у некоторых модов их несколько)."""
        if not self._map_keys:
            return
        index = self.map_box.current()
        if index < 0:
            index = 0
        prefix = self._map_keys[index]
        self._current_map = prefix
        self._tiles = self._maps[prefix]
        last = max(self._tiles)
        self.spin.configure(from_=0, to=last)
        self.tile_var.set(0)
        self._map_image = None
        self._image = None
        self.save_btn.config(state="disabled")
        self.import_btn.config(state="disabled")
        self.progress.config(value=0, maximum=len(self._tiles))
        n = int(math.isqrt(len(self._tiles)))
        grid = f" · сетка {n}×{n}" if n * n == len(self._tiles) else ""
        self._set_status(
            f"{prefix}: тайлов {len(self._tiles)}{grid} · индексы 0…{last}")
        self.show_tile()

    def _random_tile(self):
        if not self._tiles:
            return
        import random
        self.tile_var.set(random.choice(sorted(self._tiles)))
        self.show_tile()

    def _set_status(self, text):
        self.status.configure(text=text)

    def assemble_map(self):
        """Собрать все квадраты в одну карту (в фоне, с прогрессом)."""
        if self._assembling:
            return
        if self._pak is None or not self._tiles:
            self._set_status("Сначала выберите аддон с тайлами")
            return
        n = int(math.isqrt(len(self._tiles)))
        if n * n != len(self._tiles):
            n = int(math.isqrt(max(self._tiles))) + 1
        if n < 1:
            return
        self._grid_n = n
        self._assembling = True
        self.assemble_btn.config(state="disabled")
        self.save_btn.config(state="disabled")
        self.progress.config(maximum=n * n, value=0)
        self._queue = queue.Queue()
        self._set_status(f"Сборка карты {n}×{n}…")
        threading.Thread(target=self._assemble_worker,
                         args=(n, bool(self.relief_var.get()),
                               bool(self.objects_var.get())), daemon=True).start()
        self.after(60, self._poll_assembly)

    def _assemble_worker(self, n, relief=False, objects=False):
        image = Image.new("RGB", (n * 256, n * 256), (32, 34, 38))
        errors = 0
        total = n * n
        for i in range(total):
            name = self._tiles.get(i)
            if name:
                try:
                    tile = decode_edds(self._pak.read(name))
                    if tile.size != (256, 256):
                        tile = tile.resize((256, 256), Image.LANCZOS)
                    image.paste(tile, ((i % n) * 256, (i // n) * 256))
                except Exception:
                    errors += 1
            if (i + 1) % 8 == 0 or i + 1 == total:
                self._queue.put(("progress", i + 1))
        if relief:
            try:
                folder = rawmap.ensure_ttiles(self._pak_path)
                image = rawmap.apply_relief(image, folder, n)
            except Exception:
                errors += 1
        if objects:
            try:
                folder = rawmap.ensure_layers(self._pak_path)
                items = rawmap.parse_layers(folder, rawmap.BUILDING_MARKS)
                rawmap.draw_objects(image, items, n * 512)
            except Exception:
                errors += 1
        self._queue.put(("done", image, errors))

    def _poll_assembly(self):
        if self._queue is None:
            return
        try:
            msg = self._queue.get_nowait()
        except queue.Empty:
            self.after(60, self._poll_assembly)
            return
        if msg[0] == "progress":
            self.progress.config(value=msg[1])
            self._set_status(
                f"Сборка карты: {msg[1]} из {self._grid_n ** 2} квадратов…")
            self.after(60, self._poll_assembly)
            return
        _, image, errors = msg
        self._map_image = image
        self._assembling = False
        self.assemble_btn.config(state="normal")
        self.save_btn.config(state="normal")
        self.import_btn.config(state="normal")
        self.progress.config(value=self._grid_n ** 2)
        side = min(1600, image.width, image.height)
        self._image = image.resize((side, side), Image.LANCZOS)
        self._redraw()
        text = (f"{getattr(self, '_current_map', 'Карта')}: "
                f"{self._grid_n}×{self._grid_n}, "
                f"{image.width}×{image.height} px, {self._grid_n ** 2} квадратов")
        if errors:
            text += f" · ошибок: {errors}"
        self._set_status(text)

    def save_map(self):
        if self._map_image is None:
            return
        base = getattr(self, "_current_map", None) or "map"
        path = filedialog.asksaveasfilename(
            parent=self, title="Сохранить карту", defaultextension=".png",
            initialfile=f"{base}_map.png", filetypes=[("PNG", "*.png")])
        if not path:
            return
        try:
            self._map_image.save(path)
        except Exception as exc:
            messagebox.showerror("Карта из мода", str(exc), parent=self)
            return
        self._set_status(f"Сохранено: {path}")

    def import_to_scheme(self):
        """Сразу поставить собранную карту подложкой в основной редактор."""
        if self._map_image is None:
            return
        name = getattr(self, "_current_map", None) or "карта"
        self.app.set_background(self._map_image, "", label=f"карта {name}")
        self._set_status(f"Карта «{name}» импортирована в схему")

    def show_tile(self):
        if self._pak is None:
            self._set_status("Сначала выберите папку аддона с data.pak")
            return
        try:
            index = int(self.tile_var.get())
        except Exception:
            return
        name = self._tiles.get(index)
        if name is None:
            self._set_status(f"Квадрата {index} нет в этом моде")
            return
        try:
            image = decode_edds(self._pak.read(name))
        except Exception as exc:
            self._set_status(f"Ошибка декодирования: {exc}")
            messagebox.showerror("Карта из мода", str(exc), parent=self)
            return
        self._tile_index = index
        self._image = image
        self._redraw()
        self._set_status(
            f"Квадрат {index} · {image.width}×{image.height} px · "
            f"{os.path.basename(name)}")

    def _redraw(self):
        image = getattr(self, "_image", None)
        self.canvas.delete("all")
        if image is None:
            self.canvas.create_text(
                self.canvas.winfo_width() // 2, self.canvas.winfo_height() // 2,
                text="Выберите квадрат или нажмите «Собрать карту»",
                fill="#9aa3ad", font=(UI_FONT, 11))
            return
        cw = max(64, self.canvas.winfo_width())
        ch = max(64, self.canvas.winfo_height())
        scale = min(cw / image.width, ch / image.height, 4.0)
        size = (max(1, int(image.width * scale)), max(1, int(image.height * scale)))
        shown = image.resize(size, Image.LANCZOS)
        self._photo = ImageTk.PhotoImage(shown)
        self.canvas.create_image(cw // 2, ch // 2, image=self._photo)

    def destroy(self):
        if self._pak is not None:
            try:
                self._pak.close()
            except Exception:
                pass
            self._pak = None
        super().destroy()
