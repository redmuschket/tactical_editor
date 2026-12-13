# -*- coding: utf-8 -*-
"""Сырые данные карты: распаковка .pak и рельеф из .ttile."""
import os
import re
import struct
import subprocess
import tempfile
import urllib.request
import zipfile

import numpy as np
from PIL import Image

UNPACKER_URL = (
    "https://github.com/Cyrex0/Enfusion-Unpacker/releases/download/"
    "Release-1.1/EnfusionUnpacker.zip")
CACHE_ROOT = os.path.join(
    os.environ.get("LOCALAPPDATA") or tempfile.gettempdir(),
    "TacticalEditor", "cache")


def _tools_dir():
    base = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
    return os.path.join(base, "TacticalEditor", "tools", "EnfusionUnpacker")


def ensure_unpacker():
    """Скачать Enfusion-Unpacker при первом использовании."""
    folder = _tools_dir()
    exe = os.path.join(folder, "EnfusionUnpacker.exe")
    if os.path.isfile(exe):
        return exe
    os.makedirs(folder, exist_ok=True)
    archive = os.path.join(folder, "unpacker.zip")
    urllib.request.urlretrieve(UNPACKER_URL, archive)
    with zipfile.ZipFile(archive) as zf:
        zf.extractall(folder)
    os.remove(archive)
    if not os.path.isfile(exe):
        raise RuntimeError("Enfusion-Unpacker не распаковался")
    return exe


def extract(pak_path, out_dir, pattern):
    exe = ensure_unpacker()
    os.makedirs(out_dir, exist_ok=True)
    subprocess.run(
        [exe, "--extract", pak_path, "--output", out_dir, "--filter", pattern],
        check=False, capture_output=True, creationflags=0x08000000)


def raw_dir(pak_path):
    parent = os.path.basename(os.path.dirname(os.path.abspath(pak_path)))
    name = os.path.splitext(os.path.basename(pak_path))[0]
    folder = os.path.join(CACHE_ROOT, f"{parent}_{name}", "raw")
    return folder


def ensure_ttiles(pak_path):
    """Распаковать .ttile в кэш и вернуть папку."""
    out = raw_dir(pak_path)
    if not any(n.endswith(".ttile") for _, _, files in os.walk(out) for n in files):
        extract(pak_path, out, "*.ttile")
    return out


def _find_ttiles(folder):
    found = {}
    for root, _dirs, files in os.walk(folder):
        for name in files:
            match = re.search(r"_(\d+)\.ttile$", name, re.IGNORECASE)
            if match:
                found[int(match.group(1))] = os.path.join(root, name)
    return found


def height_grid(ttile_dir, n, tile=128, verts=129):
    files = _find_ttiles(ttile_dir)
    if not files:
        raise RuntimeError("не найдены .ttile")
    height = np.zeros((n * tile, n * tile), dtype=np.float32)
    for index, path in files.items():
        with open(path, "rb") as handle:
            raw = handle.read()
        pos = raw.find(b"HGHT")
        if pos < 0:
            continue
        data = np.frombuffer(raw, dtype="<u2", count=verts * verts,
                             offset=pos + 8).reshape(verts, verts)
        x = (index % n) * tile
        y = (index // n) * tile
        height[y:y + tile, x:x + tile] = data[:tile, :tile]
    return height


def _box_blur(array, radius):
    if radius <= 0:
        return array
    k = 2 * radius + 1
    pad = np.pad(array, ((radius, radius), (radius, radius)), mode="edge")
    cum = np.cumsum(np.cumsum(pad, axis=0), axis=1)
    cum = np.pad(cum, ((1, 0), (1, 0)))
    return (cum[k:, k:] - cum[:-k, k:] - cum[k:, :-k] + cum[:-k, :-k]) / (k * k)


def shade(height, smooth=8, scale=1.0):
    """Отмывка рельефа: свет с северо-запада."""
    hs = _box_blur(height, smooth)
    gy, gx = np.gradient(hs)
    slope = np.arctan(np.hypot(gx, gy) * scale)
    aspect = np.arctan2(-gx, gy)
    az, alt = np.radians(315.0), np.radians(45.0)
    value = (np.sin(alt) * np.sin(slope)
             + np.cos(alt) * np.cos(slope) * np.cos(az - aspect))
    return np.clip(value, 0.0, 1.0)


def apply_relief(image, ttile_dir, n):
    height = height_grid(ttile_dir, n)
    light = shade(height, smooth=4, scale=6.0)
    light_img = Image.fromarray((light * 255).astype("uint8")).resize(
        image.size, Image.BILINEAR)
    light = np.asarray(light_img, dtype=np.float32) / 255.0
    arr = np.asarray(image, dtype=np.float32) * (0.78 + 0.45 * light[..., None])
    return Image.fromarray(np.clip(arr, 0, 255).astype("uint8"))


_HEADER = re.compile(
    r'^(?P<grp>\$grp\s+)?[A-Za-z0-9_]+\s*:\s*"\{[0-9A-Fa-f]+\}(?P<path>[^"]+)"\s*\{\s*$')


def _rotate(x, z, yaw):
    if not yaw:
        return x, z
    c, s = np.cos(np.radians(yaw)), np.sin(np.radians(yaw))
    return x * c + z * s, -x * s + z * c


def parse_layer(path):
    """Сущности слоя: (путь префаба, x, z, yaw) в мировых метрах."""
    frames = [{"path": None, "emit": False, "x": 0.0, "y": 0.0, "z": 0.0,
               "yaw": 0.0, "tf": (0.0, 0.0, 0.0)}]
    out = []

    def world(frame):
        px, pz, pyaw = frame["tf"]
        x, z = _rotate(frame["x"], frame["z"], pyaw)
        return px + x, pz + z, pyaw + frame["yaw"]

    for line in open(path, encoding="utf-8", errors="replace"):
        text = line.strip()
        if not text:
            continue
        match = _HEADER.match(text)
        if match:
            frames.append({
                "path": match.group("path"),
                "emit": not match.group("grp"),
                "x": 0.0, "y": 0.0, "z": 0.0, "yaw": 0.0,
                "tf": world(frames[-1]),
                "group": bool(match.group("grp")),
            })
            continue
        if text == "{":
            parent = frames[-1]
            frames.append({
                "path": parent["path"] if parent.get("group") else None,
                "emit": bool(parent.get("group")),
                "x": 0.0, "y": 0.0, "z": 0.0, "yaw": 0.0,
                "tf": world(parent),
            })
            continue
        if text == "}":
            if len(frames) > 1:
                frame = frames.pop()
                if frame["emit"] and frame["path"]:
                    x, z, yaw = world(frame)
                    out.append((frame["path"], x, z, yaw))
            continue
        if text.startswith("coords "):
            parts = text.split()
            frame = frames[-1]
            frame["x"], frame["y"], frame["z"] = (
                float(parts[1]), float(parts[2]), float(parts[3]))
        elif text.startswith("angles "):
            parts = text.split()
            frames[-1]["yaw"] = float(parts[2])
    return out


def ensure_layers(pak_path):
    out = raw_dir(pak_path)
    if not any(name.endswith(".layer") for _, _, files in os.walk(out) for name in files):
        extract(pak_path, out, "*.layer")
    return out


def parse_layers(folder, marks=None):
    objects = []
    for root, _dirs, files in os.walk(folder):
        for name in files:
            if name.endswith(".layer"):
                for item in parse_layer(os.path.join(root, name)):
                    if marks and not any(mark in item[0] for mark in marks):
                        continue
                    objects.append(item)
    return objects


BUILDING_MARKS = ("Structures/Houses", "Structures/Industrial", "Structures/Buildings")


def draw_objects(image, objects, world):
    """Дома/строения поверх карты: тёмные квадраты с обводкой."""
    from PIL import ImageDraw
    draw = ImageDraw.Draw(image, "RGBA")
    scale = image.width / float(world)
    count = 0
    for path, x, z, yaw in objects:
        if not any(mark in path for mark in BUILDING_MARKS):
            continue
        if not (0 <= x <= world and 0 <= z <= world):
            continue
        px = x * scale
        py = image.height - z * scale
        size = max(4.0, 12.0 * scale)
        draw.rectangle([px - size / 2, py - size / 2,
                        px + size / 2, py + size / 2],
                       fill=(45, 40, 36, 170), outline=(150, 30, 30, 230))
        count += 1
    return count
