"""Motor vectorial de Craneo Studio: trazados, formas y capas editables.

Los trazados viven como puntos de ancla con manejadores Bézier relativos y se
convierten a `QPainterPath` para dibujarse nítidos a cualquier zoom. La capa
vectorial conserva además un ráster de respaldo para composición, exportación y
estilos `fx`, pero nunca sustituye a los datos vectoriales.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from math import cos, hypot, radians, sin

import numpy as np
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen

from core.document import Layer
from core.selection import Selection

# Curvatura de un círculo aproximada con Bézier (4 anclas).
KAPPA = 0.5522847498307936

BOOLEAN_MODES: tuple[tuple[str, str], ...] = (
    ("combine", "Combinar (Unir)"),
    ("subtract", "Restar forma frontal"),
    ("intersect", "Intersecar"),
    ("exclude", "Excluir solapamiento"),
)

BOOLEAN_LABELS: dict[str, str] = dict(BOOLEAN_MODES)

VECTOR_SHAPES: tuple[tuple[str, str], ...] = (
    ("rect", "Rectángulo"),
    ("ellipse", "Elipse"),
    ("polygon", "Polígono"),
    ("star", "Estrella"),
    ("line", "Línea"),
    ("arrow", "Flecha"),
)

VECTOR_SHAPE_LABELS: dict[str, str] = dict(VECTOR_SHAPES)


def _color(value: str | None, opacity: float = 1.0) -> QColor | None:
    if not value:
        return None
    color = QColor(value)
    if not color.isValid():
        return None
    color.setAlphaF(max(0.0, min(1.0, float(opacity))))
    return color


@dataclass
class VectorAnchor:
    """Punto de ancla con manejadores Bézier relativos (respecto al ancla)."""

    x: float
    y: float
    in_x: float = 0.0
    in_y: float = 0.0
    out_x: float = 0.0
    out_y: float = 0.0
    smooth: bool = False

    # ------------------------------------------------------------------ puntos
    def in_point(self) -> QPointF:
        return QPointF(self.x + self.in_x, self.y + self.in_y)

    def out_point(self) -> QPointF:
        return QPointF(self.x + self.out_x, self.y + self.out_y)

    def point(self) -> QPointF:
        return QPointF(self.x, self.y)

    @property
    def is_sharp(self) -> bool:
        return self.in_x == 0.0 and self.in_y == 0.0 and self.out_x == 0.0 and self.out_y == 0.0

    def move_to(self, x: float, y: float) -> None:
        self.x, self.y = float(x), float(y)

    def move_delta(self, dx: float, dy: float) -> None:
        self.x += dx
        self.y += dy

    def set_out_handle(self, dx: float, dy: float, symmetric: bool = True) -> None:
        self.out_x, self.out_y = float(dx), float(dy)
        if symmetric:
            self.in_x, self.in_y = -self.out_x, -self.out_y
            self.smooth = True

    def set_handle(self, which: str, dx: float, dy: float) -> None:
        """Coloca el manejador de entrada o salida (sin tocar el otro)."""
        if which == "in":
            self.in_x, self.in_y = float(dx), float(dy)
            if self.smooth:
                length = hypot(self.out_x, self.out_y) or 1.0
                scale = (hypot(dx, dy) or 1.0) / length
                self.out_x, self.out_y = -self.out_x * scale, -self.out_y * scale
        else:
            self.out_x, self.out_y = float(dx), float(dy)
            if self.smooth:
                length = hypot(self.in_x, self.in_y) or 1.0
                scale = (hypot(dx, dy) or 1.0) / length
                self.in_x, self.in_y = -self.in_x * scale, -self.in_y * scale

    def translated(self, dx: float, dy: float) -> "VectorAnchor":
        return VectorAnchor(
            self.x + dx,
            self.y + dy,
            self.in_x,
            self.in_y,
            self.out_x,
            self.out_y,
            self.smooth,
        )

    def to_dict(self) -> dict:
        return {
            "x": round(float(self.x), 3),
            "y": round(float(self.y), 3),
            "in": [round(float(self.in_x), 3), round(float(self.in_y), 3)],
            "out": [round(float(self.out_x), 3), round(float(self.out_y), 3)],
            "smooth": bool(self.smooth),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "VectorAnchor":
        handle_in = data.get("in") or [0.0, 0.0]
        handle_out = data.get("out") or [0.0, 0.0]
        return cls(
            float(data.get("x", 0.0)),
            float(data.get("y", 0.0)),
            float(handle_in[0]),
            float(handle_in[1]),
            float(handle_out[0]),
            float(handle_out[1]),
            bool(data.get("smooth", False)),
        )


@dataclass
class VectorComponent:
    """Trazado: anclas, cierre, relleno, contorno y operación booleana."""

    anchors: list[VectorAnchor] = field(default_factory=list)
    closed: bool = False
    fill: str | None = "#4d8bd0"
    stroke: str | None = None
    stroke_width: float = 0.0
    boolean: str = "combine"
    opacity: float = 1.0
    name: str = "Trazado"

    # ------------------------------------------------------------------ trazado
    def path(self) -> QPainterPath:
        path = QPainterPath()
        anchors = self.anchors
        if not anchors:
            return path
        path.moveTo(anchors[0].point())
        for current, following in zip(anchors, anchors[1:]):
            self._segment(path, current, following)
        if self.closed and len(anchors) >= 2:
            self._segment(path, anchors[-1], anchors[0])
            path.closeSubpath()
        return path

    @staticmethod
    def _segment(path: QPainterPath, start: VectorAnchor, end: VectorAnchor) -> None:
        if start.out_x == 0.0 and start.out_y == 0.0 and end.in_x == 0.0 and end.in_y == 0.0:
            path.lineTo(end.point())
        else:
            path.cubicTo(start.out_point(), end.in_point(), end.point())

    def bounds(self) -> QRectF:
        return self.path().boundingRect()

    def translated(self, dx: float, dy: float) -> "VectorComponent":
        return VectorComponent(
            anchors=[anchor.translated(dx, dy) for anchor in self.anchors],
            closed=self.closed,
            fill=self.fill,
            stroke=self.stroke,
            stroke_width=self.stroke_width,
            boolean=self.boolean,
            opacity=self.opacity,
            name=self.name,
        )

    def copy(self) -> "VectorComponent":
        return self.translated(0.0, 0.0)

    def fill_color(self) -> QColor | None:
        return _color(self.fill, self.opacity)

    def stroke_color(self) -> QColor | None:
        return _color(self.stroke, self.opacity)

    # ------------------------------------------------------------- serialización
    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "closed": bool(self.closed),
            "fill": self.fill,
            "stroke": self.stroke,
            "stroke_width": float(self.stroke_width),
            "boolean": self.boolean if self.boolean in BOOLEAN_LABELS else "combine",
            "opacity": float(self.opacity),
            "anchors": [anchor.to_dict() for anchor in self.anchors],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "VectorComponent":
        boolean = str(data.get("boolean", "combine"))
        return cls(
            anchors=[VectorAnchor.from_dict(item) for item in data.get("anchors", [])],
            closed=bool(data.get("closed", False)),
            fill=data.get("fill"),
            stroke=data.get("stroke"),
            stroke_width=float(data.get("stroke_width", 0.0)),
            boolean=boolean if boolean in BOOLEAN_LABELS else "combine",
            opacity=float(data.get("opacity", 1.0)),
            name=str(data.get("name", "Trazado")),
        )


def combine_paths(components: list[VectorComponent]) -> QPainterPath:
    """Aplica las operaciones booleanas de los componentes en orden."""
    result = QPainterPath()
    for component in components:
        piece = component.path()
        if piece.isEmpty():
            continue
        mode = component.boolean if component.boolean in BOOLEAN_LABELS else "combine"
        if result.isEmpty() or mode == "combine":
            result = result.united(piece)
        elif mode == "subtract":
            result = result.subtracted(piece)
        elif mode == "intersect":
            result = result.intersected(piece)
        elif mode == "exclude":
            overlap = result.intersected(piece)
            result = result.united(piece).subtracted(overlap)
    return result


def draw_components(painter: QPainter, components: list[VectorComponent]) -> None:
    """Dibuja los componentes combinados con el estilo del trazado superior."""
    path = combine_paths(components)
    if path.isEmpty():
        return
    top = components[-1] if components else None
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    if top is not None:
        brush = top.fill_color()
        painter.setBrush(brush if brush is not None else Qt.BrushStyle.NoBrush)
        stroke = top.stroke_color()
        if stroke is not None and top.stroke_width > 0:
            pen = QPen(stroke, float(top.stroke_width))
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
        else:
            painter.setPen(Qt.PenStyle.NoPen)
    painter.drawPath(path)
    painter.restore()


# --------------------------------------------------------------------- formas
def _anchor(x: float, y: float, in_dx: float = 0.0, in_dy: float = 0.0,
            out_dx: float = 0.0, out_dy: float = 0.0, smooth: bool = False) -> VectorAnchor:
    return VectorAnchor(x, y, in_dx, in_dy, out_dx, out_dy, smooth)


def rect_component(rect: QRectF, radius: float = 0.0) -> list[VectorAnchor]:
    x0, y0 = rect.left(), rect.top()
    x1, y1 = rect.right(), rect.bottom()
    radius = max(0.0, min(float(radius), min(rect.width(), rect.height()) / 2.0))
    if radius <= 0.5:
        return [
            _anchor(x0, y0),
            _anchor(x1, y0),
            _anchor(x1, y1),
            _anchor(x0, y1),
        ]
    k = radius * KAPPA
    return [
        _anchor(x0 + radius, y0, -k, 0.0, 0.0, 0.0),
        _anchor(x1 - radius, y0, 0.0, 0.0, k, 0.0),
        _anchor(x1, y0 + radius, 0.0, -k, 0.0, 0.0),
        _anchor(x1, y1 - radius, 0.0, 0.0, 0.0, k),
        _anchor(x1 - radius, y1, k, 0.0, 0.0, 0.0),
        _anchor(x0 + radius, y1, 0.0, 0.0, -k, 0.0),
        _anchor(x0, y1 - radius, 0.0, k, 0.0, 0.0),
        _anchor(x0, y0 + radius, 0.0, 0.0, 0.0, -k),
    ]


def ellipse_component(rect: QRectF) -> list[VectorAnchor]:
    cx, cy = rect.center().x(), rect.center().y()
    rx, ry = rect.width() / 2.0, rect.height() / 2.0
    kx, ky = rx * KAPPA, ry * KAPPA
    return [
        _anchor(cx, cy - ry, -kx, 0.0, kx, 0.0, True),
        _anchor(cx + rx, cy, 0.0, -ky, 0.0, ky, True),
        _anchor(cx, cy + ry, kx, 0.0, -kx, 0.0, True),
        _anchor(cx - rx, cy, 0.0, ky, 0.0, -ky, True),
    ]


def polygon_component(rect: QRectF, sides: int = 6, star: bool = False,
                      star_ratio: float = 0.5) -> list[VectorAnchor]:
    sides = max(3, min(24, int(sides)))
    cx, cy = rect.center().x(), rect.center().y()
    rx, ry = rect.width() / 2.0, rect.height() / 2.0
    ratio = max(0.1, min(1.0, float(star_ratio)))
    anchors: list[VectorAnchor] = []
    count = sides * 2 if star else sides
    for index in range(count):
        angle = radians(-90.0 + index * (360.0 / count))
        scale = 1.0 if not star or index % 2 == 0 else ratio
        anchors.append(_anchor(cx + cos(angle) * rx * scale, cy + sin(angle) * ry * scale))
    return anchors


def arrow_component(start: QPointF, end: QPointF, width: float) -> list[VectorAnchor]:
    """Flecha sólida editable: cuerpo y punta como un único polígono cerrado."""
    x0, y0 = start.x(), start.y()
    x1, y1 = end.x(), end.y()
    length = hypot(x1 - x0, y1 - y0)
    if length < 1e-6:
        return [_anchor(x0, y0), _anchor(x1, y1)]
    ux, uy = (x1 - x0) / length, (y1 - y0) / length
    half = max(float(width), 1.0) / 2.0
    head_length = max(min(length * 0.42, length), 12.0)
    head_half = max(half * 3.2, 12.0)
    base_x, base_y = x1 - ux * head_length, y1 - uy * head_length
    px, py = -uy, ux
    return [
        _anchor(x0 + px * half, y0 + py * half),
        _anchor(base_x + px * half, base_y + py * half),
        _anchor(base_x + px * head_half, base_y + py * head_half),
        _anchor(x1, y1),
        _anchor(base_x - px * head_half, base_y - py * head_half),
        _anchor(base_x - px * half, base_y - py * half),
        _anchor(x0 - px * half, y0 - py * half),
    ]


def shape_component(
    kind: str,
    start: tuple[float, float],
    end: tuple[float, float],
    fill: str | None = "#4d8bd0",
    stroke: str | None = "#f5f5f5",
    stroke_width: float = 4.0,
    radius: float = 0.0,
    sides: int = 6,
    star_ratio: float = 0.5,
    boolean: str = "combine",
    name: str | None = None,
) -> VectorComponent:
    """Convierte una forma en un componente vectorial editable."""
    x0, y0 = float(start[0]), float(start[1])
    x1, y1 = float(end[0]), float(end[1])
    rect = QRectF(QPointF(min(x0, x1), min(y0, y1)), QPointF(max(x0, x1), max(y0, y1)))
    label = VECTOR_SHAPE_LABELS.get(kind, "Forma")
    if kind == "rect":
        anchors, closed = rect_component(rect, radius), True
    elif kind == "ellipse":
        anchors, closed = ellipse_component(rect), True
    elif kind == "polygon":
        anchors, closed = polygon_component(rect, sides), True
    elif kind == "star":
        anchors, closed = polygon_component(rect, sides, star=True, star_ratio=star_ratio), True
    elif kind == "arrow":
        anchors, closed = arrow_component(QPointF(x0, y0), QPointF(x1, y1), stroke_width), True
    else:  # línea
        anchors, closed = [_anchor(x0, y0), _anchor(x1, y1)], False
    if kind in ("line", "arrow"):
        fill = None if kind == "line" else fill
        stroke = stroke or fill
        if kind == "arrow" and fill is None:
            fill = stroke
    return VectorComponent(
        anchors=anchors,
        closed=closed,
        fill=fill,
        stroke=stroke,
        stroke_width=float(stroke_width),
        boolean=boolean if boolean in BOOLEAN_LABELS else "combine",
        name=name or label,
    )


def component_from_path(path: QPainterPath, **kwargs) -> list[VectorComponent]:
    """Convierte un `QPainterPath` en componentes con anclas (aplanado)."""
    fill = kwargs.get("fill", "#4d8bd0")
    stroke = kwargs.get("stroke")
    width = float(kwargs.get("stroke_width", 0.0))
    boolean = kwargs.get("boolean", "combine")
    name = kwargs.get("name", "Trazado")
    components: list[VectorComponent] = []
    for polygon in path.toSubpathPolygons():
        points = [QPointF(point) for point in polygon]
        if len(points) > 1 and points[0] == points[-1]:
            points.pop()
        if len(points) < 2:
            continue
        components.append(
            VectorComponent(
                anchors=[_anchor(point.x(), point.y()) for point in points],
                closed=True,
                fill=fill,
                stroke=stroke,
                stroke_width=width,
                boolean=boolean,
                name=name,
            )
        )
    return components


# ------------------------------------------------------------------------ capa
class VectorLayer(Layer):
    """Capa no destructiva: los trazados manda, el ráster es solo respaldo."""

    kind = "vector"

    def __init__(self, name: str, width: int, height: int,
                 components: list[VectorComponent] | None = None) -> None:
        super().__init__(name, np.zeros((max(1, int(height)), max(1, int(width)), 4), np.uint8))
        self.components: list[VectorComponent] = list(components or [])
        self._path_cache: QPainterPath | None = None
        self._array_cache: np.ndarray | None = None

    # ------------------------------------------------------------------ trazado
    def path(self) -> QPainterPath:
        if self._path_cache is None:
            self._path_cache = combine_paths(self.components)
        return self._path_cache

    def touch(self) -> None:
        """Invalida las cachés tras editar anclas o componentes."""
        self._path_cache = None
        self._array_cache = None

    @property
    def element_count(self) -> int:
        return sum(len(component.anchors) for component in self.components)

    def add_component(self, component: VectorComponent) -> None:
        self.components.append(component)
        self.touch()

    def remove_component(self, index: int) -> bool:
        if not 0 <= index < len(self.components):
            return False
        del self.components[index]
        self.touch()
        return True

    def clear_components(self) -> None:
        self.components.clear()
        self.touch()

    def combine_components(self) -> int:
        """Fusiona los trazados en el resultado definitivo de las operaciones."""
        if len(self.components) <= 1:
            if self.components:
                self.components[0].boolean = "combine"
            return len(self.components)
        path = self.path()
        top = self.components[-1]
        merged = component_from_path(
            path,
            fill=top.fill,
            stroke=top.stroke,
            stroke_width=top.stroke_width,
            boolean="combine",
            name="Trazado combinado",
        )
        self.components = merged
        self.touch()
        return len(merged)

    # ------------------------------------------------------------------ ráster
    def render_array(self) -> np.ndarray:
        """Rasteriza el trazado (respaldo para composición y miniaturas)."""
        if self._array_cache is not None:
            return self._array_cache
        width, height = self.width, self.height
        image = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        draw_components(painter, self.components)
        painter.end()
        converted = image.convertToFormat(QImage.Format.Format_RGBA8888)
        pointer = converted.bits()
        pointer.setsize(converted.sizeInBytes())
        buffer = np.frombuffer(pointer, dtype=np.uint8, count=converted.sizeInBytes())
        stride = converted.bytesPerLine() // 4
        array = buffer.reshape(height, stride, 4)[:, :width].copy()
        self._array_cache = np.ascontiguousarray(array)
        return self._array_cache

    @property
    def pixels(self) -> np.ndarray:  # type: ignore[override]
        return self.render_array()

    @property
    def image(self):  # type: ignore[override]
        from PIL import Image

        return Image.fromarray(self.render_array())

    def display_pixels(self) -> np.ndarray:
        array = np.array(self.render_array(), dtype=np.uint8, copy=True)
        if self.mask is not None:
            array[..., 3] = (
                array[..., 3].astype(np.uint16) * self.mask.astype(np.uint16) // 255
            ).astype(np.uint8)
        return array

    def paint(self, painter: QPainter) -> None:
        """Dibuja los trazados nítidos (usado por el lienzo)."""
        draw_components(painter, self.components)

    def resize_canvas(self, width: int, height: int) -> None:
        width, height = max(1, int(width)), max(1, int(height))
        if (width, height) == (self.width, self.height):
            return
        self.set_pixels(np.zeros((height, width, 4), np.uint8))
        self.touch()

    def translated_components(self, dx: float, dy: float) -> list[VectorComponent]:
        return [component.translated(dx, dy) for component in self.components]

    # ------------------------------------------------------------- serialización
    def to_dict(self) -> dict:
        return {
            "components": [component.to_dict() for component in self.components],
        }

    def load_dict(self, data: dict | None) -> None:
        self.components = [
            VectorComponent.from_dict(item) for item in (data or {}).get("components", [])
        ]
        self.touch()

    @classmethod
    def from_dict(cls, name: str, width: int, height: int, data: dict | None) -> "VectorLayer":
        layer = cls(name, width, height)
        layer.load_dict(data)
        return layer

    # ---------------------------------------------------------- edición directa
    def hit_anchor(self, x: float, y: float, tolerance: float) -> tuple[int, int] | None:
        """Devuelve (componente, ancla) más cercano dentro de la tolerancia."""
        best: tuple[float, int, int] | None = None
        for ci, component in enumerate(self.components):
            for ai, anchor in enumerate(component.anchors):
                distance = hypot(anchor.x - x, anchor.y - y)
                if distance <= tolerance and (best is None or distance < best[0]):
                    best = (distance, ci, ai)
        return (best[1], best[2]) if best is not None else None

    def hit_handle(self, x: float, y: float, tolerance: float) -> tuple[int, int, str] | None:
        """Devuelve (componente, ancla, "in"|"out") del manejador más cercano."""
        best: tuple[float, int, int, str] | None = None
        for ci, component in enumerate(self.components):
            for ai, anchor in enumerate(component.anchors):
                for which, hx, hy in (
                    ("in", anchor.x + anchor.in_x, anchor.y + anchor.in_y),
                    ("out", anchor.x + anchor.out_x, anchor.y + anchor.out_y),
                ):
                    if hx == anchor.x and hy == anchor.y:
                        continue
                    distance = hypot(hx - x, hy - y)
                    if distance <= tolerance and (best is None or distance < best[0]):
                        best = (distance, ci, ai, which)
        return (best[1], best[2], best[3]) if best is not None else None

    def hit_component(self, x: float, y: float) -> int | None:
        """Índice del componente cuyo relleno contiene el punto."""
        for index in range(len(self.components) - 1, -1, -1):
            if self.components[index].path().contains(QPointF(x, y)):
                return index
        return None

    def component_index_for_anchor(self, component_index: int) -> int:
        return max(0, min(int(component_index), len(self.components) - 1))

    def __repr__(self) -> str:  # pragma: no cover - ayuda de depuración
        return (
            f"<VectorLayer {self.name!r} {len(self.components)} trazado(s) "
            f"{self.element_count} ancla(s)>"
        )


def selection_from_path(width: int, height: int, path: QPainterPath) -> Selection | None:
    """Convierte un trazado en una selección de píxeles con bordes suaves."""
    if path.isEmpty():
        return None
    image = QImage(max(1, width), max(1, height), QImage.Format.Format_Grayscale8)
    image.fill(0)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#ffffff"))
    painter.drawPath(path)
    painter.end()
    pointer = image.bits()
    pointer.setsize(image.sizeInBytes())
    buffer = np.frombuffer(pointer, dtype=np.uint8, count=image.sizeInBytes())
    mask = buffer.reshape(image.height(), image.bytesPerLine())[:, : image.width()] > 127
    if not mask.any():
        return None
    return Selection(np.ascontiguousarray(mask))
