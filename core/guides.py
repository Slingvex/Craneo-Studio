"""Guías, mesas de trabajo y cálculo de ajuste magnético (Fase 7).

Todo es geometría pura en coordenadas de documento: las reglas, el lienzo y los
paneles consultan estas estructuras. El color de las guías inteligentes es el
rosa de Photoshop (`#FF3B9A`).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from math import cos, radians, sin

SMART_GUIDE_COLOR = "#FF3B9A"
GUIDE_COLOR = "#3FA9F5"
GRID_COLOR = "#8a8a8a"

HORIZONTAL = "h"
VERTICAL = "v"

#: Distancia de ajuste por defecto en píxeles de pantalla.
SNAP_PIXELS = 6.0


@dataclass
class Guide:
    """Guía recta: horizontal (y fija) o vertical (x fija)."""

    orientation: str
    position: float

    def __post_init__(self) -> None:
        if self.orientation not in (HORIZONTAL, VERTICAL):
            self.orientation = HORIZONTAL
        self.position = float(self.position)

    @property
    def is_horizontal(self) -> bool:
        return self.orientation == HORIZONTAL

    def moved(self, position: float) -> "Guide":
        return Guide(self.orientation, position)

    def to_dict(self) -> dict:
        return {"orientation": self.orientation, "position": round(self.position, 3)}

    @classmethod
    def from_dict(cls, data) -> "Guide":
        if isinstance(data, (int, float)):
            # Compatibilidad con formato compacto por listas.
            return cls(HORIZONTAL, float(data))
        return cls(str(data.get("orientation", HORIZONTAL)), float(data.get("position", 0.0)))


class GuideSet:
    """Colección ordenada de guías con visibilidad y bloqueo."""

    def __init__(self, guides: list[Guide] | None = None) -> None:
        self.items: list[Guide] = list(guides or [])
        self.visible = True
        self.locked = False

    # ------------------------------------------------------------------ básico
    def __len__(self) -> int:
        return len(self.items)

    def __iter__(self):
        return iter(self.items)

    def add(self, orientation: str, position: float) -> Guide:
        guide = Guide(orientation, position)
        self.items.append(guide)
        return guide

    def insert(self, index: int, guide: Guide) -> None:
        self.items.insert(max(0, min(int(index), len(self.items))), guide)

    def remove(self, guide: Guide) -> bool:
        for index, stored in enumerate(self.items):
            if stored is guide:
                del self.items[index]
                return True
        return False

    def discard_position(self, orientation: str, position: float, tolerance: float = 0.01) -> bool:
        for index, stored in enumerate(self.items):
            if stored.orientation == orientation and abs(stored.position - position) <= tolerance:
                del self.items[index]
                return True
        return False

    def clear(self) -> None:
        self.items.clear()

    def index_of(self, guide: Guide) -> int:
        for index, stored in enumerate(self.items):
            if stored is guide:
                return index
        return -1

    # ------------------------------------------------------------- consultas
    def of(self, orientation: str) -> list[float]:
        return [guide.position for guide in self.items if guide.orientation == orientation]

    def horizontal(self) -> list[float]:
        return self.of(HORIZONTAL)

    def vertical(self) -> list[float]:
        return self.of(VERTICAL)

    def nearest(self, orientation: str, position: float, tolerance: float) -> Guide | None:
        best: tuple[float, Guide] | None = None
        for guide in self.items:
            if guide.orientation != orientation:
                continue
            distance = abs(guide.position - position)
            if distance <= tolerance and (best is None or distance < best[0]):
                best = (distance, guide)
        return best[1] if best is not None else None

    def sorted_items(self) -> list[Guide]:
        return sorted(self.items, key=lambda guide: (guide.orientation, guide.position))

    # --------------------------------------------------------- serialización
    def to_dict(self) -> dict:
        return {
            "visible": bool(self.visible),
            "locked": bool(self.locked),
            "horizontal": [round(value, 3) for value in self.horizontal()],
            "vertical": [round(value, 3) for value in self.vertical()],
        }

    def load_dict(self, data) -> None:
        data = data or {}
        self.items = []
        for value in data.get("horizontal", []) or []:
            self.items.append(Guide(HORIZONTAL, float(value)))
        for value in data.get("vertical", []) or []:
            self.items.append(Guide(VERTICAL, float(value)))
        self.visible = bool(data.get("visible", True))
        self.locked = bool(data.get("locked", False))


@dataclass
class Artboard:
    """Mesa de trabajo: marco con nombre dentro del espacio del documento."""

    name: str
    x: float = 0.0
    y: float = 0.0
    width: float = 1280.0
    height: float = 720.0

    def __post_init__(self) -> None:
        self.x = float(self.x)
        self.y = float(self.y)
        self.width = max(1.0, float(self.width))
        self.height = max(1.0, float(self.height))

    @property
    def rect(self) -> tuple[float, float, float, float]:
        return self.x, self.y, self.width, self.height

    @property
    def right(self) -> float:
        return self.x + self.width

    @property
    def bottom(self) -> float:
        return self.y + self.height

    @property
    def center(self) -> tuple[float, float]:
        return self.x + self.width / 2.0, self.y + self.height / 2.0

    def copy(self, name: str | None = None, dx: float = 0.0, dy: float = 0.0) -> "Artboard":
        return Artboard(
            name or f"{self.name} copia",
            self.x + dx,
            self.y + dy,
            self.width,
            self.height,
        )

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "x": round(self.x, 3),
            "y": round(self.y, 3),
            "width": round(self.width, 3),
            "height": round(self.height, 3),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Artboard":
        return cls(
            str(data.get("name", "Mesa de trabajo")),
            float(data.get("x", 0.0)),
            float(data.get("y", 0.0)),
            float(data.get("width", 1280.0)),
            float(data.get("height", 720.0)),
        )


@dataclass
class SnapResult:
    """Desplazamiento magnético y líneas inteligentes que lo justifican."""

    dx: float = 0.0
    dy: float = 0.0
    x_line: float | None = None
    y_line: float | None = None

    @property
    def moved(self) -> bool:
        return self.x_line is not None or self.y_line is not None


def snap_value(value: float, targets: list[float], threshold: float) -> tuple[float, float | None]:
    """Desplazamiento necesario para alinear `value` con el objetivo más cercano."""
    best: tuple[float, float] | None = None
    for target in targets:
        delta = float(target) - float(value)
        if abs(delta) <= threshold and (best is None or abs(delta) < abs(best[0])):
            best = (delta, float(target))
    if best is None:
        return 0.0, None
    return best


def snap_rect(
    rect: tuple[float, float, float, float],
    x_targets: list[float],
    y_targets: list[float],
    threshold: float,
) -> SnapResult:
    """Ajusta un rectángulo (x, y, ancho, alto) probando bordes y centros."""
    x, y, width, height = (float(value) for value in rect)
    candidates_x = (x, x + width / 2.0, x + width)
    candidates_y = (y, y + height / 2.0, y + height)

    best_x: tuple[float, float, float] | None = None
    for candidate in candidates_x:
        delta, target = snap_value(candidate, x_targets, threshold)
        if target is not None and (best_x is None or abs(delta) < abs(best_x[0])):
            best_x = (delta, target, candidate)

    best_y: tuple[float, float, float] | None = None
    for candidate in candidates_y:
        delta, target = snap_value(candidate, y_targets, threshold)
        if target is not None and (best_y is None or abs(delta) < abs(best_y[0])):
            best_y = (delta, target, candidate)

    return SnapResult(
        dx=best_x[0] if best_x is not None else 0.0,
        dy=best_y[0] if best_y is not None else 0.0,
        x_line=best_x[1] if best_x is not None else None,
        y_line=best_y[1] if best_y is not None else None,
    )


def snap_point(
    x: float, y: float, x_targets: list[float], y_targets: list[float], threshold: float
) -> tuple[float, float, SnapResult]:
    """Ajusta un punto suelto (anclas, vértices) a bordes y centros."""
    delta_x, target_x = snap_value(x, x_targets, threshold)
    delta_y, target_y = snap_value(y, y_targets, threshold)
    return (
        x + delta_x,
        y + delta_y,
        SnapResult(delta_x, delta_y, target_x, target_y),
    )


def layer_bounds(layer) -> tuple[float, float, float, float]:
    """Caja (x, y, ancho, alto) de una capa transformada en el documento."""
    transform = layer.transform
    width, height = float(layer.width), float(layer.height)
    angle = radians(transform.rotation)
    cos_a, sin_a = cos(angle), sin(angle)
    scale_x = transform.scale_x or 1.0
    scale_y = transform.scale_y or 1.0
    xs: list[float] = []
    ys: list[float] = []
    for local_x, local_y in ((0.0, 0.0), (width, 0.0), (width, height), (0.0, height)):
        dx = (local_x - width / 2.0) * scale_x
        dy = (local_y - height / 2.0) * scale_y
        xs.append(transform.x + cos_a * dx - sin_a * dy)
        ys.append(transform.y + sin_a * dx + cos_a * dy)
    left, right = min(xs), max(xs)
    top, bottom = min(ys), max(ys)
    return left, top, right - left, bottom - top


def collect_targets(document, exclude: list | None = None) -> tuple[list[float], list[float]]:
    """Objetivos de ajuste: lienzo, mesas, guías y bordes/centros de capas."""
    excluded = {id(layer) for layer in (exclude or [])}
    xs: list[float] = [0.0, document.width / 2.0, float(document.width)]
    ys: list[float] = [0.0, document.height / 2.0, float(document.height)]

    for artboard in getattr(document, "artboards", []) or []:
        xs.extend((artboard.x, artboard.x + artboard.width / 2.0, artboard.right))
        ys.extend((artboard.y, artboard.y + artboard.height / 2.0, artboard.bottom))

    guides = getattr(document, "guides", None)
    if guides is not None and guides.visible:
        xs.extend(guides.vertical())
        ys.extend(guides.horizontal())

    for layer in getattr(document, "layers", []):
        if not layer.visible or id(layer) in excluded:
            continue
        left, top, width, height = layer_bounds(layer)
        if width <= 0.5 or height <= 0.5:
            continue
        xs.extend((left, left + width / 2.0, left + width))
        ys.extend((top, top + height / 2.0, top + height))
    return xs, ys
