"""Widgets de color frontal/fondo de Craneo Studio."""

from __future__ import annotations

from PyQt6.QtCore import QRect, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import QColorDialog, QPushButton, QWidget

from core.painting import PaintSettings


class ColorSwatches(QWidget):
    """Cuadros superpuestos de color frontal y de fondo."""

    colors_changed = pyqtSignal()

    def __init__(self, settings: PaintSettings, parent=None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.setFixedSize(58, 58)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Color frontal y de fondo · clic para elegir · X intercambia")

    def _front_rect(self) -> QRect:
        return QRect(2, 2, 34, 34)

    def _back_rect(self) -> QRect:
        return QRect(21, 21, 34, 34)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        border = QPen(QColor("#141414"), 1)
        painter.setPen(border)
        painter.setBrush(self.settings.background)
        painter.drawRect(self._back_rect())
        painter.setBrush(self.settings.foreground)
        painter.drawRect(self._front_rect())
        painter.setPen(QPen(QColor("#5a5a5a"), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(self._front_rect())
        painter.end()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        position = event.position().toPoint()
        if self._front_rect().contains(position):
            self._choose(front=True)
        elif self._back_rect().contains(position):
            self._choose(front=False)
        else:
            super().mousePressEvent(event)

    def _choose(self, front: bool) -> None:
        current = self.settings.foreground if front else self.settings.background
        color = QColorDialog.getColor(current, self, "Elegir color")
        if not color.isValid():
            return
        if front:
            self.settings.foreground = color
        else:
            self.settings.background = color
        self.update()
        self.colors_changed.emit()


class ColorPreview(QWidget):
    """Muestra el color frontal junto al de fondo (barra de opciones)."""

    def __init__(self, settings: PaintSettings, parent=None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.setFixedSize(48, 20)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setPen(QPen(QColor("#4a4a4a"), 1))
        painter.setBrush(self.settings.foreground)
        painter.drawRect(QRect(0, 1, 30, 18))
        painter.setBrush(self.settings.background)
        painter.drawRect(QRect(18, 1, 30, 18))
        painter.end()


class ColorButton(QPushButton):
    """Botón cuadrado que muestra un color y abre el selector al pulsarlo."""

    color_changed = pyqtSignal(QColor)

    def __init__(self, color: QColor, parent=None, tooltip: str = "Elegir color") -> None:
        super().__init__(parent)
        self._color = QColor(color)
        self.setFixedSize(46, 22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setToolTip(tooltip)
        self.clicked.connect(self._choose)
        self._apply_style()

    def color(self) -> QColor:
        return QColor(self._color)

    def set_color(self, color: QColor) -> None:
        self._color = QColor(color)
        self._apply_style()

    def _apply_style(self) -> None:
        name = self._color.name()
        self.setStyleSheet(
            "QPushButton { background-color: %s; border: 1px solid #6a6a6a;"
            " border-radius: 4px; }"
            "QPushButton:hover { border-color: #9ac3ea; }" % name
        )

    def _choose(self) -> None:
        color = QColorDialog.getColor(self._color, self.window(), "Elegir color")
        if not color.isValid():
            return
        self.set_color(color)
        self.color_changed.emit(QColor(color))
