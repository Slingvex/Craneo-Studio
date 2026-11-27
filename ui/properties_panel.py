"""Panel Propiedades (Fase 9): edición en vivo de la capa activa.

Muestra los controles adecuados al tipo de capa seleccionada:

* `AdjustmentLayer`: tipo de ajuste, parámetros y curvas por canal.
* `VectorLayer`: relleno, contorno y grosor de todos sus trazados.
* Capa de texto: fuente, tamaño, curvatura y espaciado.
"""

from __future__ import annotations

from dataclasses import replace

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from core.adjustment_layer import ADJUSTMENT_LABELS, ADJUSTMENT_TYPES
from core.document import Document
from ui.color_widgets import ColorButton


class PropertiesPanel(QWidget):
    """Propiedades contextuales de la capa activa, con edición inmediata."""

    def __init__(self, document: Document, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("PropertiesPanel")
        self.document = document
        self._layer = None
        self._spins: dict[str, QSpinBox] = {}
        self._syncing = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(8)
        self.title = QLabel("Propiedades", self)
        self.title.setObjectName("PanelTitle")
        layout.addWidget(self.title)

        self.stack = QStackedWidget(self)
        layout.addWidget(self.stack, 1)

        self.empty_page = QWidget(self)
        empty_layout = QVBoxLayout(self.empty_page)
        empty_layout.setContentsMargins(0, 0, 0, 0)
        empty_layout.addWidget(
            QLabel("Selecciona una capa de ajuste, vectorial o de texto.", self.empty_page)
        )
        empty_layout.addStretch(1)
        self.stack.addWidget(self.empty_page)

        self.adjustment_page = QWidget(self)
        adjustment_layout = QVBoxLayout(self.adjustment_page)
        adjustment_layout.setContentsMargins(0, 0, 0, 0)
        self.adjustment_combo = QComboBox(self.adjustment_page)
        for key, label in ADJUSTMENT_TYPES:
            self.adjustment_combo.addItem(label, key)
        self.adjustment_combo.currentIndexChanged.connect(self._change_adjustment)
        adjustment_layout.addWidget(self.adjustment_combo)
        self.adjustment_form = QFormLayout()
        self.adjustment_form.setSpacing(6)
        adjustment_layout.addLayout(self.adjustment_form)
        adjustment_layout.addStretch(1)
        self.stack.addWidget(self.adjustment_page)

        self.vector_page = QWidget(self)
        vector_layout = QFormLayout(self.vector_page)
        self.vector_fill = ColorButton(QColor("#4d8bd0"), self.vector_page, "Relleno")
        self.vector_fill.color_changed.connect(self._change_vector_fill)
        self.vector_stroke = ColorButton(QColor("#f5f5f5"), self.vector_page, "Contorno")
        self.vector_stroke.color_changed.connect(self._change_vector_stroke)
        self.vector_width = QSpinBox(self.vector_page)
        self.vector_width.setRange(0, 80)
        self.vector_width.setSuffix(" px")
        self.vector_width.valueChanged.connect(self._change_vector_width)
        vector_layout.addRow("Relleno", self.vector_fill)
        vector_layout.addRow("Contorno", self.vector_stroke)
        vector_layout.addRow("Grosor", self.vector_width)
        self.stack.addWidget(self.vector_page)

        self.text_page = QWidget(self)
        text_layout = QFormLayout(self.text_page)
        self.text_family_label = QLabel("-", self.text_page)
        self.text_size = QSpinBox(self.text_page)
        self.text_size.setRange(4, 600)
        self.text_size.setSuffix(" px")
        self.text_size.valueChanged.connect(self._change_text)
        self.text_curve = self._slider(-100, 100, self.text_page, "Curvatura")
        self.text_tracking = self._slider(-30, 80, self.text_page, "Espaciado")
        text_layout.addRow("Fuente", self.text_family_label)
        text_layout.addRow("Tamaño", self.text_size)
        text_layout.addRow("Curva", self.text_curve[0])
        text_layout.addRow("Tracking", self.text_tracking[0])
        self.stack.addWidget(self.text_page)

        self.refresh()

    def _slider(self, minimum: int, maximum: int, parent, _name: str):
        box = QWidget(parent)
        layout = QHBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        slider = QSlider(Qt.Orientation.Horizontal, box)
        slider.setRange(minimum, maximum)
        label = QLabel("0", box)
        label.setMinimumWidth(34)
        slider.valueChanged.connect(lambda value: label.setText(str(value)))
        slider.valueChanged.connect(self._change_text)
        layout.addWidget(slider, 1)
        layout.addWidget(label)
        return box, slider

    # ------------------------------------------------------------------ refresco
    def refresh(self) -> None:
        layer = self.document.active_layer
        self._layer = layer
        self._syncing = True
        try:
            if layer is None:
                self.title.setText("Propiedades")
                self.stack.setCurrentWidget(self.empty_page)
                return
            kind = getattr(layer, "kind", "raster")
            if kind == "adjustment":
                self.title.setText(f"Ajuste · {layer.name}")
                index = self.adjustment_combo.findData(layer.adjustment)
                self.adjustment_combo.setCurrentIndex(max(0, index))
                self._build_adjustment_fields(layer)
                self.stack.setCurrentWidget(self.adjustment_page)
            elif kind == "vector":
                self.title.setText(f"Vector · {layer.name}")
                component = layer.components[0] if getattr(layer, "components", None) else None
                if component is not None:
                    self.vector_fill.set_color(QColor(component.fill or "#000000"))
                    self.vector_stroke.set_color(QColor(component.stroke or "#000000"))
                    self.vector_width.setValue(int(round(component.stroke_width)))
                self.stack.setCurrentWidget(self.vector_page)
            elif getattr(layer, "text", None) is not None:
                self.title.setText(f"Texto · {layer.name}")
                self.text_family_label.setText(layer.text.family)
                self.text_size.setValue(int(layer.text.size))
                self.text_curve[1].setValue(int(layer.text.curve))
                self.text_tracking[1].setValue(int(layer.text.tracking))
                self.stack.setCurrentWidget(self.text_page)
            else:
                self.title.setText(f"Ráster · {layer.name}")
                self.stack.setCurrentWidget(self.empty_page)
        finally:
            self._syncing = False

    def _clear_form(self) -> None:
        while self.adjustment_form.rowCount():
            self.adjustment_form.removeRow(0)
        self._spins.clear()

    def _spin(self, key: str, minimum: int, maximum: int, value: int) -> QSpinBox:
        spin = QSpinBox(self.adjustment_page)
        spin.setRange(minimum, maximum)
        spin.setValue(int(value))
        spin.valueChanged.connect(self._change_adjustment_params)
        self._spins[key] = spin
        return spin

    def _build_adjustment_fields(self, layer) -> None:
        self._clear_form()
        adjustment = layer.adjustment
        params = layer.params
        if adjustment == "levels":
            self.adjustment_form.addRow("Sombras", self._spin("shadows", 0, 254, params.get("shadows", 0)))
            self.adjustment_form.addRow("Gamma", self._spin("gamma", 10, 300, params.get("gamma", 100)))
            self.adjustment_form.addRow("Luces", self._spin("highlights", 1, 255, params.get("highlights", 255)))
        elif adjustment == "brightness":
            self.adjustment_form.addRow("Brillo", self._spin("brightness", -100, 100, params.get("brightness", 0)))
            self.adjustment_form.addRow("Contraste", self._spin("contrast", -100, 100, params.get("contrast", 0)))
        elif adjustment == "hue":
            self.adjustment_form.addRow("Tono", self._spin("hue", -180, 180, params.get("hue", 0)))
            self.adjustment_form.addRow("Saturación", self._spin("saturation", -100, 100, params.get("saturation", 0)))
            self.adjustment_form.addRow("Luminosidad", self._spin("lightness", -100, 100, params.get("lightness", 0)))
        elif adjustment == "curves":
            points = params.get("points") or {}
            for channel, label in (("rgb", "RGB"), ("r", "Rojo"), ("g", "Verde"), ("b", "Azul")):
                values = points.get(channel) or [[0, 0], [128, 128], [255, 255]]
                middle = int(values[len(values) // 2][1]) if values else 128
                self.adjustment_form.addRow(f"Punto medio {label}", self._spin(channel, 0, 255, middle))

    # ------------------------------------------------------------------ cambios
    def _change_adjustment(self, _index: int) -> None:
        if self._syncing or self._layer is None:
            return
        adjustment = self.adjustment_combo.currentData()
        if adjustment:
            self.document.set_adjustment(self._layer, str(adjustment))
            self.refresh()

    def _change_adjustment_params(self, *_args) -> None:
        if self._syncing or self._layer is None or getattr(self._layer, "kind", "") != "adjustment":
            return
        if self._layer.adjustment == "curves":
            points = {key: [[0, 0], [128, 128], [255, 255]] for key in ("rgb", "r", "g", "b")}
            for key in ("rgb", "r", "g", "b"):
                spin = self._spins.get(key)
                if spin is not None:
                    points[key][1] = [128, int(spin.value())]
            self.document.set_adjustment_params(self._layer, {"points": points})
        else:
            values = {key: int(spin.value()) for key, spin in self._spins.items()}
            self.document.set_adjustment_params(self._layer, values)

    def _change_vector_fill(self) -> None:
        if self._syncing or self._layer is None:
            return
        color = self.vector_fill.color()
        self.document.set_vector_style(self._layer, fill=color.name())

    def _change_vector_stroke(self) -> None:
        if self._syncing or self._layer is None:
            return
        color = self.vector_stroke.color()
        self.document.set_vector_style(
            self._layer, stroke=color.name(), width=max(1, self.vector_width.value())
        )

    def _change_vector_width(self, value: int) -> None:
        if self._syncing or self._layer is None:
            return
        self.document.set_vector_style(self._layer, width=int(value))

    def _change_text(self, *_args) -> None:
        if self._syncing or self._layer is None or getattr(self._layer, "text", None) is None:
            return
        content = replace(
            self._layer.text,
            size=int(self.text_size.value()),
            curve=int(self.text_curve[1].value()),
            tracking=int(self.text_tracking[1].value()),
        )
        if content != self._layer.text:
            self.document.set_text(self._layer, content, "Propiedades de texto")
