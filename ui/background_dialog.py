"""Diálogo «Quitar fondo» con tolerancia ajustable y vista previa en vivo."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from core.retouch import remove_background
from ui.live_preview import LivePixelDialog


class BackgroundDialog(LivePixelDialog):
    """Recorta el fondo conectado a los bordes de la capa activa."""

    def __init__(self, document, layer, parent=None) -> None:
        super().__init__(document, layer, parent)
        self._label = "Quitar fondo"
        self._loading = True
        self.setWindowTitle(f"Quitar fondo — {layer.name}")
        self.setMinimumWidth(620)

        controls = QVBoxLayout()
        controls.setSpacing(10)

        title = QLabel("QUITAR FONDO", self)
        title.setObjectName("PanelHeader")
        controls.addWidget(title)

        hint = QLabel(
            "Detecta el fondo conectado a los bordes de la capa y lo vuelve\n"
            "transparente, conservando el sujeto principal.",
            self,
        )
        hint.setObjectName("MutedLabel")
        hint.setWordWrap(True)
        controls.addWidget(hint)

        self.tolerance_slider = self._slider(
            controls, "Tolerancia", 0, 255, 32, ""
        )
        self.feather_slider = self._slider(controls, "Suavizado", 0, 8, 2, " px")
        controls.addStretch(1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Quitar fondo")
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
        layout.addLayout(body)

        self._loading = False
        self._refresh()

    def _slider(
        self,
        layout: QVBoxLayout,
        name: str,
        minimum: int,
        maximum: int,
        value: int,
        suffix: str,
    ) -> QSlider:
        row = QWidget(self)
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.setSpacing(8)

        label = QLabel(name, self)
        label.setObjectName("MutedLabel")
        label.setMinimumWidth(78)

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
        layout.addWidget(row)
        return slider

    def result_pixels(self):
        return remove_background(
            self.original(),
            int(self.tolerance_slider.value()),
            float(self.feather_slider.value()),
        )[0]

    def _refresh(self) -> None:
        if self._loading:
            return
        self.show_pixels(self.result_pixels())
