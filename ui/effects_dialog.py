"""Diálogo de estilos de capa profesionales de Craneo Studio."""

from __future__ import annotations

import numpy as np
from PyQt6.QtCore import QRect, Qt
from PyQt6.QtGui import QColor, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
)

from core.effects import (
    BevelEffect,
    ColorOverlayEffect,
    GlowEffect,
    GradientOverlayEffect,
    InnerGlowEffect,
    LayerEffects,
    ShadowEffect,
    StrokeEffect,
    render_layer_effects,
)
from ui.canvas_view import qimage_from_array
from ui.color_widgets import ColorButton

PREVIEW_WIDTH = 336
PREVIEW_HEIGHT = 220


class EffectsDialog(QDialog):
    """Estilos fx con vista previa en vivo sobre la capa activa."""

    def __init__(self, document, layer, parent=None) -> None:
        super().__init__(parent)
        self.document = document
        self.layer = layer
        self._before = document.capture_state()
        self._loading = True

        self.setWindowTitle(f"Estilos de capa — {layer.name}")
        self.setMinimumSize(720, 640)

        effects = layer.effects or LayerEffects()

        # ------------------------------------------------------------ contorno
        self.stroke_check = QCheckBox("Trazo / Contorno", self)
        self.stroke_check.setChecked(effects.stroke.enabled)
        self.stroke_width, self.stroke_width_label = self._slider(
            1, 40, effects.stroke.width, " px"
        )
        self.stroke_color = ColorButton(QColor(effects.stroke.color), self, "Color del contorno")

        # -------------------------------------------------------------- sombra
        self.shadow_check = QCheckBox("Sombra paralela", self)
        self.shadow_check.setChecked(effects.shadow.enabled)
        self.shadow_color = ColorButton(QColor(effects.shadow.color), self, "Color de la sombra")
        self.shadow_opacity, self.shadow_opacity_label = self._slider(
            0, 100, effects.shadow.opacity, " %"
        )
        self.shadow_blur, self.shadow_blur_label = self._slider(0, 40, effects.shadow.blur, " px")
        self.shadow_x, self.shadow_x_label = self._slider(
            -60, 60, effects.shadow.distance_x, " px"
        )
        self.shadow_y, self.shadow_y_label = self._slider(
            -60, 60, effects.shadow.distance_y, " px"
        )

        # ---------------------------------------------------------- resplandor
        self.glow_check = QCheckBox("Resplandor exterior", self)
        self.glow_check.setChecked(effects.glow.enabled)
        self.glow_color = ColorButton(QColor(effects.glow.color), self, "Color del resplandor")
        self.glow_size, self.glow_size_label = self._slider(1, 60, effects.glow.size, " px")
        self.glow_opacity, self.glow_opacity_label = self._slider(
            0, 100, effects.glow.opacity, " %"
        )

        # -------------------------------------------------- resplandor interior
        inner = effects.inner_glow
        self.inner_glow_check = QCheckBox("Resplandor interior", self)
        self.inner_glow_check.setChecked(inner.enabled)
        self.inner_glow_color = ColorButton(QColor(inner.color), self, "Color del resplandor interior")
        self.inner_glow_size, self.inner_glow_size_label = self._slider(1, 80, inner.size, " px")
        self.inner_glow_opacity, self.inner_glow_opacity_label = self._slider(
            0, 100, inner.opacity, " %"
        )

        # ------------------------------------------------- superposición color
        overlay = effects.color_overlay
        self.color_overlay_check = QCheckBox("Superposición de color", self)
        self.color_overlay_check.setChecked(overlay.enabled)
        self.color_overlay_color = ColorButton(
            QColor(overlay.color), self, "Color de la superposición"
        )
        self.color_overlay_opacity, self.color_overlay_opacity_label = self._slider(
            0, 100, overlay.opacity, " %"
        )

        # --------------------------------------------- superposición degradado
        gradient = effects.gradient_overlay
        self.gradient_check = QCheckBox("Superposición de degradado", self)
        self.gradient_check.setChecked(gradient.enabled)
        self.gradient_color_a = ColorButton(QColor(gradient.color_a), self, "Color inicial")
        self.gradient_color_b = ColorButton(QColor(gradient.color_b), self, "Color final")
        self.gradient_angle, self.gradient_angle_label = self._slider(
            -180, 180, gradient.angle, "°"
        )
        self.gradient_opacity, self.gradient_opacity_label = self._slider(
            0, 100, gradient.opacity, " %"
        )

        # --------------------------------------------------------------- bisel
        bevel = effects.bevel
        self.bevel_check = QCheckBox("Bisel y relieve", self)
        self.bevel_check.setChecked(bevel.enabled)
        self.bevel_depth, self.bevel_depth_label = self._slider(1, 40, bevel.depth, " px")
        self.bevel_soften, self.bevel_soften_label = self._slider(0, 20, bevel.soften, " px")
        self.bevel_opacity, self.bevel_opacity_label = self._slider(
            0, 100, bevel.opacity, " %"
        )

        self.preview = QLabel(self)
        self.preview.setFixedSize(PREVIEW_WIDTH, PREVIEW_HEIGHT)
        self.preview.setObjectName("EffectsPreview")
        self.preview.setToolTip("Vista previa en vivo de la capa con sus efectos")

        clear_button = QPushButton("Quitar todos los efectos", self)
        clear_button.setObjectName("OptionButton")
        clear_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        clear_button.clicked.connect(self._clear_effects)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Aplicar")
        buttons.button(QDialogButtonBox.StandardButton.Ok).setObjectName("AccentButton")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(10)

        body = QHBoxLayout()
        body.setSpacing(16)
        body.addWidget(self.preview, 0, Qt.AlignmentFlag.AlignTop)

        controls = QWidgetContainer(self)
        stack = QVBoxLayout(controls)
        stack.setContentsMargins(0, 0, 8, 0)
        stack.setSpacing(8)

        stack.addWidget(self._group_title("CONTORNO"))
        stack.addWidget(self.stroke_check)
        stack.addLayout(
            self._row("Grosor", self.stroke_width, self.stroke_width_label, self.stroke_color)
        )
        stack.addWidget(self._group_title("SOMBRA"))
        stack.addWidget(self.shadow_check)
        stack.addLayout(
            self._row("Opacidad", self.shadow_opacity, self.shadow_opacity_label, self.shadow_color)
        )
        stack.addLayout(self._row("Desenfoque", self.shadow_blur, self.shadow_blur_label))
        stack.addLayout(self._row("X", self.shadow_x, self.shadow_x_label))
        stack.addLayout(self._row("Y", self.shadow_y, self.shadow_y_label))
        stack.addWidget(self._group_title("RESPLANDOR EXTERIOR"))
        stack.addWidget(self.glow_check)
        stack.addLayout(
            self._row("Tamaño", self.glow_size, self.glow_size_label, self.glow_color)
        )
        stack.addLayout(self._row("Opacidad", self.glow_opacity, self.glow_opacity_label))
        stack.addWidget(self._group_title("RESPLANDOR INTERIOR"))
        stack.addWidget(self.inner_glow_check)
        stack.addLayout(
            self._row(
                "Tamaño", self.inner_glow_size, self.inner_glow_size_label, self.inner_glow_color
            )
        )
        stack.addLayout(
            self._row("Opacidad", self.inner_glow_opacity, self.inner_glow_opacity_label)
        )
        stack.addWidget(self._group_title("SUPERPOSICIÓN DE COLOR"))
        stack.addWidget(self.color_overlay_check)
        stack.addLayout(
            self._row(
                "Opacidad",
                self.color_overlay_opacity,
                self.color_overlay_opacity_label,
                self.color_overlay_color,
            )
        )
        stack.addWidget(self._group_title("SUPERPOSICIÓN DE DEGRADADO"))
        stack.addWidget(self.gradient_check)
        stack.addLayout(
            self._row("Ángulo", self.gradient_angle, self.gradient_angle_label)
        )
        stack.addLayout(
            self._row(
                "Opacidad",
                self.gradient_opacity,
                self.gradient_opacity_label,
                self.gradient_color_a,
            )
        )
        stack.addLayout(self._color_row("Color final", self.gradient_color_b))
        stack.addWidget(self._group_title("BISEL Y RELIEVE"))
        stack.addWidget(self.bevel_check)
        stack.addLayout(self._row("Profundidad", self.bevel_depth, self.bevel_depth_label))
        stack.addLayout(self._row("Suavizado", self.bevel_soften, self.bevel_soften_label))
        stack.addLayout(self._row("Opacidad", self.bevel_opacity, self.bevel_opacity_label))
        stack.addStretch(1)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(controls)
        scroll.setMinimumWidth(340)
        body.addWidget(scroll, 1)
        layout.addLayout(body, 1)

        footer = QHBoxLayout()
        footer.addWidget(clear_button)
        footer.addStretch(1)
        footer.addWidget(buttons)
        layout.addLayout(footer)

        for widget in (
            self.stroke_check,
            self.shadow_check,
            self.glow_check,
            self.inner_glow_check,
            self.color_overlay_check,
            self.gradient_check,
            self.bevel_check,
        ):
            widget.toggled.connect(self._on_change)
        for slider in self._all_sliders():
            slider.valueChanged.connect(self._on_change)
        for button in self._all_colors():
            button.color_changed.connect(self._on_change)

        self._loading = False
        self._refresh_preview()

    # ------------------------------------------------------------------- UI
    def _group_title(self, text: str) -> QLabel:
        label = QLabel(text, self)
        label.setObjectName("PanelHeader")
        return label

    def _slider(self, minimum: int, maximum: int, value: int, suffix: str):
        slider = QSlider(Qt.Orientation.Horizontal, self)
        slider.setRange(minimum, maximum)
        slider.setValue(int(value))
        slider.setFixedWidth(112)
        slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        label = QLabel(f"{int(value)}{suffix}", self)
        label.setObjectName("ValueLabel")
        label.setMinimumWidth(44)

        def update(new_value: int) -> None:
            label.setText(f"{new_value}{suffix}")

        slider.valueChanged.connect(update)
        return slider, label

    def _row(self, name: str, slider: QSlider, value_label: QLabel, color_button=None) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(6)
        label = QLabel(name, self)
        label.setObjectName("MutedLabel")
        label.setMinimumWidth(74)
        row.addWidget(label)
        row.addWidget(slider)
        row.addWidget(value_label)
        row.addStretch(1)
        if color_button is not None:
            row.addWidget(color_button)
        return row

    def _color_row(self, name: str, button) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(6)
        label = QLabel(name, self)
        label.setObjectName("MutedLabel")
        label.setMinimumWidth(74)
        row.addWidget(label)
        row.addStretch(1)
        row.addWidget(button)
        return row

    def _all_sliders(self) -> tuple[QSlider, ...]:
        return (
            self.stroke_width,
            self.shadow_opacity,
            self.shadow_blur,
            self.shadow_x,
            self.shadow_y,
            self.glow_size,
            self.glow_opacity,
            self.inner_glow_size,
            self.inner_glow_opacity,
            self.color_overlay_opacity,
            self.gradient_opacity,
            self.gradient_angle,
            self.bevel_depth,
            self.bevel_soften,
            self.bevel_opacity,
        )

    def _all_colors(self):
        return (
            self.stroke_color,
            self.shadow_color,
            self.glow_color,
            self.inner_glow_color,
            self.color_overlay_color,
            self.gradient_color_a,
            self.gradient_color_b,
        )

    # --------------------------------------------------------------- estado
    def current_effects(self) -> LayerEffects:
        return LayerEffects(
            stroke=StrokeEffect(
                enabled=self.stroke_check.isChecked(),
                width=int(self.stroke_width.value()),
                color=self.stroke_color.color().name(),
            ),
            shadow=ShadowEffect(
                enabled=self.shadow_check.isChecked(),
                color=self.shadow_color.color().name(),
                opacity=int(self.shadow_opacity.value()),
                distance_x=int(self.shadow_x.value()),
                distance_y=int(self.shadow_y.value()),
                blur=int(self.shadow_blur.value()),
            ),
            glow=GlowEffect(
                enabled=self.glow_check.isChecked(),
                color=self.glow_color.color().name(),
                size=int(self.glow_size.value()),
                opacity=int(self.glow_opacity.value()),
            ),
            inner_glow=InnerGlowEffect(
                enabled=self.inner_glow_check.isChecked(),
                color=self.inner_glow_color.color().name(),
                size=int(self.inner_glow_size.value()),
                opacity=int(self.inner_glow_opacity.value()),
            ),
            color_overlay=ColorOverlayEffect(
                enabled=self.color_overlay_check.isChecked(),
                color=self.color_overlay_color.color().name(),
                opacity=int(self.color_overlay_opacity.value()),
            ),
            gradient_overlay=GradientOverlayEffect(
                enabled=self.gradient_check.isChecked(),
                color_a=self.gradient_color_a.color().name(),
                color_b=self.gradient_color_b.color().name(),
                angle=int(self.gradient_angle.value()),
                opacity=int(self.gradient_opacity.value()),
            ),
            bevel=BevelEffect(
                enabled=self.bevel_check.isChecked(),
                depth=int(self.bevel_depth.value()),
                soften=int(self.bevel_soften.value()),
                opacity=int(self.bevel_opacity.value()),
            ),
        )

    def _clear_effects(self) -> None:
        self._loading = True
        for widget in (
            self.stroke_check,
            self.shadow_check,
            self.glow_check,
            self.inner_glow_check,
            self.color_overlay_check,
            self.gradient_check,
            self.bevel_check,
        ):
            widget.setChecked(False)
        self._loading = False
        self._on_change()

    def _on_change(self, *_args) -> None:
        if self._loading:
            return
        self.document.set_layer_effects(self.layer, self.current_effects(), record=False)
        self._refresh_preview()

    def _refresh_preview(self) -> None:
        pixels = self.layer.pixels
        effects = self.layer.effects
        if effects is not None and not effects.is_empty:
            array = render_layer_effects(pixels, effects)
        else:
            array = pixels
        image = qimage_from_array(np.ascontiguousarray(array)).scaled(
            PREVIEW_WIDTH - 12,
            PREVIEW_HEIGHT - 12,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )

        pixmap = QPixmap(PREVIEW_WIDTH, PREVIEW_HEIGHT)
        pixmap.fill(QColor("#242424"))
        painter = QPainter(pixmap)
        tile = 10
        for y in range(0, PREVIEW_HEIGHT, tile):
            for x in range(0, PREVIEW_WIDTH, tile):
                if (x // tile + y // tile) % 2:
                    painter.fillRect(QRect(x, y, tile, tile), QColor("#2f2f2f"))
        left = (PREVIEW_WIDTH - image.width()) // 2
        top = (PREVIEW_HEIGHT - image.height()) // 2
        painter.drawImage(left, top, image)
        painter.setPen(QColor("#3a3a3a"))
        painter.drawRect(0, 0, PREVIEW_WIDTH - 1, PREVIEW_HEIGHT - 1)
        painter.end()
        self.preview.setPixmap(pixmap)

    # ------------------------------------------------------------- resultado
    def accept(self) -> None:
        self.document.set_layer_effects(self.layer, self.current_effects(), record=False)
        self.document.push_state_command(self._before, "Estilos de capa")
        self._before = None
        super().accept()

    def reject(self) -> None:
        if self._before is not None:
            self.document.apply_state(self._before)
            self._before = None
        super().reject()


class QWidgetContainer(QFrame):
    """Contenedor transparente para el área desplazable de controles."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.NoFrame)
