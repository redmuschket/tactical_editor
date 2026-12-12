# -*- coding: utf-8 -*-
"""Модель тактической схемы.

Схема — картинка-подложка, объекты на ней и рубежи обороны.
Координаты — в пикселях исходной картинки: зум и экспорт ничего не смещают.

Объекты (``kind``):
  * ``knp``      — командно-наблюдательный пункт (треугольник со стойкой);
  * ``member``   — боец отделения: кружок с аббревиатурой и значком;
  * ``tank``, ``bmp``, ``btr``, ``car``, ``mg``, ``rpg`` — техника и оружие;
  * ``landmark`` — ориентир (номер, название, дальность);
  * ``attack``   — направление атаки противника (фигурная скобка со стрелкой);
  * ``fnp``      — передовой наблюдательный пункт;
  * ``patrol``   — патруль.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

SCHEME_VERSION = 2

KIND_KNP = "knp"
KIND_MEMBER = "member"
KIND_TANK = "tank"
KIND_BMP = "bmp"
KIND_BTR = "btr"
KIND_CAR = "car"
KIND_MG = "mg"
KIND_RPG = "rpg"
KIND_LANDMARK = "landmark"
KIND_ATTACK = "attack"
KIND_FNP = "fnp"
KIND_PATROL = "patrol"

VEHICLE_KINDS = {KIND_TANK, KIND_BMP, KIND_BTR, KIND_CAR, KIND_MG, KIND_RPG}
TEXT_KINDS = {KIND_MEMBER, KIND_KNP, KIND_FNP, KIND_PATROL}
SECTOR_KINDS = VEHICLE_KINDS | {KIND_MEMBER}

SIDE_ALLY = "ally"
SIDE_ENEMY = "enemy"
SIDE_TITLES = {SIDE_ALLY: "свой", SIDE_ENEMY: "противник"}
SIDE_COLORS = {SIDE_ALLY: "#c62828", SIDE_ENEMY: "#1565c0"}
TEXT_COLOR = "#111111"

KIND_TITLES = {
    KIND_KNP: "КНП",
    KIND_MEMBER: "боец",
    KIND_TANK: "танк",
    KIND_BMP: "БМП",
    KIND_BTR: "БТР",
    KIND_CAR: "автомобиль",
    KIND_MG: "пулемёт",
    KIND_RPG: "гранатомёт",
    KIND_LANDMARK: "ориентир",
    KIND_ATTACK: "атака",
    KIND_FNP: "передовой НП",
    KIND_PATROL: "патруль",
}

# Штат отделения: подпись, расшифровка, приставной значок.
ROLES = [
    ("КО", "командир отделения (командир боевой машины), АК", "line"),
    ("НО", "наводчик-оператор (зам. командира боевой машины), АК", "none"),
    ("МВ", "механик-водитель, АК", "wheels"),
    ("П", "пулемётчик, РПК", "mg"),
    ("Г", "гранатомётчик, РПГ", "bipod"),
    ("ПГ", "помощник гранатомётчика, АК", "arrow"),
    ("СС", "старший стрелок, АК", "arrow"),
    ("С", "стрелок, АК", "arrow"),
]
ROLE_GLYPHS = {label: glyph for label, _title, glyph in ROLES}

MAX_LABEL = 8

# Палитра техники и отдельных знаков: подпись кнопки -> kind.
VEHICLE_PALETTE = [
    ("Танк", KIND_TANK),
    ("БМП", KIND_BMP),
    ("БТР", KIND_BTR),
    ("Авто", KIND_CAR),
    ("Пулемёт", KIND_MG),
    ("РПГ", KIND_RPG),
]
SIGN_PALETTE = [
    ("Ориентир", KIND_LANDMARK),
    ("Атака", KIND_ATTACK),
    ("Передовой НП", KIND_FNP),
    ("Патруль", KIND_PATROL),
]


def sector_of(marker, extra=False):
    """Найти сектор огня объекта (основной или дополнительный)."""
    for sector in marker.data.get("sectors", []):
        if bool(sector.get("extra")) is bool(extra):
            return sector
    return None


def supports_sector(marker) -> bool:
    return marker.kind in SECTOR_KINDS


@dataclass
class Marker:
    """Один объект на схеме."""

    id: int
    kind: str
    x: float
    y: float
    label: str = ""
    size: float = 16.0
    angle: float = 0.0
    side: str = SIDE_ALLY
    data: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "kind": self.kind,
            "x": round(float(self.x), 2),
            "y": round(float(self.y), 2),
            "label": self.label,
            "size": round(float(self.size), 2),
            "angle": round(float(self.angle), 1),
            "side": self.side,
            "data": self.data,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Marker":
        return cls(
            id=int(data.get("id", 0)),
            kind=str(data.get("kind", KIND_MEMBER)),
            x=float(data.get("x", 0.0)),
            y=float(data.get("y", 0.0)),
            label=str(data.get("label", ""))[:MAX_LABEL],
            size=max(6.0, float(data.get("size", 16.0))),
            angle=float(data.get("angle", 0.0)),
            side=str(data.get("side", SIDE_ALLY)),
            data=dict(data.get("data", {})),
        )


@dataclass
class Area:
    """Рубеж обороны: толстая линия с зубчиками и тонкая тыльная линия."""

    id: int
    front: list = field(default_factory=list)
    back: list = field(default_factory=list)
    teeth_side: int = 1
    size: float = 10.0

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "front": [[round(float(x), 1), round(float(y), 1)] for x, y in self.front],
            "back": [[round(float(x), 1), round(float(y), 1)] for x, y in self.back],
            "teeth_side": int(self.teeth_side),
            "size": round(float(self.size), 1),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Area":
        return cls(
            id=int(data.get("id", 0)),
            front=[list(map(float, p)) for p in data.get("front", [])],
            back=[list(map(float, p)) for p in data.get("back", [])],
            teeth_side=int(data.get("teeth_side", 1)),
            size=float(data.get("size", 10.0)),
        )


@dataclass
class Scheme:
    """Схема целиком: фон, объекты и рубежи."""

    background: str = ""
    markers: list = field(default_factory=list)
    areas: list = field(default_factory=list)
    next_id: int = 1

    # --- наполнение ---------------------------------------------------
    def add(self, kind: str, x: float, y: float, label: str = "",
            size: float = 16.0, angle: float = 0.0, side: str = SIDE_ALLY,
            data: dict | None = None) -> Marker:
        marker = Marker(self.next_id, kind, x, y, label[:MAX_LABEL], size,
                        angle, side, dict(data or {}))
        self.next_id += 1
        self.markers.append(marker)
        return marker

    def add_area(self, front, back, teeth_side: int = 1,
                 size: float = 10.0) -> Area:
        area = Area(self.next_id, [list(p) for p in front],
                    [list(p) for p in back], teeth_side, size)
        self.next_id += 1
        self.areas.append(area)
        return area

    def remove(self, marker_id: int) -> None:
        self.markers = [m for m in self.markers if m.id != marker_id]

    def remove_area(self, area_id: int) -> None:
        self.areas = [a for a in self.areas if a.id != area_id]

    def find(self, marker_id: int):
        for marker in self.markers:
            if marker.id == marker_id:
                return marker
        return None

    def find_area(self, area_id: int):
        for area in self.areas:
            if area.id == area_id:
                return area
        return None

    def index_of(self, marker_id: int) -> int:
        for i, marker in enumerate(self.markers):
            if marker.id == marker_id:
                return i
        return -1

    # --- сериализация -------------------------------------------------
    def snapshot(self) -> dict:
        return {
            "background": self.background,
            "markers": [m.as_dict() for m in self.markers],
            "areas": [a.as_dict() for a in self.areas],
            "next_id": self.next_id,
        }

    def restore(self, snap: dict) -> None:
        self.background = snap.get("background", "")
        self.markers = [Marker.from_dict(d) for d in snap.get("markers", [])]
        self.areas = [Area.from_dict(d) for d in snap.get("areas", [])]
        self.next_id = int(snap.get("next_id", 1))

    def to_dict(self) -> dict:
        data = self.snapshot()
        data["version"] = SCHEME_VERSION
        return data


def save_scheme(scheme: Scheme, path: Path) -> None:
    path = Path(path)
    payload = json.dumps(scheme.to_dict(), ensure_ascii=False, indent=2)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(payload, encoding="utf-8")
    tmp.replace(path)


def load_scheme(path: Path) -> Scheme:
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    scheme = Scheme()
    scheme.background = str(data.get("background", ""))
    scheme.markers = [Marker.from_dict(d) for d in data.get("markers", [])]
    scheme.areas = [Area.from_dict(d) for d in data.get("areas", [])]
    scheme.next_id = int(data.get("next_id", 0))
    ids = [m.id for m in scheme.markers] + [a.id for a in scheme.areas]
    if not scheme.next_id:
        scheme.next_id = max(ids, default=0) + 1
    return scheme
