"""Lienzo interactivo de Craneo Studio.

Tablero de ajedrez para la transparencia, zoom con Ctrl + rueda, paneo con
Espacio + arrastre, manejadores de transformación, herramientas de pintura y
selecciones con "hormigas marchando".
"""

from __future__ import annotations

from enum import Enum
from math import atan2, ceil, copysign, cos, degrees, hypot, pi, radians, sin

import numpy as np
from PyQt6.QtCore import QLineF, QPoint, QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QTransform,
)
from PyQt6.QtWidgets import (
    QGraphicsItem,
    QGraphicsLineItem,
    QGraphicsObject,
    QGraphicsPathItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsView,
)

from core.document import Document, Layer
from core.effects import render_layer_effects
from core.guides import (
    GRID_COLOR,
    GUIDE_COLOR,
    HORIZONTAL,
    SMART_GUIDE_COLOR,
    VERTICAL,
)
from core.transform import (
    TRANSFORM_LABELS,
    layer_corners,
    layer_qtransform,
    quad_for_drag,
    skew_delta,
)
from core.painting import (
    CloneStampSession,
    MaskStrokeSession,
    PaintSettings,
    SpongeSession,
    StrokeSession,
    ToneStrokeSession,
)
from core.retouch import stroke_mask
from core.selection import Selection
from core.shapes import constrain_points
from core.vector import BOOLEAN_LABELS, VectorAnchor, VectorComponent, VectorLayer, shape_component
from ui.rulers import Ruler, RulerCorner

MIN_ZOOM = 0.02
MAX_ZOOM = 32.0

CHECKER_DARK = "#2a2a2a"
CHECKER_LIGHT = "#3a3a3a"

ACCENT = QColor("#4d8bd0")
ANTS_DARK = QColor("#101010")
ANTS_LIGHT = QColor("#f5f5f5")


class Tool(str, Enum):
    MOVE = "move"
    HAND = "hand"
    ZOOM = "zoom"
    CROP = "crop"
    BRUSH = "brush"
    ERASER = "eraser"
    BUCKET = "bucket"
    GRADIENT = "gradient"
    EYEDROPPER = "eyedropper"
    SELECT_RECT = "select_rect"
    SELECT_ELLIPSE = "select_ellipse"
    SELECT_MAGNETIC = "select_magnetic"
    SELECT_LASSO = "select_lasso"
    SELECT_WAND = "select_wand"
    PATCH = "patch"
    SPONGE = "sponge"
    TEXT = "text"
    SHAPE = "shape"
    HEAL = "heal"
    CLONE = "clone"
    DODGE = "dodge"
    BLUR = "blur"
    SELECT_POLYGON = "select_polygon"
    PEN = "pen"
    PATH_SELECT = "path_select"


PAINT_TOOLS = (Tool.BRUSH, Tool.ERASER)
#: Herramientas que escriben píxeles y necesitan una capa ráster.
RASTER_TOOLS = (
    Tool.BRUSH,
    Tool.ERASER,
    Tool.CLONE,
    Tool.DODGE,
    Tool.BLUR,
    Tool.HEAL,
    Tool.PATCH,
    Tool.SPONGE,
)
SHAPE_TOOLS = (Tool.SHAPE,)
VECTOR_TOOLS = (Tool.PEN, Tool.PATH_SELECT, Tool.SHAPE)

# Modo de fusión de Qt usado al dibujar cada capa sobre las inferiores.
BLEND_COMPOSITION = {
    "normal": QPainter.CompositionMode.CompositionMode_SourceOver,
    "multiply": QPainter.CompositionMode.CompositionMode_Multiply,
    "screen": QPainter.CompositionMode.CompositionMode_Screen,
    "overlay": QPainter.CompositionMode.CompositionMode_Overlay,
    "soft_light": QPainter.CompositionMode.CompositionMode_SoftLight,
}


def pil_to_qimage(image) -> QImage:
    """Convierte una imagen Pillow RGBA a QImage (copia propia de los datos)."""
    if image.mode != "RGBA":
        image = image.convert("RGBA")
    data = image.tobytes("raw", "RGBA")
    qimage = QImage(
        data,
        image.width,
        image.height,
        image.width * 4,
        QImage.Format.Format_RGBA8888,
    )
    return qimage.copy()


def qimage_from_array(array: np.ndarray) -> QImage:
    """QImage propia a partir de un array RGBA contiguo."""
    data = np.ascontiguousarray(array)
    height, width = data.shape[:2]
    image = QImage(
        data.data,
        width,
        height,
        int(data.strides[0]),
        QImage.Format.Format_RGBA8888,
    )
    return image.copy()


def shape_preview_path(
    kind: str,
    start: QPointF,
    end: QPointF,
    radius: float = 0.0,
    sides: int = 6,
    star_ratio: float = 0.5,
    stroke_width: float = 4.0,
) -> QPainterPath:
    """Vista previa exacta de la forma (mismo trazado que la capa vectorial)."""
    component = shape_component(
        kind,
        (start.x(), start.y()),
        (end.x(), end.y()),
        radius=radius,
        sides=sides,
        star_ratio=star_ratio,
        stroke_width=stroke_width,
    )
    return component.path()


def checker_brush(tile: int = 12) -> QBrush:
    """Crea el patrón de tablero de ajedrez para representar transparencia."""
    pixmap = QPixmap(tile * 2, tile * 2)
    pixmap.fill(QColor(CHECKER_DARK))
    painter = QPainter(pixmap)
    painter.fillRect(0, 0, tile, tile, QColor(CHECKER_LIGHT))
    painter.fillRect(tile, tile, tile, tile, QColor(CHECKER_LIGHT))
    painter.end()
    return QBrush(pixmap)


def selection_path(selection: Selection | None) -> QPainterPath:
    """Contorno de la selección en coordenadas de documento."""
    path = QPainterPath()
    if selection is None or selection.is_empty:
        return path

    if selection.outline and len(selection.outline) > 2:
        points = selection.outline
        path.moveTo(points[0][0], points[0][1])
        for x, y in points[1:]:
            path.lineTo(x, y)
        path.closeSubpath()
        return path

    mask = selection.mask
    above = np.zeros_like(mask)
    above[1:] = mask[:-1]
    below = np.zeros_like(mask)
    below[:-1] = mask[1:]
    left_of = np.zeros_like(mask)
    left_of[:, 1:] = mask[:, :-1]
    right_of = np.zeros_like(mask)
    right_of[:, :-1] = mask[:, 1:]

    edges = (
        (mask & ~above, "top"),
        (mask & ~below, "bottom"),
        (mask & ~left_of, "left"),
        (mask & ~right_of, "right"),
    )
    total = sum(int(edge.sum()) for edge, _ in edges)
    if total == 0:
        return path
    if total > 80000:
        bounds = selection.bounds
        if bounds is not None:
            path.addRect(QRectF(*[float(value) for value in bounds]))
        return path

    for edge, kind in edges:
        for y, x in np.argwhere(edge):
            if kind == "top":
                path.moveTo(float(x), float(y))
                path.lineTo(float(x + 1), float(y))
            elif kind == "bottom":
                path.moveTo(float(x), float(y + 1))
                path.lineTo(float(x + 1), float(y + 1))
            elif kind == "left":
                path.moveTo(float(x), float(y))
                path.lineTo(float(x), float(y + 1))
            else:
                path.moveTo(float(x + 1), float(y))
                path.lineTo(float(x + 1), float(y + 1))
    return path


class LayerItem(QGraphicsItem):
    """Elemento gráfico de una capa: dibuja su QImage sobre el buffer NumPy."""

    def __init__(self, layer: Layer, view: "CanvasView") -> None:
        super().__init__()
        self.layer = layer
        self._view = view
        self._buffer = layer.pixels
        self._image = QImage()
        self._fx_image: QImage | None = None
        self._fx_pad = 0
        self._fx_scale = (layer.transform.scale_x, layer.transform.scale_y)
        self.refresh_image()
        self.apply_transform()
        self.refresh_effects()

    def refresh_image(self) -> None:
        pixels = np.ascontiguousarray(self.layer.display_pixels())
        if getattr(self.layer, "clipped", False):
            # Máscara de recorte: el alfa se limita a la silueta de la base.
            clip = self._view.document.clip_alpha_local(self.layer)
            if clip is not None:
                pixels = np.array(pixels, dtype=np.uint8, copy=True)
                pixels[..., 3] = (
                    pixels[..., 3].astype(np.uint16) * clip.astype(np.uint16) // 255
                ).astype(np.uint8)
                pixels = np.ascontiguousarray(pixels)
        self._buffer = pixels
        height, width = pixels.shape[:2]
        self._image = QImage(
            pixels.data,
            width,
            height,
            int(pixels.strides[0]),
            QImage.Format.Format_RGBA8888,
        )
        self.prepareGeometryChange()
        self.update()

    def effects_padding(self) -> int:
        """Relleno local necesario para dibujar contorno, sombra y resplandor."""
        effects = self.layer.effects
        if effects is None or effects.is_empty:
            return 0
        transform = self.layer.transform
        scale = min(abs(transform.scale_x), abs(transform.scale_y))
        scale = max(scale, 1e-6)
        return int(ceil(effects.padding() / scale))

    def refresh_effects(self) -> None:
        """Regenera la imagen de efectos (caché) sin tocar los píxeles de la capa."""
        pad = self.effects_padding()
        changed = pad != self._fx_pad or self._fx_image is None
        self._fx_pad = pad
        if pad:
            array = render_layer_effects(self.layer.pixels, self.layer.effects, pad)
            self._fx_image = qimage_from_array(array)
        else:
            self._fx_image = None
        if changed or pad:
            self.prepareGeometryChange()
            self.update()

    def boundingRect(self) -> QRectF:  # noqa: N802 (API Qt)
        pad = float(self._fx_pad)
        return QRectF(
            -pad,
            -pad,
            float(self.layer.width) + pad * 2,
            float(self.layer.height) + pad * 2,
        )

    def paint(self, painter: QPainter, option, widget=None) -> None:  # noqa: N802
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.save()
        mode = BLEND_COMPOSITION.get(self.layer.blend_mode)
        if mode is not None:
            painter.setCompositionMode(mode)
        if self._fx_image is not None:
            pad = float(self._fx_pad)
            painter.drawImage(
                QRectF(
                    -pad,
                    -pad,
                    float(self.layer.width) + pad * 2,
                    float(self.layer.height) + pad * 2,
                ),
                self._fx_image,
            )
        painter.drawImage(
            QRectF(0.0, 0.0, float(self.layer.width), float(self.layer.height)),
            self._image,
        )
        painter.restore()

    def shape(self) -> QPainterPath:  # noqa: N802 (API Qt)
        path = QPainterPath()
        path.addRect(self.boundingRect())
        return path

    def apply_transform(self) -> None:
        layer = self.layer
        self.setTransform(layer_qtransform(layer))
        self.setOpacity(max(0.0, min(1.0, layer.opacity)))
        self.setVisible(layer.visible)
        scale = (layer.transform.scale_x, layer.transform.scale_y)
        if scale != self._fx_scale:
            self._fx_scale = scale
            if self._fx_image is not None:
                self.refresh_effects()

    def local_corners(self) -> list[QPointF]:
        width, height = self.layer.width, self.layer.height
        return [QPointF(0, 0), QPointF(width, 0), QPointF(width, height), QPointF(0, height)]

    def mousePressEvent(self, event) -> None:  # noqa: N802 (API Qt)
        if event.button() == Qt.MouseButton.LeftButton and self._view.tool == Tool.MOVE:
            self._view.document.set_active_layer(self.layer)
            event.accept()
            return
        super().mousePressEvent(event)


class VectorItem(LayerItem):
    """Capa vectorial: dibuja el `QPainterPath` nítido a cualquier zoom."""

    def refresh_image(self) -> None:
        if getattr(self.layer, "clipped", False):
            # Con máscara de recorte se usa el ráster recortado (alfa exacto).
            LayerItem.refresh_image(self)
            return
        # No hay ráster que refrescar: el trazado se pinta directamente.
        self.prepareGeometryChange()
        self.update()

    def paint(self, painter: QPainter, option, widget=None) -> None:  # noqa: N802
        if getattr(self.layer, "clipped", False) and not self._image.isNull():
            LayerItem.paint(self, painter, option, widget)
            return
        painter.save()
        mode = BLEND_COMPOSITION.get(self.layer.blend_mode)
        if mode is not None:
            painter.setCompositionMode(mode)
        if self._fx_image is not None:
            pad = float(self._fx_pad)
            painter.drawImage(
                QRectF(
                    -pad,
                    -pad,
                    float(self.layer.width) + pad * 2,
                    float(self.layer.height) + pad * 2,
                ),
                self._fx_image,
            )
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self.layer.paint(painter)
        painter.restore()


class VectorOverlay(QGraphicsItem):
    """Anclas y manejadores Bézier del trazado activo o en construcción."""

    HANDLE_SIZE = 7.0
    HIT_RADIUS = 7.0

    def __init__(self, view: "CanvasView") -> None:
        super().__init__()
        self._view = view
        self._anchors: list[QPointF] = []
        self._handles: list[tuple[QPointF, QPointF]] = []
        self._bounds = QRectF()
        self.setZValue(9_400.0)
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.hide()

    def refresh(self) -> None:
        view = self._view
        layer = view.document.active_layer
        component = view.pen_component()
        anchors: list[QPointF] = []
        handles: list[tuple[QPointF, QPointF]] = []

        if component is not None:
            anchors = [QPointF(anchor.x, anchor.y) for anchor in component.anchors]
            handles = [
                (QPointF(anchor.x, anchor.y), QPointF(anchor.x + hx, anchor.y + hy))
                for anchor in component.anchors
                for hx, hy in ((anchor.in_x, anchor.in_y), (anchor.out_x, anchor.out_y))
                if (hx, hy) != (0.0, 0.0)
            ]
        elif view.tool in (Tool.PATH_SELECT, Tool.PEN) and isinstance(layer, VectorLayer):
            item = view.layer_item(layer)
            if item is not None:
                for stored in layer.components:
                    for anchor in stored.anchors:
                        point = item.mapToScene(QPointF(anchor.x, anchor.y))
                        anchors.append(point)
                        for hx, hy in ((anchor.in_x, anchor.in_y), (anchor.out_x, anchor.out_y)):
                            if (hx, hy) == (0.0, 0.0):
                                continue
                            handle = item.mapToScene(QPointF(anchor.x + hx, anchor.y + hy))
                            handles.append((point, handle))

        bounds = QRectF()
        zoom = max(view.zoom, 1e-6)
        radius = (self.HANDLE_SIZE + 4.0) / zoom
        for point in anchors:
            bounds = bounds.united(
                QRectF(point.x() - radius, point.y() - radius, radius * 2, radius * 2)
            )
        for start, handle in handles:
            bounds = bounds.united(
                QRectF(handle.x() - radius, handle.y() - radius, radius * 2, radius * 2)
            )
            bounds = bounds.united(
                QRectF(
                    min(start.x(), handle.x()),
                    min(start.y(), handle.y()),
                    abs(handle.x() - start.x()) or 1.0,
                    abs(handle.y() - start.y()) or 1.0,
                )
            )

        self.prepareGeometryChange()
        self._anchors = anchors
        self._handles = handles
        self._bounds = bounds.adjusted(-4.0, -4.0, 4.0, 4.0)
        self.setVisible(bool(anchors))
        self.update()

    def boundingRect(self) -> QRectF:  # noqa: N802 (API Qt)
        return self._bounds

    def paint(self, painter: QPainter, option, widget=None) -> None:  # noqa: N802
        zoom = max(self._view.zoom, 1e-6)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        guide = QPen(QColor("#6fa8e0"), 0)
        guide.setCosmetic(True)
        painter.setPen(guide)
        for start, handle in self._handles:
            painter.drawLine(start, handle)
            radius = 3.0 / zoom
            painter.setBrush(QColor("#8fc4f0"))
            painter.drawEllipse(handle, radius, radius)

        half = self.HANDLE_SIZE / 2.0 / zoom
        painter.setPen(QPen(QColor("#101010"), 0))
        painter.setBrush(QColor("#ffffff"))
        for point in self._anchors:
            painter.drawRect(QRectF(point.x() - half, point.y() - half, half * 2, half * 2))


class TransformOverlay(QGraphicsObject):
    """Marco de selección con manejadores de esquina y de rotación."""

    HANDLE_SIZE = 9.0  # píxeles de pantalla
    ROTATE_OFFSET = 26.0
    HIT_RADIUS = 11.0

    def __init__(self, view: "CanvasView") -> None:
        super().__init__()
        self._view = view
        self._mode: str | None = None
        self._corner_index = -1
        self._corners: list[QPointF] = []
        self._handle_rects: list[QRectF] = []
        self._rotate_point: QPointF | None = None
        self._top_mid = QPointF()
        self._bounds = QRectF()
        self._anchor = QPointF()
        self._press = QPointF()
        self._start_pos = (0.0, 0.0)
        self._start_scale = (1.0, 1.0)
        self._rotate_offset = 0.0
        self._start_quad: list[tuple[float, float]] | None = None
        self._start_skew = (0.0, 0.0)
        self._label = "Transformar capa"
        self.setZValue(10_000.0)
        self.setAcceptedMouseButtons(Qt.MouseButton.LeftButton)
        self.hide()

    # -------------------------------------------------------------- geometría
    def boundingRect(self) -> QRectF:  # noqa: N802 (API Qt)
        return self._bounds

    def _clear_geometry(self) -> None:
        self.prepareGeometryChange()
        self._corners = []
        self._handle_rects = []
        self._rotate_point = None
        self._bounds = QRectF()
        self.hide()

    def refresh(self) -> None:
        """Recalcula el marco a partir de la capa activa y del zoom actual."""
        document = self._view.document
        layer = document.active_layer
        item = self._view.layer_item(layer) if layer is not None else None
        if layer is None or item is None or not layer.visible or self._view.tool != Tool.MOVE:
            self._clear_geometry()
            return

        corners = [item.mapToScene(point) for point in item.local_corners()]
        zoom = max(self._view.zoom, 1e-6)
        half = self.HANDLE_SIZE / 2.0 / zoom
        handle_rects = [
            QRectF(corner.x() - half, corner.y() - half, half * 2, half * 2)
            for corner in corners
        ]

        top_mid = QPointF(
            (corners[0].x() + corners[1].x()) / 2.0,
            (corners[0].y() + corners[1].y()) / 2.0,
        )
        center = QPointF(
            (corners[0].x() + corners[2].x()) / 2.0,
            (corners[0].y() + corners[2].y()) / 2.0,
        )
        dx, dy = top_mid.x() - center.x(), top_mid.y() - center.y()
        length = hypot(dx, dy) or 1.0
        offset = self.ROTATE_OFFSET / zoom
        rotate_point = QPointF(
            top_mid.x() + dx / length * offset,
            top_mid.y() + dy / length * offset,
        )

        bounds = QPolygonF(corners).boundingRect()
        for rect in handle_rects:
            bounds = bounds.united(rect.adjusted(-2.0, -2.0, 2.0, 2.0))
        rotate_radius = 6.0 / zoom
        bounds = bounds.united(
            QRectF(
                rotate_point.x() - rotate_radius,
                rotate_point.y() - rotate_radius,
                rotate_radius * 2,
                rotate_radius * 2,
            )
        )

        self.prepareGeometryChange()
        self._corners = corners
        self._handle_rects = handle_rects
        self._rotate_point = rotate_point
        self._top_mid = top_mid
        self._bounds = bounds.adjusted(-2.0, -2.0, 2.0, 2.0)
        self.show()
        self.update()

    # ---------------------------------------------------------------- dibujado
    def paint(self, painter: QPainter, option, widget=None) -> None:  # noqa: N802
        if len(self._corners) != 4:
            return
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        zoom = max(self._view.zoom, 1e-6)

        frame = QPen(ACCENT, 0)
        frame.setCosmetic(True)
        painter.setPen(frame)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPolygon(QPolygonF(self._corners))

        if self._rotate_point is not None:
            connector = QPen(ACCENT, 0)
            connector.setCosmetic(True)
            painter.setPen(connector)
            painter.drawLine(self._top_mid, self._rotate_point)
            radius = 5.0 / zoom
            painter.setBrush(QColor("#f2f2f2"))
            painter.setPen(QPen(QColor("#1b1b1b"), 0))
            painter.drawEllipse(self._rotate_point, radius, radius)

        painter.setPen(QPen(QColor("#151515"), 0))
        painter.setBrush(QColor("#f2f2f2"))
        for rect in self._handle_rects:
            painter.drawRect(rect)

    def shape(self) -> QPainterPath:  # noqa: N802 (API Qt)
        path = QPainterPath()
        if len(self._corners) != 4:
            return path
        path.addPolygon(QPolygonF(self._corners))
        path.closeSubpath()
        for rect in self._handle_rects:
            path.addRect(rect)
        if self._rotate_point is not None:
            radius = 6.0 / max(self._view.zoom, 1e-6)
            path.addEllipse(self._rotate_point, radius, radius)
        return path

    # ----------------------------------------------------------------- eventos
    def mousePressEvent(self, event) -> None:  # noqa: N802
        layer = self._view.document.active_layer
        if layer is None or len(self._corners) != 4:
            event.ignore()
            return

        position = event.scenePos()
        zoom = max(self._view.zoom, 1e-6)
        self._mode = None

        if self._rotate_point is not None:
            distance = hypot(
                position.x() - self._rotate_point.x(),
                position.y() - self._rotate_point.y(),
            )
            if distance <= (self.HIT_RADIUS + 3.0) / zoom:
                self._mode = "rotate"
                self._label = "Rotar capa"
                angle = degrees(
                    atan2(
                        position.y() - layer.transform.y,
                        position.x() - layer.transform.x,
                    )
                )
                self._rotate_offset = layer.transform.rotation - (angle + 90.0)

        if self._mode is None:
            for index, rect in enumerate(self._handle_rects):
                expanded = rect.adjusted(-3.0 / zoom, -3.0 / zoom, 3.0 / zoom, 3.0 / zoom)
                if expanded.contains(position):
                    self._mode = "scale"
                    mode = self._view.transform_mode()
                    self._label = {
                        "skew": "Sesgar capa",
                        "distort": "Distorsionar capa",
                        "perspective": "Perspectiva de capa",
                    }.get(mode, "Escalar capa")
                    self._corner_index = index
                    self._start_scale = (
                        layer.transform.scale_x,
                        layer.transform.scale_y,
                    )
                    self._start_quad = layer_corners(layer)
                    self._start_skew = (
                        float(getattr(layer.transform, "skew_x", 0.0)),
                        float(getattr(layer.transform, "skew_y", 0.0)),
                    )
                    self._press = position
                    self._anchor = self._corners[(index + 2) % 4]
                    break

        if self._mode is None:
            # En PyQt6 containsPoint exige explícitamente la regla de relleno.
            if QPolygonF(self._corners).containsPoint(position, Qt.FillRule.OddEvenFill):
                self._mode = "move"
                self._label = "Mover capa"
                self._start_pos = (layer.transform.x, layer.transform.y)
                self._press = position
            else:
                event.ignore()
                return

        self._view.document.begin_meta()
        event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        layer = self._view.document.active_layer
        if layer is None or self._mode is None:
            event.ignore()
            return

        position = event.scenePos()
        shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        document = self._view.document

        if self._mode == "move":
            target_x = self._start_pos[0] + position.x() - self._press.x()
            target_y = self._start_pos[1] + position.y() - self._press.y()
            if not shift:
                target_x, target_y = self._view.snap_layer_position(layer, target_x, target_y)
            document.update_transform(layer, x=target_x, y=target_y)
        elif self._mode == "rotate":
            angle = (
                degrees(
                    atan2(
                        position.y() - layer.transform.y,
                        position.x() - layer.transform.x,
                    )
                )
                + 90.0
                + self._rotate_offset
            )
            if shift:
                angle = round(angle / 15.0) * 15.0
            document.update_transform(layer, rotation=angle)
        else:
            mode = self._view.transform_mode()
            if mode == "skew":
                start_x, start_y = self._start_skew
                angle_x = start_x + degrees((position.x() - self._press.x()) / max(1.0, layer.width)) * 18.0
                angle_y = start_y + degrees((position.y() - self._press.y()) / max(1.0, layer.height)) * 18.0
                layer.transform.skew_x = max(-85.0, min(85.0, angle_x))
                layer.transform.skew_y = max(-85.0, min(85.0, angle_y))
                document.layer_changed.emit(layer)
            elif mode in ("distort", "perspective") and self._start_quad:
                layer.quad = quad_for_drag(
                    self._start_quad,
                    self._corner_index,
                    (position.x(), position.y()),
                    mode,
                )
                document.layer_changed.emit(layer)
            else:
                self._drag_scale(layer, position, shift)

        event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        mode = self._mode
        self._mode = None
        self._corner_index = -1
        if mode is not None:
            self._view.document.commit_meta(self._label)
        self._view.clear_smart_guides()
        self.refresh()
        event.accept()

    def _drag_scale(self, layer: Layer, position: QPointF, shift: bool) -> None:
        transform = layer.transform
        width, height = layer.width, layer.height
        index = self._corner_index
        local = [
            (-width / 2.0, -height / 2.0),
            (width / 2.0, -height / 2.0),
            (width / 2.0, height / 2.0),
            (-width / 2.0, height / 2.0),
        ]
        opposite, current = local[(index + 2) % 4], local[index]

        angle = radians(transform.rotation)
        cos_a, sin_a = cos(angle), sin(angle)
        dx = position.x() - self._anchor.x()
        dy = position.y() - self._anchor.y()
        vx = cos_a * dx + sin_a * dy
        vy = -sin_a * dx + cos_a * dy

        span_x = current[0] - opposite[0]
        span_y = current[1] - opposite[1]
        scale_x = vx / span_x if abs(span_x) > 1e-9 else transform.scale_x
        scale_y = vy / span_y if abs(span_y) > 1e-9 else transform.scale_y

        if shift:
            start_x, start_y = self._start_scale
            if abs(start_x) > 1e-9 and abs(start_y) > 1e-9:
                factor = max(abs(scale_x / start_x), abs(scale_y / start_y))
                scale_x = copysign(abs(start_x) * factor, scale_x or 1.0)
                scale_y = copysign(abs(start_y) * factor, scale_y or 1.0)

        scale_x = copysign(max(abs(scale_x), 0.01), scale_x or 1.0)
        scale_y = copysign(max(abs(scale_y), 0.01), scale_y or 1.0)

        offset_x = cos_a * (scale_x * opposite[0]) - sin_a * (scale_y * opposite[1])
        offset_y = sin_a * (scale_x * opposite[0]) + cos_a * (scale_y * opposite[1])

        self._view.document.update_transform(
            layer,
            x=self._anchor.x() - offset_x,
            y=self._anchor.y() - offset_y,
            scale_x=scale_x,
            scale_y=scale_y,
        )


class SelectionOverlay(QGraphicsItem):
    """Contorno animado ("hormigas marchando") de la selección activa."""

    def __init__(self) -> None:
        super().__init__()
        self._path = QPainterPath()
        self._bounds = QRectF()
        self._offset = 0.0
        self.setZValue(6_000.0)
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.hide()

    def set_path(self, path: QPainterPath) -> None:
        self.prepareGeometryChange()
        self._path = path
        self._bounds = path.boundingRect().adjusted(-2.0, -2.0, 2.0, 2.0)
        self.setVisible(not path.isEmpty())
        self.update()

    def advance_ants(self) -> None:
        self._offset = (self._offset + 1.0) % 8.0
        self.update()

    def boundingRect(self) -> QRectF:  # noqa: N802
        return self._bounds

    def paint(self, painter: QPainter, option, widget=None) -> None:  # noqa: N802
        if self._path.isEmpty():
            return
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        base = QPen(ANTS_DARK, 1)
        base.setCosmetic(True)
        painter.setPen(base)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(self._path)

        ants = QPen(ANTS_LIGHT, 1)
        ants.setCosmetic(True)
        ants.setDashPattern([4.0, 4.0])
        ants.setDashOffset(self._offset)
        painter.setPen(ants)
        painter.drawPath(self._path)


class GradientPreview(QGraphicsItem):
    """Previsualización en vivo del degradado mientras se arrastra la línea."""

    def __init__(self, view: "CanvasView") -> None:
        super().__init__()
        self._view = view
        self._start = QPointF()
        self._end = QPointF()
        self._bounds = QRectF()
        self.setZValue(6_500.0)
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)

    def set_line(self, start: QPointF, end: QPointF) -> None:
        self.prepareGeometryChange()
        self._start = QPointF(start)
        self._end = QPointF(end)
        self._bounds = self._view.canvas_rect().adjusted(-8.0, -8.0, 8.0, 8.0)
        self.update()

    def boundingRect(self) -> QRectF:  # noqa: N802 (API Qt)
        return self._bounds

    def paint(self, painter: QPainter, option, widget=None) -> None:  # noqa: N802
        if self._bounds.isEmpty() or self._start == self._end:
            return
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        clip = QPainterPath()
        clip.addRect(self._view.canvas_rect())
        selection = selection_path(self._view.document.selection)
        if not selection.isEmpty():
            clip = clip.intersected(selection)

        settings = self._view.settings
        gradient = QLinearGradient(self._start, self._end)
        first = QColor(settings.foreground)
        second = QColor(settings.background)
        first.setAlpha(255)
        second.setAlpha(255)
        gradient.setColorAt(0.0, first)
        gradient.setColorAt(1.0, second)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(gradient))
        painter.drawPath(clip)

        zoom = max(self._view.zoom, 1e-6)
        guide = QPen(QColor("#ffffff"), 0)
        guide.setCosmetic(True)
        guide.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(guide)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawLine(self._start, self._end)

        radius = 4.0 / zoom
        painter.setPen(QPen(QColor("#101010"), 0))
        painter.setBrush(QColor("#ffffff"))
        painter.drawEllipse(self._start, radius, radius)
        painter.drawEllipse(self._end, radius, radius)


class GridOverlay(QGraphicsItem):
    """Cuadrícula de referencia sobre el lienzo (no imprime ni exporta)."""

    def __init__(self, view: "CanvasView") -> None:
        super().__init__()
        self._view = view
        self._bounds = QRectF()
        self.setZValue(5_200.0)
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.hide()

    def refresh(self) -> None:
        document = self._view.document
        self.prepareGeometryChange()
        self._bounds = QRectF(0.0, 0.0, float(document.width), float(document.height))
        self.setVisible(bool(document.show_grid))
        self.update()

    def boundingRect(self) -> QRectF:  # noqa: N802
        return self._bounds

    def paint(self, painter: QPainter, option, widget=None) -> None:  # noqa: N802
        document = self._view.document
        step = max(4, int(document.grid_size))
        if step <= 0:
            return
        zoom = max(self._view.zoom, 1e-6)
        pen = QPen(QColor(GRID_COLOR), 0)
        pen.setCosmetic(True)
        pen.setColor(QColor(138, 138, 138, 110 if zoom > 2 else 80))
        painter.setPen(pen)
        x = step
        while x < document.width:
            painter.drawLine(QPointF(float(x), 0.0), QPointF(float(x), float(document.height)))
            x += step
        y = step
        while y < document.height:
            painter.drawLine(QPointF(0.0, float(y)), QPointF(float(document.width), float(y)))
            y += step


class GuideOverlay(QGraphicsObject):
    """Guías azules arrastrables con el ratón (se borran al sacarlas del lienzo)."""

    def __init__(self, view: "CanvasView") -> None:
        super().__init__()
        self._view = view
        self._bounds = QRectF()
        self._dragging = None
        self._press = QPointF()
        self.setZValue(8_900.0)
        self.hide()

    def refresh(self) -> None:
        document = self._view.document
        self.prepareGeometryChange()
        self._bounds = QRectF(0.0, 0.0, float(document.width), float(document.height))
        guides = document.guides
        self.setVisible(bool(guides.visible and len(guides)))
        self.setAcceptedMouseButtons(
            Qt.MouseButton.NoButton if guides.locked else Qt.MouseButton.LeftButton
        )
        self.update()

    def boundingRect(self) -> QRectF:  # noqa: N802
        return self._bounds

    def _tolerance(self) -> float:
        return 6.0 / max(self._view.zoom, 1e-6)

    def guide_at(self, position: QPointF):
        tolerance = self._tolerance()
        for guide in reversed(self._view.document.guides.items):
            if guide.orientation == HORIZONTAL:
                if abs(guide.position - position.y()) <= tolerance:
                    return guide
            elif abs(guide.position - position.x()) <= tolerance:
                return guide
        return None

    def shape(self) -> QPainterPath:  # noqa: N802
        path = QPainterPath()
        tolerance = self._tolerance()
        for guide in self._view.document.guides.items:
            if guide.orientation == HORIZONTAL:
                path.addRect(
                    QRectF(0.0, guide.position - tolerance, self._bounds.width(), tolerance * 2)
                )
            else:
                path.addRect(
                    QRectF(guide.position - tolerance, 0.0, tolerance * 2, self._bounds.height())
                )
        return path

    def paint(self, painter: QPainter, option, widget=None) -> None:  # noqa: N802
        zoom = max(self._view.zoom, 1e-6)
        for guide in self._view.document.guides.items:
            pen = QPen(QColor(GUIDE_COLOR), 0)
            pen.setCosmetic(True)
            pen.setWidthF(1.0)
            painter.setPen(pen)
            if guide.orientation == HORIZONTAL:
                painter.drawLine(
                    QPointF(0.0, guide.position),
                    QPointF(float(self._view.document.width), guide.position),
                )
            else:
                painter.drawLine(
                    QPointF(guide.position, 0.0),
                    QPointF(guide.position, float(self._view.document.height)),
                )
            # Pequeños tiradores en los extremos para indicar que se puede mover.
            painter.setBrush(QColor(GUIDE_COLOR))
            radius = 2.0 / zoom
            if guide.orientation == HORIZONTAL:
                painter.drawEllipse(QPointF(0.0, guide.position), radius, radius)
                painter.drawEllipse(
                    QPointF(float(self._view.document.width), guide.position), radius, radius
                )
            else:
                painter.drawEllipse(QPointF(guide.position, 0.0), radius, radius)
                painter.drawEllipse(
                    QPointF(guide.position, float(self._view.document.height)), radius, radius
                )

    # ---------------------------------------------------------------- eventos
    def mousePressEvent(self, event) -> None:  # noqa: N802
        guide = self.guide_at(event.scenePos())
        if guide is None:
            event.ignore()
            return
        self._dragging = guide
        self._press = event.scenePos()
        event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._dragging is None:
            event.ignore()
            return
        position = event.scenePos()
        self._view.document.move_guide(
            self._dragging,
            position.y() if self._dragging.orientation == HORIZONTAL else position.x(),
        )
        event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        guide = self._dragging
        self._dragging = None
        if guide is None:
            event.ignore()
            return
        position = event.scenePos()
        document = self._view.document
        margin = 12.0 / max(self._view.zoom, 1e-6)
        outside = not (
            -margin <= position.x() <= document.width + margin
            and -margin <= position.y() <= document.height + margin
        )
        if outside:
            document.remove_guide(guide)
            self._view.status_message.emit("Guía eliminada")
        event.accept()


class SmartGuidesOverlay(QGraphicsItem):
    """Líneas rosas de alineación en tiempo real (smart guides)."""

    def __init__(self, view: "CanvasView") -> None:
        super().__init__()
        self._view = view
        self._xs: list[float] = []
        self._ys: list[float] = []
        self._bounds = QRectF()
        self.setZValue(9_600.0)
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.hide()

    def set_lines(self, x_line: float | None, y_line: float | None) -> None:
        self.prepareGeometryChange()
        document = self._view.document
        self._xs = [] if x_line is None else [float(x_line)]
        self._ys = [] if y_line is None else [float(y_line)]
        self._bounds = QRectF(0.0, 0.0, float(document.width), float(document.height))
        self.setVisible(bool(self._xs or self._ys))
        self.update()

    def clear(self) -> None:
        if not self._xs and not self._ys:
            return
        self._xs, self._ys = [], []
        self.prepareGeometryChange()
        self.hide()

    def boundingRect(self) -> QRectF:  # noqa: N802
        return self._bounds

    def paint(self, painter: QPainter, option, widget=None) -> None:  # noqa: N802
        document = self._view.document
        pen = QPen(QColor(SMART_GUIDE_COLOR), 1)
        pen.setCosmetic(True)
        painter.setPen(pen)
        for x in self._xs:
            painter.drawLine(QPointF(x, 0.0), QPointF(x, float(document.height)))
        for y in self._ys:
            painter.drawLine(QPointF(0.0, y), QPointF(float(document.width), y))


class ArtboardOverlay(QGraphicsItem):
    """Marcos de las mesas de trabajo con su título."""

    def __init__(self, view: "CanvasView") -> None:
        super().__init__()
        self._view = view
        self._bounds = QRectF()
        self.setZValue(9_700.0)
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.hide()

    def refresh(self) -> None:
        document = self._view.document
        self.prepareGeometryChange()
        bounds = QRectF(0.0, 0.0, float(document.width), float(document.height))
        for artboard in document.artboards:
            bounds = bounds.united(
                QRectF(artboard.x, artboard.y, artboard.width, artboard.height).adjusted(
                    -4.0, -18.0, 4.0, 4.0
                )
            )
        self._bounds = bounds
        self.setVisible(len(document.artboards) > 0)
        self.update()

    def boundingRect(self) -> QRectF:  # noqa: N802
        return self._bounds

    def paint(self, painter: QPainter, option, widget=None) -> None:  # noqa: N802
        document = self._view.document
        zoom = max(self._view.zoom, 1e-6)
        font = painter.font()
        font.setPointSizeF(max(7.0, min(11.0, 10.0 / zoom)))
        painter.setFont(font)
        active = document.active_artboard()
        for artboard in document.artboards:
            rect = QRectF(artboard.x, artboard.y, artboard.width, artboard.height)
            is_active = artboard is active
            pen = QPen(QColor("#f2f2f2" if is_active else "#8a8a8a"), 1)
            pen.setCosmetic(True)
            pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(rect)
            painter.setPen(QPen(QColor("#f2f2f2" if is_active else "#9a9a9a"), 1))
            painter.drawText(
                QRectF(
                    artboard.x,
                    artboard.y - max(14.0, 16.0 / zoom),
                    max(120.0, artboard.width),
                    max(12.0, 14.0 / zoom),
                ),
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom),
                artboard.name,
            )


class CanvasView(QGraphicsView):
    """Vista central: lienzo con transparencia, herramientas y selecciones."""

    zoom_changed = pyqtSignal(float)
    colors_changed = pyqtSignal()
    status_message = pyqtSignal(str)
    text_requested = pyqtSignal(QPointF)
    text_edit_requested = pyqtSignal(object)
    vector_rasterize_requested = pyqtSignal(object)

    def __init__(self, document: Document, parent=None) -> None:
        super().__init__(parent)
        self.document = document
        self.settings = PaintSettings()
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)

        self.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.MinimalViewportUpdate)
        self.setFrameShape(QGraphicsView.Shape.NoFrame)
        self.setBackgroundBrush(QColor("#1b1b1b"))
        self.setDragMode(QGraphicsView.DragMode.NoDrag)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)

        self._layer_items: dict[int, LayerItem] = {}
        self._tool = Tool.MOVE
        self._space_pan = False
        self._crop_item: QGraphicsRectItem | None = None
        self._crop_rect = QRectF()
        self._crop_start = QPointF()

        self._stroke: StrokeSession | None = None
        self._gradient_item: GradientPreview | None = None
        self._gradient_start = QPointF()
        self._gradient_end = QPointF()
        self._shape_item: QGraphicsPathItem | None = None
        self._shape_start = QPointF()
        self._shape_end = QPointF()
        self._shape_shift = False

        self._selection_preview: QGraphicsPathItem | None = None
        self._selection_start = QPointF()
        self._selection_rect = QRectF()
        self._magnetic_points: list[QPointF] | None = None
        self._patch_source: tuple[float, float] | None = None
        self._view_rotation = 0.0
        self._lasso_points: list[QPointF] | None = None
        self._polygon_points: list[QPointF] | None = None
        self._polygon_item: QGraphicsPathItem | None = None
        self._clone_source: tuple[Layer, float, float] | None = None

        # Pluma y selección de trazado (Fase 6)
        self._pen_layer: VectorLayer | None = None
        self._pen_component: VectorComponent | None = None
        self._pen_preview: QGraphicsPathItem | None = None
        self._pen_drag: int | None = None
        self._path_mode: str | None = None
        self._path_component = -1
        self._path_anchor = -1
        self._path_handle = ""
        self._path_start_point = QPointF()
        self._path_snapshot: list[VectorComponent] = []

        self._heal_item: QGraphicsPathItem | None = None
        self._heal_layer: Layer | None = None
        self._heal_points: list[QPointF] = []

        self._canvas_item = QGraphicsRectItem()
        self._canvas_item.setBrush(checker_brush())
        border = QPen(QColor("#4a4a4a"), 0)
        border.setCosmetic(True)
        self._canvas_item.setPen(border)
        self._canvas_item.setZValue(-100.0)
        self._scene.addItem(self._canvas_item)

        self._overlay = TransformOverlay(self)
        self._scene.addItem(self._overlay)

        self._selection_overlay = SelectionOverlay()
        self._scene.addItem(self._selection_overlay)

        self._vector_overlay = VectorOverlay(self)
        self._scene.addItem(self._vector_overlay)

        # Fase 7: cuadrícula, guías, mesas de trabajo y guías inteligentes.
        self._grid_overlay = GridOverlay(self)
        self._scene.addItem(self._grid_overlay)
        self._guide_overlay = GuideOverlay(self)
        self._scene.addItem(self._guide_overlay)
        self._smart_guides = SmartGuidesOverlay(self)
        self._scene.addItem(self._smart_guides)
        self._artboard_overlay = ArtboardOverlay(self)
        self._scene.addItem(self._artboard_overlay)

        self.show_rulers = False
        self._ruler_guide = None
        self._h_ruler = Ruler(self, "h")
        self._v_ruler = Ruler(self, "v")
        self._ruler_corner = RulerCorner(self)
        for widget in (self._h_ruler, self._v_ruler, self._ruler_corner):
            widget.hide()
        self._h_ruler.guide_requested.connect(self._on_ruler_guide)
        self._v_ruler.guide_requested.connect(self._on_ruler_guide)
        self._h_ruler.guide_released.connect(self._end_ruler_guide)
        self._v_ruler.guide_released.connect(self._end_ruler_guide)

        self._ants_timer = QTimer(self)
        self._ants_timer.setInterval(110)
        self._ants_timer.timeout.connect(self._selection_overlay.advance_ants)

        self.document.canvas_changed.connect(self._rebuild_canvas)
        self.document.layers_changed.connect(self._rebuild_layers)
        self.document.layer_changed.connect(self._on_layer_changed)
        self.document.layer_pixels_changed.connect(self._on_layer_pixels_changed)
        self.document.mask_changed.connect(self._on_layer_pixels_changed)
        self.document.active_layer_changed.connect(self._on_active_layer_changed)
        self.document.selection_changed.connect(self._on_selection_changed)
        self.document.guides_changed.connect(self.refresh_guides)
        self.document.artboards_changed.connect(self.refresh_artboards)
        self.document.layers_changed.connect(self._refresh_clipping)

        self._rebuild_canvas()
        self._rebuild_layers()
        self._update_cursor()

    # ------------------------------------------------------------------ estado
    @property
    def tool(self) -> Tool:
        return self._tool

    @property
    def zoom(self) -> float:
        return self.transform().m11()

    def canvas_rect(self) -> QRectF:
        return QRectF(0.0, 0.0, float(self.document.width), float(self.document.height))

    def layer_item(self, layer: Layer | None) -> LayerItem | None:
        if layer is None:
            return None
        return self._layer_items.get(id(layer))

    # ------------------------------------------------------------- construcción
    def _rebuild_canvas(self) -> None:
        self._canvas_item.setRect(self.canvas_rect())
        self.centerOn(self.canvas_rect().center())
        self._overlay.refresh()
        self._on_selection_changed()
        self.refresh_guides()
        self.refresh_artboards()
        self._layout_rulers()

    # ------------------------------------------- guías, cuadrícula y reglas
    def refresh_guides(self) -> None:
        """Redibuja guías, cuadrícula y líneas inteligentes."""
        self._guide_overlay.refresh()
        self._grid_overlay.refresh()
        self._smart_guides.clear()
        if self.show_rulers:
            self._h_ruler.update()
            self._v_ruler.update()

    def refresh_artboards(self) -> None:
        self._artboard_overlay.refresh()
        if self.show_rulers:
            self._h_ruler.update()
            self._v_ruler.update()

    def _refresh_clipping(self) -> None:
        for layer in self.document.layers:
            item = self.layer_item(layer)
            if item is not None and getattr(layer, "clipped", False):
                item.refresh_image()
        self.viewport().update()

    def rulers_visible(self) -> bool:
        return bool(self.show_rulers)

    def set_rulers_visible(self, visible: bool) -> None:
        """Muestra u oculta las reglas de los bordes del lienzo."""
        self.show_rulers = bool(visible)
        self._layout_rulers()
        for widget in (self._h_ruler, self._v_ruler, self._ruler_corner):
            widget.setVisible(self.show_rulers)
            if self.show_rulers:
                widget.raise_()
            else:
                widget.lower()
        self._h_ruler.update()
        self._v_ruler.update()

    def _layout_rulers(self) -> None:
        origin = self.viewport().mapTo(self, QPoint(0, 0))
        thickness = self._h_ruler.height()
        self._h_ruler.setGeometry(
            origin.x(), origin.y(), self.viewport().width(), thickness
        )
        self._v_ruler.setGeometry(
            origin.x(), origin.y(), thickness, self.viewport().height()
        )
        self._ruler_corner.setGeometry(origin.x(), origin.y(), thickness, thickness)

    def _on_ruler_guide(self, orientation: str, position: float) -> None:
        if self.document.guides.locked:
            return
        limit = self.document.height if orientation == HORIZONTAL else self.document.width
        position = min(max(float(position), 0.0), float(limit))
        if self._ruler_guide is None:
            self._ruler_guide = self.document.add_guide(orientation, position)
        else:
            self._ruler_guide.orientation = orientation
            self.document.move_guide(self._ruler_guide, position)

    def _end_ruler_guide(self) -> None:
        guide = self._ruler_guide
        self._ruler_guide = None
        if guide is None:
            return
        document = self.document
        if guide.orientation == HORIZONTAL:
            outside = not (-1.0 <= guide.position <= document.height + 1.0)
        else:
            outside = not (-1.0 <= guide.position <= document.width + 1.0)
        if outside:
            document.remove_guide(guide)

    def _is_overlay(self, item) -> bool:
        return isinstance(
            item, (GridOverlay, GuideOverlay, SmartGuidesOverlay, ArtboardOverlay)
        )

    def _track_ruler_cursor(self, position: QPointF | None) -> None:
        if not self.show_rulers:
            return
        self._h_ruler.track_cursor(position)
        self._v_ruler.track_cursor(position)

    def toggle_grid(self) -> None:
        self.document.set_grid_visible(not self.document.show_grid)

    # --------------------------------------------------- ajuste magnético
    def snap_threshold(self) -> float:
        return float(self.document.snap_pixels) / max(self.zoom, 1e-6)

    def clear_smart_guides(self) -> None:
        self._smart_guides.clear()

    def snap_layer_position(self, layer: Layer, x: float, y: float) -> tuple[float, float]:
        """Ajusta la posición de una capa a bordes, centros y guías cercanos."""
        if not self.document.snap_enabled:
            self._smart_guides.clear()
            return x, y
        bounds = self.document.layer_bounds(layer)
        dx = float(x) - layer.transform.x
        dy = float(y) - layer.transform.y
        rect = (bounds[0] + dx, bounds[1] + dy, bounds[2], bounds[3])
        exclude = [layer, *self.document.selected_layers()]
        result = self.document.snap_rect(rect, self.snap_threshold(), exclude)
        self._smart_guides.set_lines(result.x_line, result.y_line)
        return float(x) + result.dx, float(y) + result.dy

    def snap_point(self, position: QPointF, exclude: list | None = None) -> QPointF:
        """Ajusta un punto suelto (anclas o tiradores) y dibuja la guía rosa."""
        if not self.document.snap_enabled:
            self._smart_guides.clear()
            return position
        x, y, result = self.document.snap_document_point(
            position.x(), position.y(), self.snap_threshold(), exclude
        )
        self._smart_guides.set_lines(result.x_line, result.y_line)
        return QPointF(x, y)

    def _rebuild_layers(self) -> None:
        for item in self._layer_items.values():
            if item.scene() is self._scene:
                self._scene.removeItem(item)
        self._layer_items.clear()

        for stack_index, layer in enumerate(self.document.layers):
            item = VectorItem(layer, self) if isinstance(layer, VectorLayer) else LayerItem(layer, self)
            item.setZValue(float(stack_index + 1))
            self._scene.addItem(item)
            self._layer_items[id(layer)] = item

        self._overlay.refresh()

    def _on_layer_changed(self, layer: Layer) -> None:
        item = self.layer_item(layer)
        if item is not None:
            item.apply_transform()
            item.refresh_effects()
            if getattr(layer, "kind", "raster") == "adjustment":
                item.refresh_image()
            if isinstance(layer, VectorLayer):
                item.update()
        if layer is self.document.active_layer:
            self._overlay.refresh()
            self._vector_overlay.refresh()
        self.viewport().update()

    def _on_layer_pixels_changed(self, layer: Layer) -> None:
        item = self.layer_item(layer)
        if item is not None:
            item.refresh_image()
            item.refresh_effects()
        self._refresh_adjustments()
        if layer is self.document.active_layer:
            self._overlay.refresh()

    def _refresh_adjustments(self) -> None:
        """Recalcula las capas de ajuste cuando cambia el contenido inferior."""
        for candidate in self.document.layers:
            if getattr(candidate, "kind", "raster") != "adjustment":
                continue
            item = self.layer_item(candidate)
            if item is not None:
                item.refresh_image()
                item.refresh_effects()

    def _on_active_layer_changed(self, _layer: Layer | None) -> None:
        self._overlay.refresh()
        self._vector_overlay.refresh()

    def _on_selection_changed(self) -> None:
        selection = self.document.selection
        self._selection_overlay.set_path(selection_path(selection))
        if selection is None:
            self._ants_timer.stop()
        elif not self._ants_timer.isActive():
            self._ants_timer.start()

    # ---------------------------------------------------------------- zoom/pan
    def set_zoom(self, target: float) -> None:
        target = max(MIN_ZOOM, min(MAX_ZOOM, float(target)))
        current = self.zoom or 1.0
        if abs(target - current) < 1e-9:
            return
        factor = target / current
        self.scale(factor, factor)
        self._emit_zoom()

    def zoom_in(self) -> None:
        self.set_zoom(self.zoom * 1.25)

    def zoom_out(self) -> None:
        self.set_zoom(self.zoom / 1.25)

    def fit_to_canvas(self) -> None:
        rect = self.canvas_rect()
        if rect.width() <= 0 or rect.height() <= 0:
            return
        margin = 48
        available = self.viewport().rect().adjusted(margin, margin, -margin, -margin)
        if available.width() < 8 or available.height() < 8:
            return
        scale = min(available.width() / rect.width(), available.height() / rect.height())
        scale = max(MIN_ZOOM, min(MAX_ZOOM, scale))
        self.setTransform(QTransform().scale(scale, scale))
        self.centerOn(rect.center())
        self._emit_zoom()

    def _emit_zoom(self) -> None:
        self.zoom_changed.emit(self.zoom)
        self._overlay.refresh()
        self._layout_rulers()
        if self.show_rulers:
            self._h_ruler.update()
            self._v_ruler.update()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._layout_rulers()
        self._artboard_overlay.refresh()

    def scrollContentsBy(self, dx: int, dy: int) -> None:  # noqa: N802
        super().scrollContentsBy(dx, dy)
        if self.show_rulers:
            self._h_ruler.update()
            self._v_ruler.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._track_ruler_cursor(None)
        super().leaveEvent(event)

    def wheelEvent(self, event) -> None:  # noqa: N802
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            delta = event.angleDelta().y()
            if delta:
                self.set_zoom(self.zoom * (1.0015 ** delta))
            event.accept()
            return
        super().wheelEvent(event)

    # ------------------------------------------------------------ rotar vista
    def view_rotation(self) -> float:
        return float(getattr(self, "_view_rotation", 0.0))

    def rotate_view(self, degrees: float) -> float:
        """Rotación temporal de la vista: el documento no se modifica."""
        self._view_rotation = (self.view_rotation() + float(degrees)) % 360.0
        self._apply_view_rotation()
        return self._view_rotation

    def reset_view_rotation(self) -> None:
        self._view_rotation = 0.0
        self._apply_view_rotation()

    def _apply_view_rotation(self) -> None:
        rect = self.canvas_rect()
        transform = QTransform()
        transform.translate(self.viewport().width() / 2.0, self.viewport().height() / 2.0)
        transform.rotate(self.view_rotation())
        transform.scale(self.zoom, self.zoom)
        transform.translate(-rect.center().x(), -rect.center().y())
        self.setTransform(transform)
        self._overlay.refresh()
        self.viewport().update()

    def begin_space_pan(self) -> None:
        self._space_pan = True
        self._update_cursor()

    def end_space_pan(self) -> None:
        self._space_pan = False
        self._update_cursor()

    # -------------------------------------------------------- herramientas
    def set_tool(self, tool: Tool) -> None:
        if self._stroke is not None:
            self._finish_stroke()
        self._cancel_selection_preview()
        self._cancel_polygon()
        self._cancel_gradient()
        self._cancel_shape()
        self._cancel_heal()
        self._cancel_pen()
        self._tool = tool
        self._cancel_crop()
        self._update_cursor()
        self._overlay.refresh()
        self._vector_overlay.refresh()

    # ------------------------------------------------- transformaciones libres
    def transform_mode(self) -> str:
        """Modo de transformación activo (Libre/Sesgar/Distorsionar/Perspectiva)."""
        return getattr(self, "_transform_mode", "free")

    def set_transform_mode(self, mode: str) -> bool:
        if mode not in TRANSFORM_LABELS:
            return False
        self._transform_mode = mode
        if mode != "free" and self._tool != Tool.MOVE:
            self.set_tool(Tool.MOVE)
        self._overlay.refresh()
        self.viewport().update()
        return True

    def transform_corners(self) -> list[tuple[float, float]]:
        layer = self.document.active_layer
        return layer_corners(layer) if layer is not None else []

    def drag_transform_corner(
        self, index: int, point: tuple[float, float], mode: str | None = None
    ) -> bool:
        """API programática para arrastrar una esquina con el modo activo."""
        layer = self.document.active_layer
        if layer is None:
            return False
        mode = mode or self.transform_mode()
        if mode == "skew":
            return False
        start = layer_corners(layer)
        if len(start) != 4:
            return False
        layer.quad = quad_for_drag(start, index, point, mode)
        self.document.layer_changed.emit(layer)
        return True

    def _update_cursor(self) -> None:
        if self._space_pan or self._tool == Tool.HAND:
            self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
            self.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
        elif self._tool in (Tool.ZOOM, Tool.CROP):
            self.setDragMode(QGraphicsView.DragMode.NoDrag)
            self.viewport().setCursor(Qt.CursorShape.CrossCursor)
        elif self._tool == Tool.MOVE:
            self.setDragMode(QGraphicsView.DragMode.NoDrag)
            self.viewport().setCursor(Qt.CursorShape.ArrowCursor)
        elif self._tool == Tool.TEXT:
            self.setDragMode(QGraphicsView.DragMode.NoDrag)
            self.viewport().setCursor(Qt.CursorShape.IBeamCursor)
        elif self._tool == Tool.PATH_SELECT:
            self.setDragMode(QGraphicsView.DragMode.NoDrag)
            self.viewport().setCursor(Qt.CursorShape.ArrowCursor)
        else:
            self.setDragMode(QGraphicsView.DragMode.NoDrag)
            self.viewport().setCursor(Qt.CursorShape.CrossCursor)

    # ------------------------------------------------------------------ pintura
    def _paint_layer(self) -> Layer | None:
        """Capa donde pintar; crea "Capa 1" si el lienzo todavía no tiene capas."""
        layer = self.document.active_layer
        if isinstance(layer, VectorLayer):
            # Las herramientas ráster necesitan píxeles: se pide rasterizar.
            self.vector_rasterize_requested.emit(layer)
            self.status_message.emit(
                "Capa vectorial: rasterízala para pintar sobre ella"
            )
            return None
        if getattr(layer, "kind", "raster") == "adjustment":
            self.status_message.emit(
                "Capa de ajuste: selecciona una capa ráster para pintar"
            )
            return None
        if layer is None:
            layer = self.document.ensure_paint_layer()
            if layer is None:
                self.status_message.emit("Selecciona una capa para pintar")
                return None
            self.status_message.emit(
                f"Capa '{layer.name}' creada automáticamente para pintar"
            )
        if not layer.visible:
            self.status_message.emit("La capa activa está oculta")
            return None
        return layer

    def _begin_stroke(self, position: QPointF) -> None:
        layer = self._paint_layer()
        if layer is None:
            return

        settings = self.settings
        if self._tool == Tool.BRUSH:
            mode = "brush"
            size, hardness, opacity = (
                settings.brush_size,
                settings.brush_hardness,
                settings.brush_opacity,
            )
        else:
            mode = "eraser"
            size, hardness, opacity = (
                settings.eraser_size,
                settings.eraser_hardness,
                settings.eraser_opacity,
            )

        local_x, local_y = self.document.doc_to_layer(layer, position.x(), position.y())
        radius = (size / 2.0) / self.document.layer_scale(layer)
        selection = self.document.selection_local_mask(layer)

        if layer.mask is not None and layer.editing_mask:
            # Sobre la máscara: interior negro oculta, blanco revela, gris atenúa.
            if mode == "eraser":
                value = 255
            else:
                color = settings.foreground
                value = int(
                    round(
                        0.299 * color.red()
                        + 0.587 * color.green()
                        + 0.114 * color.blue()
                    )
                )
            self._stroke = MaskStrokeSession(
                self.document,
                layer,
                radius=radius,
                hardness=hardness,
                opacity=opacity,
                value=value,
                selection=selection,
            )
        else:
            self._stroke = StrokeSession(
                self.document,
                layer,
                mode,
                radius=radius,
                hardness=hardness,
                opacity=opacity,
                color=settings.foreground_rgb(),
                selection=selection,
            )
        rect = self._stroke.stroke_to(local_x, local_y)
        self._refresh_stroke_item(self._stroke.layer, rect)

    # ------------------------------------------------------- tampón de clonar
    def set_clone_source(self, position: QPointF) -> bool:
        """Define el origen del tampón con Alt + clic."""
        layer = self.document.active_layer
        if layer is None:
            self.status_message.emit("Selecciona una capa para clonar")
            return False
        local_x, local_y = self.document.doc_to_layer(layer, position.x(), position.y())
        self._clone_source = (layer, local_x, local_y)
        self.status_message.emit(
            "Origen de clonado fijado · arrastra para copiar píxeles"
        )
        return True

    def clone_source(self) -> tuple[Layer, float, float] | None:
        return self._clone_source

    def _begin_clone(self, position: QPointF) -> None:
        layer = self._paint_layer()
        if layer is None:
            return
        source = self._clone_source
        if source is None or source[0] is not layer:
            self.status_message.emit(
                "Tampón: Alt + clic sobre la capa para definir el punto de origen"
            )
            return

        settings = self.settings
        local_x, local_y = self.document.doc_to_layer(layer, position.x(), position.y())
        radius = (settings.clone_size / 2.0) / self.document.layer_scale(layer)
        offset = (source[1] - local_x, source[2] - local_y)
        self._stroke = CloneStampSession(
            self.document,
            layer,
            radius=radius,
            hardness=settings.clone_hardness,
            opacity=settings.clone_opacity,
            offset=offset,
            selection=self.document.selection_local_mask(layer),
        )
        rect = self._stroke.stroke_to(local_x, local_y)
        self._refresh_stroke_item(self._stroke.layer, rect)

    # ------------------------------------------------- sombras y enfoque local
    def _begin_tone(self, position: QPointF) -> None:
        layer = self._paint_layer()
        if layer is None:
            return
        settings = self.settings
        if self._tool == Tool.DODGE:
            mode = settings.tone_mode if settings.tone_mode in ("dodge", "burn") else "dodge"
            size = settings.tone_size
            strength = settings.tone_amount
        else:
            mode = settings.soften_mode if settings.soften_mode in ("blur", "sharpen") else "blur"
            size = settings.soften_size
            strength = settings.soften_strength

        local_x, local_y = self.document.doc_to_layer(layer, position.x(), position.y())
        radius = (size / 2.0) / self.document.layer_scale(layer)
        self._stroke = ToneStrokeSession(
            self.document,
            layer,
            mode,
            radius=radius,
            hardness=0,
            strength=strength,
            selection=self.document.selection_local_mask(layer),
        )
        rect = self._stroke.stroke_to(local_x, local_y)
        self._refresh_stroke_item(self._stroke.layer, rect)

    def _move_stroke(self, position: QPointF) -> None:
        stroke = self._stroke
        if stroke is None:
            return
        local_x, local_y = self.document.doc_to_layer(
            stroke.layer, position.x(), position.y()
        )
        rect = stroke.stroke_to(local_x, local_y)
        self._refresh_stroke_item(stroke.layer, rect)

    def _refresh_stroke_item(
        self, layer: Layer, rect: tuple[int, int, int, int] | None
    ) -> None:
        item = self.layer_item(layer)
        if item is None or rect is None:
            return
        x0, y0, x1, y1 = rect
        item.update(QRectF(float(x0), float(y0), float(x1 - x0), float(y1 - y0)))

    def _finish_stroke(self) -> None:
        stroke = self._stroke
        if stroke is None:
            return
        self._stroke = None
        stroke.finish()
        item = self.layer_item(stroke.layer)
        if item is not None:
            item.refresh_effects()
            item.update()

    def _fill_at(self, position: QPointF) -> None:
        if self._paint_layer() is None:
            return
        color = self.settings.foreground_rgb()
        filled = self.document.bucket_fill(
            position.x(),
            position.y(),
            color,
            self.settings.tolerance,
            self.settings.fill_whole_selection,
        )
        if not filled:
            self.status_message.emit("Bote: no hay área que rellenar en ese punto")

    def _begin_gradient(self, position: QPointF) -> None:
        if self._paint_layer() is None:
            return
        self._gradient_start = position
        self._gradient_end = position
        item = GradientPreview(self)
        item.set_line(position, position)
        self._scene.addItem(item)
        self._gradient_item = item

    def snap_gradient_end(self, position: QPointF, shift: bool) -> QPointF:
        """Limita el ángulo del degradado a múltiplos de 45° con Shift."""
        if not shift:
            return position
        dx = position.x() - self._gradient_start.x()
        dy = position.y() - self._gradient_start.y()
        length = hypot(dx, dy)
        if length < 1e-6:
            return position
        step = pi / 4.0
        angle = round(atan2(dy, dx) / step) * step
        return QPointF(
            self._gradient_start.x() + cos(angle) * length,
            self._gradient_start.y() + sin(angle) * length,
        )

    def _update_gradient(self, position: QPointF, shift: bool) -> None:
        item = self._gradient_item
        if item is None:
            return
        self._gradient_end = self.snap_gradient_end(position, shift)
        item.set_line(self._gradient_start, self._gradient_end)

    def _finish_gradient(self) -> None:
        item = self._gradient_item
        if item is None:
            return
        self._gradient_item = None
        if item.scene() is self._scene:
            self._scene.removeItem(item)
        settings = self.settings
        applied = self.document.apply_gradient(
            (self._gradient_start.x(), self._gradient_start.y()),
            (self._gradient_end.x(), self._gradient_end.y()),
            settings.foreground_rgb(),
            settings.background_rgb(),
            100,
            kind=settings.gradient_kind,
        )
        if not applied:
            self.status_message.emit("Degradado: arrastra una línea más larga")

    def _cancel_gradient(self) -> None:
        if self._gradient_item is not None:
            if self._gradient_item.scene() is self._scene:
                self._scene.removeItem(self._gradient_item)
            self._gradient_item = None

    # ----------------------------------------------------------------- formas
    def _begin_shape(self, position: QPointF) -> None:
        self._cancel_shape()
        self._shape_start = position
        self._shape_end = position
        self._shape_shift = False
        item = QGraphicsPathItem()
        item.setZValue(6_500.0)
        self._scene.addItem(item)
        self._shape_item = item
        self._update_shape(position, False)

    def _shape_endpoint(self, position: QPointF, shift: bool) -> QPointF:
        if not shift:
            return position
        x, y = constrain_points(
            self.settings.shape_kind,
            (self._shape_start.x(), self._shape_start.y()),
            (position.x(), position.y()),
        )
        return QPointF(x, y)

    def _update_shape(self, position: QPointF, shift: bool) -> None:
        item = self._shape_item
        if item is None:
            return
        self._shape_shift = shift
        self._shape_end = self._shape_endpoint(position, shift)
        kind = self.settings.shape_kind
        settings = self.settings
        item.setPath(
            shape_preview_path(
                kind,
                self._shape_start,
                self._shape_end,
                radius=float(settings.shape_radius),
                sides=int(settings.shape_sides),
                star_ratio=settings.shape_star_ratio / 100.0,
                stroke_width=float(settings.shape_width),
            )
        )
        pen = QPen(QColor(self.settings.shape_stroke), max(0, int(self.settings.shape_width)))
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        item.setPen(pen)
        if self.settings.shape_fill_enabled and kind != "line":
            item.setBrush(QBrush(QColor(self.settings.shape_fill)))
        else:
            item.setBrush(QBrush(Qt.BrushStyle.NoBrush))

    def _cancel_shape(self) -> None:
        if self._shape_item is not None:
            if self._shape_item.scene() is self._scene:
                self._scene.removeItem(self._shape_item)
            self._shape_item = None

    def _finish_shape(self) -> None:
        item = self._shape_item
        if item is None:
            return
        self._cancel_shape()
        settings = self.settings
        start = (self._shape_start.x(), self._shape_start.y())
        end = (self._shape_end.x(), self._shape_end.y())
        if hypot(end[0] - start[0], end[1] - start[1]) < 2.0:
            self.status_message.emit("Formas: arrastra para dibujar")
            return
        fill = None
        if settings.shape_fill_enabled and settings.shape_kind != "line":
            fill = (
                settings.shape_fill.red(),
                settings.shape_fill.green(),
                settings.shape_fill.blue(),
            )
        stroke = (
            settings.shape_stroke.red(),
            settings.shape_stroke.green(),
            settings.shape_stroke.blue(),
        )
        layer, _component = self.document.add_vector_shape(
            settings.shape_kind,
            start,
            end,
            fill,
            stroke,
            int(settings.shape_width),
            self._shape_shift,
            radius=settings.shape_radius,
            sides=settings.shape_sides,
            star_ratio=settings.shape_star_ratio / 100.0,
            boolean=settings.vector_boolean,
        )
        self._vector_overlay.refresh()
        mode = BOOLEAN_LABELS.get(settings.vector_boolean, "Combinar")
        self.status_message.emit(
            f"Forma vectorial añadida: {layer.name} · {len(layer.components)} componente(s) · {mode}"
        )

    def _pick_color(self, position: QPointF) -> None:
        x, y = int(position.x()), int(position.y())
        if not (0 <= x < self.document.width and 0 <= y < self.document.height):
            return
        pixels = np.asarray(self.document.composite())
        red, green, blue, alpha = (int(value) for value in pixels[y, x])
        if alpha == 0:
            self.status_message.emit("Cuentagotas: el píxel es transparente")
            return
        self.settings.foreground = QColor(red, green, blue, 255)
        self.colors_changed.emit()
        self.status_message.emit(f"Color capturado: #{red:02X}{green:02X}{blue:02X}")

    # --------------------------------------------------------------- selección
    def _begin_rect_selection(self, position: QPointF) -> None:
        self._selection_start = position
        self._selection_rect = QRectF(position, position)
        self._lasso_points = None
        self._create_selection_preview()

    def _begin_lasso(self, position: QPointF) -> None:
        self._selection_start = position
        self._create_selection_preview()
        # Los puntos se asignan después de crear la vista previa: crearla
        # cancela cualquier trazo anterior y borraría la lista.
        self._lasso_points = [position]

    def _begin_magnetic(self, position: QPointF) -> None:
        self._selection_start = position
        self._create_selection_preview()
        snapped = self.document.snap_to_edge(position.x(), position.y())
        self._magnetic_points = [QPointF(*snapped)]

    def _update_magnetic(self, position: QPointF) -> None:
        item = self._selection_preview
        if item is None or self._magnetic_points is None:
            return
        snapped = self.document.snap_to_edge(position.x(), position.y())
        point = QPointF(*snapped)
        if hypot(
            point.x() - self._magnetic_points[-1].x(),
            point.y() - self._magnetic_points[-1].y(),
        ) >= 2.0:
            self._magnetic_points.append(point)
        if not self._magnetic_points:
            return
        path = QPainterPath(self._magnetic_points[0])
        for point in self._magnetic_points[1:]:
            path.lineTo(point)
        path.lineTo(self._magnetic_points[0])
        item.setPath(path)

    def _begin_sponge(self, position: QPointF) -> None:
        layer = self._paint_layer()
        if layer is None:
            return
        settings = self.settings
        local_x, local_y = self.document.doc_to_layer(layer, position.x(), position.y())
        radius = (settings.sponge_size / 2.0) / self.document.layer_scale(layer)
        self._stroke = SpongeSession(
            self.document,
            layer,
            settings.sponge_mode,
            radius=radius,
            hardness=settings.sponge_hardness,
            flow=settings.sponge_flow,
            selection=self.document.selection_local_mask(layer),
        )
        rect = self._stroke.stroke_to(local_x, local_y)
        self._refresh_stroke_item(self._stroke.layer, rect)

    def _create_selection_preview(self) -> None:
        self._cancel_selection_preview()
        item = QGraphicsPathItem()
        pen = QPen(QColor("#f5f5f5"), 1)
        pen.setCosmetic(True)
        pen.setStyle(Qt.PenStyle.DashLine)
        item.setPen(pen)
        item.setBrush(QColor(255, 255, 255, 18))
        item.setZValue(6_500.0)
        self._scene.addItem(item)
        self._selection_preview = item

    def _update_selection_preview(self, position: QPointF) -> None:
        item = self._selection_preview
        if item is None:
            return
        path = QPainterPath()
        if self._lasso_points is not None:
            if hypot(
                position.x() - self._lasso_points[-1].x(),
                position.y() - self._lasso_points[-1].y(),
            ) >= 1.0:
                self._lasso_points.append(position)
            points = self._lasso_points
            path.moveTo(points[0])
            for point in points[1:]:
                path.lineTo(point)
            # Guía de cierre: el polígono se completa al soltar el clic.
            if len(points) > 1:
                path.closeSubpath()
        else:
            self._selection_rect = QRectF(self._selection_start, position).normalized()
            if self._tool == Tool.SELECT_ELLIPSE:
                # Shift: círculo perfecto desde la esquina de inicio.
                from PyQt6.QtWidgets import QApplication

                if QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier:
                    side = max(self._selection_rect.width(), self._selection_rect.height())
                    self._selection_rect = QRectF(
                        self._selection_start,
                        self._selection_start + QPointF(side, side),
                    ).normalized()
                path.addEllipse(self._selection_rect)
            else:
                path.addRect(self._selection_rect)
        item.setPath(path)

    def _finish_selection_preview(self) -> None:
        item = self._selection_preview
        if item is None:
            return
        if item.scene() is self._scene:
            self._scene.removeItem(item)
        self._selection_preview = None

        document = self.document
        if self._magnetic_points is not None:
            points = self._magnetic_points
            self._magnetic_points = None
            if len(points) >= 3:
                document.set_selection(
                    Selection.from_polygon(
                        document.width,
                        document.height,
                        [(point.x(), point.y()) for point in points],
                    )
                )
            else:
                document.clear_selection()
            return
        if self._lasso_points is not None:
            points = self._lasso_points
            self._lasso_points = None
            if len(points) >= 3:
                document.set_selection(
                    Selection.from_polygon(
                        document.width,
                        document.height,
                        [(point.x(), point.y()) for point in points],
                    )
                )
            else:
                document.clear_selection()
            return

        rect = self._selection_rect.intersected(self.canvas_rect())
        if self._tool == Tool.SELECT_ELLIPSE and rect.width() >= 1 and rect.height() >= 1:
            document.set_selection(
                Selection.from_ellipse(
                    document.width,
                    document.height,
                    rect.left(),
                    rect.top(),
                    rect.right(),
                    rect.bottom(),
                    feather=int(getattr(self.settings, "selection_feather", 0)),
                )
            )
            return
        if rect.width() >= 1 and rect.height() >= 1:
            document.set_selection(
                Selection.from_rect(
                    document.width,
                    document.height,
                    rect.left(),
                    rect.top(),
                    rect.right(),
                    rect.bottom(),
                )
            )
        else:
            document.clear_selection()

    def _cancel_selection_preview(self) -> None:
        if self._selection_preview is not None:
            if self._selection_preview.scene() is self._scene:
                self._scene.removeItem(self._selection_preview)
            self._selection_preview = None
        self._lasso_points = None
        self._magnetic_points = None

    # --------------------------------------------------------- lazo poligonal
    def _polygon_click(self, position: QPointF) -> None:
        """Añade un vértice al lazo poligonal (clic a clic, líneas rectas)."""
        if self._polygon_item is None:
            self._create_polygon_preview()
            self._polygon_points = []
        if self._polygon_points is None:
            self._polygon_points = []
        self._polygon_points.append(position)
        self._update_polygon_path(position)
        count = len(self._polygon_points)
        self.status_message.emit(
            f"Lazo poligonal: {count} punto(s) · doble clic o Enter para cerrar"
        )

    def _create_polygon_preview(self) -> None:
        item = QGraphicsPathItem()
        pen = QPen(QColor("#f5f5f5"), 1)
        pen.setCosmetic(True)
        pen.setStyle(Qt.PenStyle.DashLine)
        item.setPen(pen)
        item.setBrush(QColor(255, 255, 255, 14))
        item.setZValue(6_500.0)
        item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self._scene.addItem(item)
        self._polygon_item = item

    def polygon_points(self) -> list[QPointF]:
        return list(self._polygon_points or [])

    def _update_polygon_path(self, cursor: QPointF | None = None) -> None:
        item = self._polygon_item
        points = self._polygon_points
        if item is None or not points:
            return
        path = QPainterPath()
        path.moveTo(points[0])
        for point in points[1:]:
            path.lineTo(point)
        if cursor is not None:
            path.lineTo(cursor)
        item.setPath(path)

    def finish_polygon(self) -> bool:
        """Cierra el polígono y lo convierte en selección."""
        points = list(self._polygon_points or [])
        self._cancel_polygon()
        if len(points) < 3:
            self.document.clear_selection()
            self.status_message.emit("Lazo poligonal: necesitas al menos 3 puntos")
            return False
        document = self.document
        document.set_selection(
            Selection.from_polygon(
                document.width,
                document.height,
                [(point.x(), point.y()) for point in points],
            )
        )
        self.status_message.emit(
            f"Lazo poligonal: selección de {len(points)} lados"
        )
        return True

    def _cancel_polygon(self) -> None:
        if self._polygon_item is not None:
            if self._polygon_item.scene() is self._scene:
                self._scene.removeItem(self._polygon_item)
            self._polygon_item = None
        self._polygon_points = None

    def has_pending_polygon(self) -> bool:
        return self._polygon_item is not None

    # ----------------------------------------------------- pluma (trazados)
    def pen_component(self) -> VectorComponent | None:
        return self._pen_component

    def has_pending_pen(self) -> bool:
        return self._pen_component is not None

    def _pen_preview_item(self) -> QGraphicsPathItem:
        item = self._pen_preview
        if item is None:
            item = QGraphicsPathItem()
            pen = QPen(QColor("#8fc4f0"), 1)
            pen.setCosmetic(True)
            pen.setStyle(Qt.PenStyle.DashLine)
            item.setPen(pen)
            item.setBrush(QColor(143, 196, 240, 30))
            item.setZValue(6_600.0)
            item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            self._scene.addItem(item)
            self._pen_preview = item
        return item

    def _update_pen_preview(self, cursor: QPointF | None = None) -> None:
        component = self._pen_component
        if component is None:
            return
        path = component.path()
        if cursor is not None and component.anchors and not component.closed:
            last = component.anchors[-1]
            path.moveTo(QPointF(last.x, last.y))
            path.lineTo(cursor)
        self._pen_preview_item().setPath(path)
        self._vector_overlay.refresh()

    def _pen_press(self, position: QPointF) -> None:
        if self._pen_component is None:
            active = self.document.active_layer
            self._pen_layer = active if isinstance(active, VectorLayer) else None
            settings = self.settings
            fill = None
            if settings.shape_fill_enabled:
                color = settings.shape_fill
                fill = f"#{color.red():02x}{color.green():02x}{color.blue():02x}"
            stroke_color = settings.shape_stroke
            self._pen_component = VectorComponent(
                anchors=[],
                closed=False,
                fill=fill,
                stroke=f"#{stroke_color.red():02x}{stroke_color.green():02x}{stroke_color.blue():02x}",
                stroke_width=float(settings.shape_width),
                boolean=settings.vector_boolean,
                name="Trazado",
            )

        component = self._pen_component
        if component is None:
            return
        point = self._pen_local_point(position)
        tolerance = 9.0 / max(self.zoom, 1e-6)
        if len(component.anchors) >= 2:
            first = component.anchors[0]
            if hypot(point.x() - first.x, point.y() - first.y) <= tolerance:
                component.closed = True
                self.finish_pen()
                return
        component.anchors.append(VectorAnchor(point.x(), point.y()))
        self._pen_drag = len(component.anchors) - 1
        self._update_pen_preview(point)
        self.status_message.emit(
            f"Pluma: {len(component.anchors)} ancla(s) · clic en la primera para cerrar · "
            "Enter termina · Esc cancela"
        )

    def _pen_local_point(self, position: QPointF) -> QPointF:
        layer = self._pen_layer
        if layer is not None:
            local = self.document.doc_to_layer(layer, position.x(), position.y())
            return QPointF(local[0], local[1])
        return position

    def _pen_move(self, position: QPointF, dragging: bool) -> None:
        component = self._pen_component
        if component is None:
            return
        point = self._pen_local_point(position)
        if dragging and self._pen_drag is not None and 0 <= self._pen_drag < len(component.anchors):
            anchor = component.anchors[self._pen_drag]
            anchor.set_out_handle(point.x() - anchor.x, point.y() - anchor.y)
            self._update_pen_preview(None)
            return
        self._update_pen_preview(point)

    def finish_pen(self) -> bool:
        """Confirma el trazado abierto/cerrado y lo añade a la capa vectorial."""
        component = self._pen_component
        self._pen_component = None
        self._pen_drag = None
        layer = self._pen_layer
        self._pen_layer = None
        if self._pen_preview is not None:
            if self._pen_preview.scene() is self._scene:
                self._scene.removeItem(self._pen_preview)
            self._pen_preview = None
        if component is None or len(component.anchors) < 2:
            self._vector_overlay.refresh()
            self.status_message.emit("Pluma: se necesitan al menos 2 anclas")
            return False
        target = self.document.add_vector_component(layer, component, "Trazado de pluma")
        self._vector_overlay.refresh()
        self.status_message.emit(
            f"Trazado añadido a {target.name} · {len(component.anchors)} ancla(s)"
            + (" cerrado" if component.closed else " abierto")
        )
        return True

    def _cancel_pen(self) -> None:
        self._pen_component = None
        self._pen_drag = None
        self._pen_layer = None
        if self._pen_preview is not None:
            if self._pen_preview.scene() is self._scene:
                self._scene.removeItem(self._pen_preview)
            self._pen_preview = None
        self._vector_overlay.refresh()

    # ------------------------------------------- selección directa de trazados
    def _vector_layer_at(self, position: QPointF) -> VectorLayer | None:
        item = self._scene.itemAt(position, self.transform())
        if isinstance(item, VectorItem):
            self.document.set_active_layer(item.layer)
            return item.layer
        active = self.document.active_layer
        return active if isinstance(active, VectorLayer) else None

    def _path_press(self, position: QPointF) -> None:
        layer = self._vector_layer_at(position)
        if layer is None:
            self.status_message.emit(
                "Selección directa: elige una capa vectorial o dibuja un trazado con la pluma"
            )
            return
        local = self.document.doc_to_layer(layer, position.x(), position.y())
        tolerance = VectorOverlay.HIT_RADIUS / max(self.zoom, 1e-6)
        self._path_start_point = QPointF(*local)
        self._path_snapshot = [component.copy() for component in layer.components]

        handle = layer.hit_handle(local[0], local[1], tolerance)
        if handle is not None:
            self._path_mode = "handle"
            self._path_component, self._path_anchor, self._path_handle = handle
        else:
            anchor = layer.hit_anchor(local[0], local[1], tolerance)
            if anchor is not None:
                self._path_mode = "anchor"
                self._path_component, self._path_anchor = anchor
            else:
                index = layer.hit_component(local[0], local[1])
                if index is None:
                    self._path_mode = None
                    self.status_message.emit("Selección directa: haz clic sobre un trazado o un ancla")
                    return
                self._path_mode = "component"
                self._path_component = index
        self.document.begin_meta()
        self.status_message.emit(
            {
                "handle": "Selección directa: arrastra el tirador para curvar",
                "anchor": "Selección directa: arrastra el ancla para moverla",
                "component": "Selección directa: arrastra el trazado completo",
            }[self._path_mode]
        )

    def _path_move(self, position: QPointF) -> None:
        mode = self._path_mode
        layer = self.document.active_layer
        if mode is None or not isinstance(layer, VectorLayer):
            return
        if not (0 <= self._path_component < len(layer.components)):
            return
        snapped = self.snap_point(position, [layer])
        local = self.document.doc_to_layer(layer, snapped.x(), snapped.y())
        dx = local[0] - self._path_start_point.x()
        dy = local[1] - self._path_start_point.y()
        original = self._path_snapshot[self._path_component]
        component = layer.components[self._path_component]

        if mode == "anchor" and 0 <= self._path_anchor < len(component.anchors):
            anchor = component.anchors[self._path_anchor]
            source = original.anchors[self._path_anchor]
            anchor.move_to(source.x + dx, source.y + dy)
        elif mode == "handle" and 0 <= self._path_anchor < len(component.anchors):
            anchor = component.anchors[self._path_anchor]
            anchor.set_handle(self._path_handle, local[0] - anchor.x, local[1] - anchor.y)
        elif mode == "component":
            layer.components[self._path_component] = original.translated(dx, dy)
        else:
            return
        layer.touch()
        item = self.layer_item(layer)
        if item is not None:
            item.update()
        self._vector_overlay.refresh()

    def _finish_path_drag(self) -> None:
        if self._path_mode is None:
            return
        self._path_mode = None
        self._path_snapshot = []
        self.clear_smart_guides()
        if self.document.commit_meta("Editar trazado"):
            self.status_message.emit("Trazado actualizado")
        else:
            self.document.cancel_meta()

    # --------------------------------------------------------- corrector puntual
    def _begin_heal(self, position: QPointF) -> None:
        layer = self._paint_layer()
        if layer is None:
            return

        self._cancel_heal()
        self._heal_layer = layer
        self._heal_points = [position]
        item = QGraphicsPathItem()
        pen = QPen(QColor("#9ac3ea"), float(self.settings.heal_size))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        pen.setStyle(Qt.PenStyle.DashLine)
        item.setPen(pen)
        item.setBrush(QBrush(Qt.BrushStyle.NoBrush))
        item.setZValue(6_700.0)
        item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self._scene.addItem(item)
        self._heal_item = item
        self._update_heal_path()

    def _update_heal_path(self) -> None:
        item = self._heal_item
        if item is None:
            return
        path = QPainterPath()
        if self._heal_points:
            path.moveTo(self._heal_points[0])
            for point in self._heal_points[1:]:
                path.lineTo(point)
        item.setPath(path)

    def _move_heal(self, position: QPointF) -> None:
        if self._heal_item is None:
            return
        if self._heal_points:
            last = self._heal_points[-1]
            if hypot(position.x() - last.x(), position.y() - last.y()) < 1.0:
                return
        self._heal_points.append(position)
        self._update_heal_path()

    def _finish_heal(self) -> None:
        layer = self._heal_layer
        points = list(self._heal_points)
        self._cancel_heal()
        if layer is None or not points:
            return
        local = [
            self.document.doc_to_layer(layer, point.x(), point.y()) for point in points
        ]
        radius = (self.settings.heal_size / 2.0) / self.document.layer_scale(layer)
        mask = stroke_mask(layer.width, layer.height, local, radius)
        if self.document.heal_layer(layer, mask):
            self.status_message.emit("Corrector: imperfección corregida")
        else:
            self.status_message.emit("Corrector: no había nada que corregir")

    def _cancel_heal(self) -> None:
        if self._heal_item is not None:
            if self._heal_item.scene() is self._scene:
                self._scene.removeItem(self._heal_item)
            self._heal_item = None
        self._heal_layer = None
        self._heal_points = []

    # ------------------------------------------------------------------- crop
    def has_pending_crop(self) -> bool:
        return self._crop_item is not None

    def _start_crop(self, position: QPointF) -> None:
        self._cancel_crop()
        self._crop_start = position
        self._crop_rect = QRectF(position, position)
        item = QGraphicsRectItem()
        pen = QPen(QColor("#4d8bd0"), 0)
        pen.setStyle(Qt.PenStyle.DashLine)
        item.setPen(pen)
        item.setBrush(QColor(77, 139, 208, 40))
        item.setZValue(9_000.0)
        self._scene.addItem(item)
        self._crop_item = item

    def _update_crop(self, position: QPointF) -> None:
        if self._crop_item is None:
            return
        self._crop_rect = QRectF(self._crop_start, position).normalized()
        self._crop_item.setRect(self._crop_rect)

    def _cancel_crop(self) -> None:
        if self._crop_item is not None:
            if self._crop_item.scene() is self._scene:
                self._scene.removeItem(self._crop_item)
            self._crop_item = None
        self._crop_rect = QRectF()

    def cancel_crop(self) -> None:
        self._cancel_crop()

    def apply_crop(self) -> bool:
        """Aplica el recorte pendiente al lienzo. Devuelve True si se recortó."""
        if self._crop_item is None:
            self._cancel_crop()
            return False
        rect = self._crop_rect.intersected(self.canvas_rect())
        self._cancel_crop()
        if rect.width() < 2 or rect.height() < 2:
            return False
        self.document.crop_canvas(rect.x(), rect.y(), rect.width(), rect.height())
        return True

    # ----------------------------------------------------------------- eventos
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton or self._space_pan:
            super().mousePressEvent(event)
            return

        position = self.mapToScene(event.position().toPoint())
        tool = self._tool
        alt = bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)

        if tool in PAINT_TOOLS:
            if alt:
                self._pick_color(position)
            else:
                self._begin_stroke(position)
            event.accept()
            return
        if tool == Tool.CLONE:
            if alt:
                self.set_clone_source(position)
            else:
                self._begin_clone(position)
            event.accept()
            return
        if tool in (Tool.DODGE, Tool.BLUR):
            if alt:
                self._pick_color(position)
            else:
                self._begin_tone(position)
            event.accept()
            return
        if tool == Tool.SPONGE:
            if alt:
                self._pick_color(position)
            else:
                self._begin_sponge(position)
            event.accept()
            return
        if tool == Tool.PATCH:
            if alt:
                self._patch_source = (position.x(), position.y())
                self.status_message.emit("Parche: origen fijado")
            else:
                if self.document.patch_selection(
                    source=self._patch_source, feather=6
                ):
                    self.status_message.emit("Parche: textura clonada")
                else:
                    self.status_message.emit("Parche: crea antes una selección")
            event.accept()
            return
        if tool == Tool.PEN:
            self._pen_press(position)
            event.accept()
            return
        if tool == Tool.PATH_SELECT:
            self._path_press(position)
            event.accept()
            return
        if tool == Tool.SELECT_POLYGON:
            self._polygon_click(position)
            event.accept()
            return
        if tool == Tool.BUCKET:
            self._fill_at(position)
            event.accept()
            return
        if tool == Tool.GRADIENT:
            self._begin_gradient(position)
            event.accept()
            return
        if tool == Tool.SHAPE:
            self._begin_shape(position)
            event.accept()
            return
        if tool == Tool.HEAL:
            self._begin_heal(position)
            event.accept()
            return
        if tool == Tool.TEXT:
            self.text_requested.emit(position)
            event.accept()
            return
        if tool == Tool.EYEDROPPER:
            self._pick_color(position)
            event.accept()
            return
        if tool in (Tool.SELECT_RECT, Tool.SELECT_ELLIPSE):
            self._begin_rect_selection(position)
            event.accept()
            return
        if tool == Tool.SELECT_MAGNETIC:
            self._begin_magnetic(position)
            event.accept()
            return
        if tool == Tool.SELECT_LASSO:
            self._begin_lasso(position)
            event.accept()
            return
        if tool == Tool.SELECT_WAND:
            if self.document.magic_wand(position.x(), position.y(), self.settings.tolerance):
                self.status_message.emit("Varita mágica: selección creada")
            else:
                self.status_message.emit("Varita mágica: sin resultados")
            event.accept()
            return
        if tool == Tool.CROP:
            self._start_crop(position)
            event.accept()
            return
        if tool == Tool.ZOOM:
            factor = 1.25
            if alt:
                factor = 1 / 1.25
            self.set_zoom(self.zoom * factor)
            event.accept()
            return
        if tool == Tool.MOVE:
            hit = self._scene.itemAt(position, self.transform())
            if hit is None or hit is self._canvas_item or self._is_overlay(hit):
                self.document.set_active_layer(None)
                self.document.clear_layer_selection()

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        position = self.mapToScene(event.position().toPoint())
        self._track_ruler_cursor(position)

        if self._stroke is not None:
            self._move_stroke(position)
            event.accept()
            return
        if self._gradient_item is not None:
            self._update_gradient(
                position, bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            )
            event.accept()
            return
        if self._shape_item is not None:
            self._update_shape(
                position, bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            )
            event.accept()
            return
        if self._heal_item is not None:
            self._move_heal(position)
            event.accept()
            return
        if self._pen_component is not None:
            self._pen_move(position, bool(event.buttons() & Qt.MouseButton.LeftButton))
            event.accept()
            return
        if self._path_mode is not None:
            self._path_move(position)
            event.accept()
            return
        if self._polygon_item is not None:
            self._update_polygon_path(position)
            event.accept()
            return
        if self._selection_preview is not None:
            if self._magnetic_points is not None:
                self._update_magnetic(position)
            else:
                self._update_selection_preview(position)
            event.accept()
            return
        if self._crop_item is not None and not self._space_pan:
            self._update_crop(position)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            if self._pen_component is not None and self._tool == Tool.PEN:
                self._pen_drag = None
                event.accept()
                return
            if self._path_mode is not None:
                self._finish_path_drag()
                event.accept()
                return
            if self._stroke is not None:
                self._finish_stroke()
                event.accept()
                return
            if self._gradient_item is not None:
                self._update_gradient(
                    self.mapToScene(event.position().toPoint()),
                    bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier),
                )
                self._finish_gradient()
                event.accept()
                return
            if self._shape_item is not None:
                self._update_shape(
                    self.mapToScene(event.position().toPoint()),
                    bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier),
                )
                self._finish_shape()
                event.accept()
                return
            if self._heal_item is not None:
                self._move_heal(self.mapToScene(event.position().toPoint()))
                self._finish_heal()
                event.accept()
                return
            if self._selection_preview is not None:
                point = self.mapToScene(event.position().toPoint())
                if self._magnetic_points is not None:
                    self._update_magnetic(point)
                else:
                    self._update_selection_preview(point)
                self._finish_selection_preview()
                event.accept()
                return
            if self._crop_item is not None:
                self._update_crop(self.mapToScene(event.position().toPoint()))
                if self._crop_rect.width() < 2 or self._crop_rect.height() < 2:
                    self._cancel_crop()
                event.accept()
                return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            if self._tool == Tool.SELECT_POLYGON:
                self.finish_polygon()
                event.accept()
                return
            position = self.mapToScene(event.position().toPoint())
            item = self._scene.itemAt(position, self.transform())
            layer = item.layer if isinstance(item, LayerItem) else None
            if layer is None:
                candidate = self.document.active_layer
                if candidate is not None and candidate.text is not None:
                    layer = candidate
            if layer is not None and layer.text is not None:
                self.document.set_active_layer(layer)
                self.text_edit_requested.emit(layer)
                event.accept()
                return
        super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Space:
            if not event.isAutoRepeat():
                self.begin_space_pan()
            event.accept()
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.has_pending_polygon():
            self.finish_polygon()
            event.accept()
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.has_pending_crop():
            self.apply_crop()
            event.accept()
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.has_pending_pen():
            self.finish_pen()
            event.accept()
            return
        if event.key() == Qt.Key.Key_Escape:
            if self.has_pending_pen():
                self._cancel_pen()
                event.accept()
                return
            if self.has_pending_polygon():
                self._cancel_polygon()
                event.accept()
                return
            if self._heal_item is not None:
                self._cancel_heal()
                event.accept()
                return
            if self._shape_item is not None:
                self._cancel_shape()
                event.accept()
                return
            if self._gradient_item is not None:
                self._cancel_gradient()
                event.accept()
                return
            if self.has_pending_crop():
                self._cancel_crop()
                event.accept()
                return
            if self.document.selection is not None:
                self.document.clear_selection()
                event.accept()
                return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Space:
            if not event.isAutoRepeat():
                self.end_space_pan()
            event.accept()
            return
        super().keyReleaseEvent(event)
