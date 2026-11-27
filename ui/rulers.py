"""Reglas en píxeles arrastrables para el lienzo (Fase 7).

Las reglas son widgets hijos de `CanvasView`: se dibujan sobre el borde
superior e izquierdo del lienzo, siguen el zoom/desplazamiento en tiempo real y
permiten arrastrar guías hacia el documento.
"""

from __future__ import annotations

from math import ceil, floor, log10

from PyQt6.QtCore import QPoint, QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import QWidget

THICKNESS = 22
BACKGROUND = QColor("#1b1b1b")
BORDER = QColor("#3a3a3a")
TEXT = QColor("#9a9a9a")
TICK = QColor("#6f6f6f")
MARKER = QColor("#FF3B9A")

#: Separación mínima (px de pantalla) entre marcas numeradas.
MIN_TICK_SPACING = 58.0


def tick_step(zoom: float) -> float:
    """Paso en píxeles de documento para que las marcas no se solapen."""
    zoom = max(float(zoom), 1e-6)
    target = MIN_TICK_SPACING / zoom
    exponent = floor(log10(max(target, 1e-6)))
    base = 10.0 ** exponent
    for factor in (1.0, 2.0, 5.0, 10.0):
        step = base * factor
        if step >= target:
            return step
    return base * 10.0


class Ruler(QWidget):
    """Regla horizontal o vertical sincronizada con el lienzo."""

    guide_requested = pyqtSignal(str, float)
    guide_released = pyqtSignal()

    def __init__(self, view, orientation: str = "h", parent=None) -> None:
        super().__init__(parent or view)
        self.view = view
        self.orientation = orientation
        self._cursor = None
        self._dragging = False
        self.setMouseTracking(True)
        if orientation == "h":
            self.setCursor(Qt.CursorShape.SplitVCursor)
            self.setFixedHeight(THICKNESS)
        else:
            self.setCursor(Qt.CursorShape.SplitHCursor)
            self.setFixedWidth(THICKNESS)
        self.setToolTip("Arrastra desde la regla para crear una guía")

    # ------------------------------------------------------------- geometría
    def _viewport_origin(self) -> QPoint:
        view = self.view
        return view.viewport().mapTo(view, QPoint(0, 0))

    def _scene_to_widget(self, value: float) -> float:
        view = self.view
        origin = self._viewport_origin()
        if self.orientation == "h":
            return float(view.mapFromScene(QPointF(value, 0.0)).x() - origin.x())
        return float(view.mapFromScene(QPointF(0.0, value)).y() - origin.y())

    def _widget_to_scene(self, value: float) -> float:
        view = self.view
        origin = self._viewport_origin()
        if self.orientation == "h":
            return float(view.mapToScene(QPoint(origin.x() + int(value), origin.y())).x())
        return float(view.mapToScene(QPoint(origin.x(), origin.y() + int(value))).y())

    def track_cursor(self, position: QPointF | None) -> None:
        self._cursor = None if position is None else (
            position.x() if self.orientation == "h" else position.y()
        )
        self.update()

    # --------------------------------------------------------------- dibujado
    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), BACKGROUND)
        painter.setPen(QPen(BORDER, 1))
        if self.orientation == "h":
            painter.drawLine(0, self.height() - 1, self.width(), self.height() - 1)
        else:
            painter.drawLine(self.width() - 1, 0, self.width() - 1, self.height())

        zoom = max(self.view.zoom, 1e-6)
        step = tick_step(zoom)
        length = self.width() if self.orientation == "h" else self.height()
        start_scene = self._widget_to_scene(0.0)
        end_scene = self._widget_to_scene(float(length))
        first = floor(min(start_scene, end_scene) / step) * step

        font = QFont(self.font())
        font.setPointSizeF(6.5)
        painter.setFont(font)

        value = first
        limit = max(start_scene, end_scene) + step
        while value <= limit:
            offset = self._scene_to_widget(value)
            if -40 <= offset <= length + 40:
                painter.setPen(QPen(TICK, 1))
                if self.orientation == "h":
                    painter.drawLine(int(offset), 5, int(offset), THICKNESS - 1)
                    painter.setPen(QPen(TEXT, 1))
                    painter.drawText(
                        QRectF(offset + 3, 1, 54, 11),
                        int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                        f"{int(round(value))}",
                    )
                else:
                    painter.drawLine(5, int(offset), THICKNESS - 1, int(offset))
                    painter.save()
                    painter.translate(2, offset + 3)
                    painter.rotate(-90)
                    painter.setPen(QPen(TEXT, 1))
                    painter.drawText(
                        QRectF(0, 0, 54, 11),
                        int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                        f"{int(round(value))}",
                    )
                    painter.restore()
            # Marcas intermedias cada step / 5.
            for sub in range(1, 5):
                intermediate = value + step * sub / 5.0
                if intermediate > limit:
                    break
                offset = self._scene_to_widget(intermediate)
                if -5 <= offset <= length + 5:
                    painter.setPen(QPen(TICK, 1))
                    size = 3 if sub == 2 else 2
                    if self.orientation == "h":
                        painter.drawLine(
                            int(offset), THICKNESS - 1 - size, int(offset), THICKNESS - 1
                        )
                    else:
                        painter.drawLine(
                            THICKNESS - 1 - size, int(offset), THICKNESS - 1, int(offset)
                        )
            value += step

        if self._cursor is not None:
            offset = self._scene_to_widget(self._cursor)
            painter.setPen(QPen(MARKER, 2))
            if self.orientation == "h":
                painter.drawLine(int(offset), 0, int(offset), THICKNESS)
            else:
                painter.drawLine(0, int(offset), THICKNESS, int(offset))
        painter.end()

    # ---------------------------------------------------------------- eventos
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        if getattr(self.view.document.guides, "locked", False):
            event.ignore()
            return
        self._dragging = True
        self.guide_requested.emit(self.orientation, self._scene_value(event.position()))
        event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._dragging:
            self.guide_requested.emit(self.orientation, self._scene_value(event.position()))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        was_dragging = self._dragging
        self._dragging = False
        if was_dragging:
            self.guide_released.emit()
        super().mouseReleaseEvent(event)

    def _scene_value(self, position) -> float:
        if self.orientation == "h":
            return self._widget_to_scene(position.y())
        return self._widget_to_scene(position.x())


class RulerCorner(QWidget):
    """Esquina superior izquierda entre ambas reglas."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(THICKNESS, THICKNESS)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), BACKGROUND)
        painter.setPen(QPen(BORDER, 1))
        painter.drawLine(0, self.height() - 1, self.width(), self.height() - 1)
        painter.drawLine(self.width() - 1, 0, self.width() - 1, self.height())
        painter.end()
