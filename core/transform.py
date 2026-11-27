"""Transformaciones avanzadas: sesgar, distorsionar y perspectiva (Fase 9).

La capa guarda su transformación normal (`x`, `y`, rotación, escala) y, para las
variantes libres, un cuadrilátero en coordenadas de documento (`layer.quad`).
Aquí se calculan tanto el `QTransform` de Qt usado por el lienzo como los puntos
necesarios para renderizar la capa con Pillow.
"""

from __future__ import annotations

from math import degrees, radians, tan

from PyQt6.QtCore import QPointF
from PyQt6.QtGui import QPolygonF, QTransform

TRANSFORM_MODES: tuple[tuple[str, str], ...] = (
    ("free", "Libre"),
    ("skew", "Sesgar"),
    ("distort", "Distorsionar"),
    ("perspective", "Perspectiva"),
)
TRANSFORM_LABELS: dict[str, str] = dict(TRANSFORM_MODES)


def _skew_degrees(value: float) -> float:
    return max(-85.0, min(85.0, float(value)))


def layer_qtransform(layer) -> QTransform:
    """Transformación Qt de la capa (cuadrilátero libre o afín normal)."""
    width, height = float(layer.width), float(layer.height)
    quad = getattr(layer, "quad", None)
    if quad:
        source = QPolygonF(
            [QPointF(0.0, 0.0), QPointF(width, 0.0), QPointF(width, height), QPointF(0.0, height)]
        )
        target = QPolygonF([QPointF(float(x), float(y)) for x, y in quad])
        result = QTransform()
        if QTransform.quadToQuad(source, target, result):
            return result
    transform = QTransform()
    transform.translate(layer.transform.x, layer.transform.y)
    transform.rotate(layer.transform.rotation)
    transform.scale(layer.transform.scale_x, layer.transform.scale_y)
    skew_x = _skew_degrees(getattr(layer.transform, "skew_x", 0.0))
    skew_y = _skew_degrees(getattr(layer.transform, "skew_y", 0.0))
    if abs(skew_x) > 1e-6 or abs(skew_y) > 1e-6:
        transform.shear(tan(radians(skew_x)), tan(radians(skew_y)))
    transform.translate(-width / 2.0, -height / 2.0)
    return transform


def layer_corners(layer) -> list[tuple[float, float]]:
    """Esquinas (sup. izq., sup. der., inf. der., inf. izq.) en el documento."""
    quad = getattr(layer, "quad", None)
    if quad:
        return [(float(x), float(y)) for x, y in quad]
    width, height = float(layer.width), float(layer.height)
    transform = layer_qtransform(layer)
    corners = [
        transform.map(QPointF(0.0, 0.0)),
        transform.map(QPointF(width, 0.0)),
        transform.map(QPointF(width, height)),
        transform.map(QPointF(0.0, height)),
    ]
    return [(point.x(), point.y()) for point in corners]


def quad_for_drag(
    start: list[tuple[float, float]],
    index: int,
    point: tuple[float, float],
    mode: str = "distort",
) -> list[tuple[float, float]]:
    """Nuevo cuadrilátero al arrastrar la esquina `index` con el modo dado."""
    quad = [(float(x), float(y)) for x, y in start]
    index = int(index) % 4
    px, py = float(point[0]), float(point[1])
    quad[index] = (px, py)
    if mode == "perspective":
        # Perspectiva: el lado opuesto mantiene su altura y los laterales se
        # reparten la mitad del desplazamiento para conservar líneas convergentes.
        dx = px - start[index][0]
        for offset in (1, 3):
            neighbor = (index + offset) % 4
            nx, ny = quad[neighbor]
            quad[neighbor] = (nx + dx * 0.5, ny)
    return quad


def skew_delta(layer, dx: float, dy: float, factor: float = 0.18) -> tuple[float, float]:
    """Nuevo sesgado (grados) a partir del desplazamiento del ratón."""
    width = max(1.0, float(layer.width))
    height = max(1.0, float(layer.height))
    skew_x = float(getattr(layer.transform, "skew_x", 0.0)) + degrees(dx / width) * factor * 10.0
    skew_y = float(getattr(layer.transform, "skew_y", 0.0)) + degrees(dy / height) * factor * 10.0
    return _skew_degrees(skew_x), _skew_degrees(skew_y)


def quad_bounds(quad: list[tuple[float, float]]) -> tuple[float, float, float, float]:
    xs = [point[0] for point in quad]
    ys = [point[1] for point in quad]
    return min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)
