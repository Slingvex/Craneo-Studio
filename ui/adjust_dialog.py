"""Diálogo de ajustes de color y filtros con vista previa en vivo."""

from __future__ import annotations

import numpy as np
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from core.adjustments import (
    ADJUST_LABELS,
    SIMPLE_ADJUSTMENTS,
    apply_adjustment,
    luminance_histogram,
)
from ui.live_preview import LivePixelDialog

HISTOGRAM_WIDTH = 274
HISTOGRAM_HEIGHT = 58


def histogram_pixmap(pixels: np.ndarray, width: int = HISTOGRAM_WIDTH) -> QPixmap:
    """Dibuja el histograma de luminancia de la capa (útil en Niveles)."""
    counts = luminance_histogram(pixels).astype(np.float32)
    pixmap = QPixmap(width, HISTOGRAM_HEIGHT)
    pixmap.fill(QColor("#1c1c1c"))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    painter.setPen(QColor("#2c2c2c"))
    for index in range(1, 4):
        x = int(width * index / 4)
        painter.drawLine(x, 0, x, HISTOGRAM_HEIGHT)

    peak = float(counts.max()) if counts.size else 0.0
    if peak > 0:
        painter.setPen(QColor("#6fa8e0"))
        for column in range(width):
            low = int(column * 256 / width)
            high = max(low + 1, int((column + 1) * 256 / width))
            value = float(counts[low:high].max() or 0.0)
            height = int(round((value / peak) * (HISTOGRAM_HEIGHT - 4)))
            if height <= 0:
                continue
            painter.drawLine(column, HISTOGRAM_HEIGHT - 1, column, HISTOGRAM_HEIGHT - height)
    painter.setPen(QColor("#3a3a3a"))
    painter.drawRect(0, 0, width - 1, HISTOGRAM_HEIGHT - 1)
    painter.end()
    return pixmap


class AdjustDialog(LivePixelDialog):
    """Brillo, tono, niveles, desenfoques, enfoque, mosaico, gris e invertir."""

    def __init__(self, document, layer, mode: str = "brightness", parent=None) -> None:
        super().__init__(document, layer, parent)
        self.mode = mode if mode in ADJUST_LABELS else "brightness"
        self._label = ADJUST_LABELS[self.mode]
        self._loading = True

        self.setWindowTitle(f"{self._label} — {layer.name}")
        self.setMinimumWidth(640)

        self.sliders: dict[str, QSlider] = {}
        self.value_labels: dict[str, QLabel] = {}

        controls = QVBoxLayout()
        controls.setSpacing(10)

        title = QLabel(self._label.upper(), self)
        title.setObjectName("PanelHeader")
        controls.addWidget(title)

        self.histogram = QLabel(self)
        self.histogram.setFixedSize(HISTOGRAM_WIDTH, HISTOGRAM_HEIGHT)
        self.histogram.setPixmap(histogram_pixmap(self.original()))
        self.histogram.setToolTip("Histograma de luminancia de la capa")
        self.histogram.setVisible(self.mode in ("levels", "brightness"))
        controls.addWidget(self.histogram)

        if self.mode == "brightness":
            self._add_slider(controls, "brightness", "Brillo", -100, 100, 0, "%")
            self._add_slider(controls, "contrast", "Contraste", -100, 100, 0, "%")
        elif self.mode == "hue":
            self._add_slider(controls, "hue", "Tono", -180, 180, 0, "°")
            self._add_slider(controls, "saturation", "Saturación", -100, 100, 0, "%")
            self._add_slider(controls, "lightness", "Luminosidad", -100, 100, 0, "%")
        elif self.mode == "levels":
            self._add_slider(controls, "shadows", "Sombras", 0, 254, 0, "")
            self._add_slider(controls, "gamma", "Medios tonos", 10, 300, 100, "")
            self._add_slider(controls, "highlights", "Luces", 1, 255, 255, "")
        elif self.mode == "blur":
            self._add_slider(controls, "radius", "Radio", 0, 50, 0, " px")
        elif self.mode == "motion":
            self._add_slider(controls, "angle", "Ángulo", -180, 180, 0, "°")
            self._add_slider(controls, "distance", "Distancia", 0, 50, 12, " px")
        elif self.mode == "sharpen":
            self._add_slider(controls, "amount", "Intensidad", 0, 200, 80, " %")
        elif self.mode == "mosaic":
            self._add_slider(controls, "block", "Bloque", 2, 64, 8, " px")
        else:
            hint = QLabel(
                "Este ajuste se aplica directamente sobre la capa activa.\n"
                "Pulsa Aplicar para guardarlo en el historial.",
                self,
            )
            hint.setObjectName("MutedLabel")
            hint.setWordWrap(True)
            controls.addWidget(hint)

        controls.addStretch(1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Aplicar")
        buttons.button(QDialogButtonBox.StandardButton.Ok).setObjectName("AccentButton")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        controls.addWidget(buttons)

        body = QHBoxLayout()
        body.setSpacing(18)
        body.addWidget(self.preview)
        body.addLayout(controls, 1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(10)
        layout.addLayout(body)

        self._loading = False
        self._refresh()

    # ------------------------------------------------------------------ UI
    def _add_slider(
        self,
        layout: QVBoxLayout,
        key: str,
        name: str,
        minimum: int,
        maximum: int,
        value: int,
        suffix: str,
    ) -> None:
        row = QWidget(self)
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.setSpacing(8)

        label = QLabel(name, self)
        label.setObjectName("MutedLabel")
        label.setMinimumWidth(84)

        slider = QSlider(Qt.Orientation.Horizontal, row)
        slider.setRange(minimum, maximum)
        slider.setValue(value)
        slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        value_label = QLabel(f"{value}{suffix}", row)
        value_label.setObjectName("ValueLabel")
        value_label.setMinimumWidth(50)

        def update(new_value: int) -> None:
            value_label.setText(f"{new_value}{suffix}")
            self._refresh()

        slider.valueChanged.connect(update)
        row_layout.addWidget(label)
        row_layout.addWidget(slider, 1)
        row_layout.addWidget(value_label)

        self.sliders[key] = slider
        self.value_labels[key] = value_label
        layout.addWidget(row)

    # ------------------------------------------------------------- píxeles
    def params(self) -> dict:
        return {key: slider.value() for key, slider in self.sliders.items()}

    def adjusted(self):
        return apply_adjustment(self.original(), self.mode, **self.params())

    def _refresh(self) -> None:
        if self._loading:
            return
        self.show_pixels(self.adjusted())
