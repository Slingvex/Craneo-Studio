"""Panel de capas de Craneo Studio."""

from __future__ import annotations

import numpy as np
from PyQt6.QtCore import QPointF, QRect, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSlider,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from core.blending import BLEND_LABELS, BLEND_MODES
from core.document import Document, Layer

THUMB_SIZE = 34
MASK_THUMB_SIZE = 26


def mask_thumbnail_pixmap(layer: Layer, size: int = MASK_THUMB_SIZE) -> QPixmap:
    """Miniatura en blanco y negro de la máscara de capa."""
    scale = 2
    side = size * scale
    pixmap = QPixmap(side, side)
    pixmap.fill(QColor("#1a1a1a"))
    if layer.mask is not None:
        mask = layer.mask
        height, width = mask.shape[:2]
        if width > 0 and height > 0:
            from PIL import Image as PILImage

            from ui.canvas_view import pil_to_qimage  # import local: evita ciclos

            step = max(1, int(max(width, height) / max(side, 1)))
            sampled = np.ascontiguousarray(mask[::step, ::step])
            grey = PILImage.fromarray(sampled, "L").convert("RGBA")
            image = pil_to_qimage(grey)
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            painter.drawImage(QRect(0, 0, side, side), image)
            painter.end()
    pixmap.setDevicePixelRatio(2.0)
    return pixmap


def thumbnail_pixmap(layer: Layer, size: int = THUMB_SIZE) -> QPixmap:
    """Miniatura de la capa con fondo de transparencia (dibujo en 2x para HiDPI)."""
    scale = 2
    side = size * scale
    pixmap = QPixmap(side, side)
    pixmap.fill(QColor("#2a2a2a"))
    painter = QPainter(pixmap)
    tile = 12
    for y in range(0, side, tile):
        for x in range(0, side, tile):
            if (x // tile + y // tile) % 2:
                painter.fillRect(x, y, tile, tile, QColor("#3a3a3a"))
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    source = layer.image.copy()
    source.thumbnail((side, side))
    from ui.canvas_view import pil_to_qimage  # import local: evita ciclo de módulos

    painter.drawImage(
        (side - source.width) // 2,
        (side - source.height) // 2,
        pil_to_qimage(source),
    )
    painter.end()
    pixmap.setDevicePixelRatio(2.0)
    return pixmap


def eye_icon(visible: bool) -> QIcon:
    pixmap = QPixmap(40, 40)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.scale(2.0, 2.0)
    color = QColor("#d6d6d6") if visible else QColor("#6a6a6a")
    pen = QPen(color, 1.4)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    path = QPainterPath()
    path.moveTo(3.0, 10.0)
    path.cubicTo(6.5, 5.0, 13.5, 5.0, 17.0, 10.0)
    path.cubicTo(13.5, 15.0, 6.5, 15.0, 3.0, 10.0)
    painter.drawPath(path)
    painter.setBrush(color)
    painter.drawEllipse(QPointF(10.0, 10.0), 1.7, 1.7)
    if not visible:
        painter.setPen(QPen(QColor("#e05c5c"), 1.6))
        painter.drawLine(QPointF(4.0, 16.0), QPointF(16.0, 4.0))
    painter.end()
    pixmap.setDevicePixelRatio(2.0)
    return QIcon(pixmap)


class ElidedLabel(QLabel):
    def __init__(self, text: str, parent=None) -> None:
        super().__init__(parent)
        self._full_text = text
        self.setToolTip(text)
        self.setText(text)

    def resizeEvent(self, event) -> None:  # noqa: N802
        metrics = self.fontMetrics()
        self.setText(
            metrics.elidedText(self._full_text, Qt.TextElideMode.ElideRight, max(self.width(), 10))
        )
        super().resizeEvent(event)


class MaskThumb(QLabel):
    """Miniatura de la máscara de capa; un clic alterna qué se edita."""

    clicked = pyqtSignal()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
            event.accept()
            return
        super().mousePressEvent(event)


class LayerRow(QWidget):
    """Fila de capa: ojo, miniatura, máscara y nombre."""

    clicked = pyqtSignal()
    shift_clicked = pyqtSignal()
    visibility_clicked = pyqtSignal()
    mask_clicked = pyqtSignal()

    def __init__(self, layer: Layer, parent=None) -> None:
        super().__init__(parent)
        self.layer = layer
        self._selected = False

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 5, 8, 5)
        layout.setSpacing(8)

        self.clip_badge = QLabel("↳", self)
        self.clip_badge.setObjectName("ClipBadge")
        self.clip_badge.setFixedWidth(12)
        self.clip_badge.setToolTip("Capa recortada a la silueta de la capa base")
        layout.addWidget(self.clip_badge)

        self.eye_button = QToolButton(self)
        self.eye_button.setObjectName("EyeButton")
        self.eye_button.setFixedSize(24, 24)
        self.eye_button.setIconSize(QSize(20, 20))
        self.eye_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.eye_button.setToolTip("Mostrar u ocultar capa")
        self.eye_button.clicked.connect(self.visibility_clicked)
        layout.addWidget(self.eye_button)

        self.thumb = QLabel(self)
        self.thumb.setFixedSize(THUMB_SIZE, THUMB_SIZE)
        self.thumb.setPixmap(thumbnail_pixmap(layer))
        layout.addWidget(self.thumb)

        self.mask_thumb = MaskThumb(self)
        self.mask_thumb.setFixedSize(MASK_THUMB_SIZE, MASK_THUMB_SIZE)
        self.mask_thumb.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mask_thumb.setToolTip("Máscara de capa · clic para editar imagen o máscara")
        self.mask_thumb.clicked.connect(self.mask_clicked)
        layout.addWidget(self.mask_thumb)

        self.name_label = ElidedLabel(layer.name, self)
        self.name_label.setObjectName("LayerName")
        layout.addWidget(self.name_label, 1)

        self.fx_badge = QLabel("fx", self)
        self.fx_badge.setObjectName("FxBadge")
        self.fx_badge.setToolTip("Esta capa tiene estilos (fx)")
        layout.addWidget(self.fx_badge)

        self.refresh()

    def set_selected(self, selected: bool) -> None:
        if self._selected != selected:
            self._selected = selected
            self.update()

    def refresh(self) -> None:
        self.clip_badge.setVisible(bool(getattr(self.layer, "clipped", False)))
        self.eye_button.setIcon(eye_icon(self.layer.visible))
        self.name_label.setStyleSheet(
            "color: %s;" % ("#e8e8e8" if self.layer.visible else "#8a8a8a")
        )
        self.name_label.setText(self.layer.name)
        effects = self.layer.effects
        active = effects is not None and not effects.is_empty
        self.fx_badge.setVisible(active)
        self.fx_badge.setToolTip(", ".join(effects.labels()) if active else "")
        self.refresh_mask()

    def refresh_mask(self) -> None:
        has_mask = self.layer.mask is not None
        self.mask_thumb.setVisible(has_mask)
        if not has_mask:
            return
        self.mask_thumb.setPixmap(mask_thumbnail_pixmap(self.layer))
        editing = bool(self.layer.editing_mask)
        self.mask_thumb.setStyleSheet(
            "border: 2px solid #4d8bd0;" if editing else "border: 1px solid #454545;"
        )
        self.mask_thumb.setToolTip(
            "Editando la máscara · clic para volver a la imagen"
            if editing
            else "Editando la imagen · clic para editar la máscara"
        )

    def refresh_thumbnail(self) -> None:
        self.thumb.setPixmap(thumbnail_pixmap(self.layer))
        self.refresh_mask()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and (
            event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        ):
            self.shift_clicked.emit()
            event.accept()
            return
        self.clicked.emit()
        super().mousePressEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), QColor("#242424"))
        if self._selected:
            painter.setPen(QPen(QColor("#4d8bd0"), 1.0))
            painter.setBrush(QColor("#31465c"))
            painter.drawRoundedRect(self.rect().adjusted(2, 2, -2, -2), 5, 5)
        painter.end()
        super().paintEvent(event)


class LayersPanel(QFrame):
    """Pila de capas: orden, visibilidad, fusión, opacidad y estilos."""

    effects_requested = pyqtSignal(object)
    new_layer_requested = pyqtSignal()
    duplicate_requested = pyqtSignal()
    flip_requested = pyqtSignal(bool)
    background_requested = pyqtSignal()
    mask_requested = pyqtSignal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("LayersPanel")
        self.setFixedWidth(286)

        self._document: Document | None = None
        self._rows: list[LayerRow] = []
        self._syncing = False

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 12, 10, 12)
        root.setSpacing(10)

        header = QLabel("CAPAS", self)
        header.setObjectName("PanelHeader")
        root.addWidget(header)

        self.list = QListWidget(self)
        self.list.setObjectName("LayerList")
        self.list.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.list.setUniformItemSizes(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.currentItemChanged.connect(self._on_current_item_changed)
        root.addWidget(self.list, 1)

        quick = QHBoxLayout()
        quick.setSpacing(6)
        self.background_button = QPushButton("Quitar fondo", self)
        self.background_button.setObjectName("OptionButton")
        self.background_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.background_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.background_button.setToolTip(
            "Recorta el fondo de la capa activa dejando transparencia"
        )
        self.background_button.clicked.connect(
            lambda: self.background_requested.emit()
        )
        self.duplicate_button = self._icon_button("⧉", "Duplicar capa (Ctrl+J)")
        self.flip_h_button = self._icon_button("⇋", "Voltear horizontal")
        self.flip_v_button = self._icon_button("⇅", "Voltear vertical")
        self.duplicate_button.clicked.connect(self.duplicate_requested)
        self.flip_h_button.clicked.connect(lambda: self.flip_requested.emit(True))
        self.flip_v_button.clicked.connect(lambda: self.flip_requested.emit(False))
        quick.addWidget(self.background_button, 1)
        quick.addWidget(self.duplicate_button)
        quick.addWidget(self.flip_h_button)
        quick.addWidget(self.flip_v_button)
        root.addLayout(quick)

        self.mask_button = QPushButton("Añadir Máscara", self)
        self.mask_button.setObjectName("OptionButton")
        self.mask_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.mask_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mask_button.setToolTip(
            "Máscara no destructiva: pinta en negro para ocultar y en blanco para revelar"
        )
        self.mask_button.clicked.connect(self.mask_requested)
        root.addWidget(self.mask_button)

        self.new_layer_button = QPushButton("＋  Nueva capa vacía", self)
        self.new_layer_button.setObjectName("OptionButton")
        self.new_layer_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.new_layer_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.new_layer_button.setToolTip(
            "Crea una capa ráster transparente del tamaño completo del lienzo"
        )
        self.new_layer_button.clicked.connect(self.new_layer_requested)
        root.addWidget(self.new_layer_button)

        controls = QHBoxLayout()
        controls.setSpacing(6)
        self.up_button = self._icon_button("▲", "Subir capa")
        self.down_button = self._icon_button("▼", "Bajar capa")
        self.delete_button = self._icon_button("✕", "Eliminar capa")
        self.delete_button.setObjectName("DangerButton")
        self.up_button.clicked.connect(self._move_up)
        self.down_button.clicked.connect(self._move_down)
        self.delete_button.clicked.connect(self._delete_layer)
        controls.addStretch(1)
        controls.addWidget(self.up_button)
        controls.addWidget(self.down_button)
        controls.addWidget(self.delete_button)
        root.addLayout(controls)

        blend_header = QHBoxLayout()
        blend_header.setSpacing(6)
        blend_label = QLabel("Fusión", self)
        blend_label.setObjectName("MutedLabel")
        self.blend_combo = QComboBox(self)
        self.blend_combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.blend_combo.setToolTip("Modo de fusión de la capa activa")
        for key, label in BLEND_MODES:
            self.blend_combo.addItem(label, key)
        self.blend_combo.currentIndexChanged.connect(self._on_blend_changed)
        blend_header.addWidget(blend_label)
        blend_header.addWidget(self.blend_combo, 1)
        root.addLayout(blend_header)

        opacity_header = QHBoxLayout()
        opacity_header.setSpacing(6)
        opacity_label = QLabel("Opacidad", self)
        opacity_label.setObjectName("MutedLabel")
        self.opacity_value = QLabel("100%", self)
        self.opacity_value.setObjectName("MutedLabel")
        self.opacity_value.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.fx_button = QToolButton(self)
        self.fx_button.setText("fx")
        self.fx_button.setObjectName("FxButton")
        self.fx_button.setFixedSize(28, 22)
        self.fx_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.fx_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fx_button.setToolTip("Estilos de capa: contorno, sombra y resplandor")
        self.fx_button.clicked.connect(self._open_effects)
        opacity_header.addWidget(opacity_label)
        opacity_header.addStretch(1)
        opacity_header.addWidget(self.fx_button)
        opacity_header.addWidget(self.opacity_value)
        root.addLayout(opacity_header)

        self.opacity_slider = QSlider(Qt.Orientation.Horizontal, self)
        self.opacity_slider.setRange(0, 100)
        self.opacity_slider.setValue(100)
        self.opacity_slider.valueChanged.connect(self._on_opacity_changed)
        self.opacity_slider.sliderPressed.connect(self._on_opacity_pressed)
        self.opacity_slider.sliderReleased.connect(self._on_opacity_released)
        root.addWidget(self.opacity_slider)

        hint = QLabel(
            "V · mover / escalar   T · texto   U · formas   fx · estilos   "
            "J · corrector",
            self,
        )
        hint.setObjectName("HintLabel")
        hint.setWordWrap(True)
        root.addWidget(hint)

        self._refresh_controls()

    def _icon_button(self, text: str, tooltip: str) -> QToolButton:
        button = QToolButton(self)
        button.setText(text)
        button.setToolTip(tooltip)
        button.setFixedSize(34, 28)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        return button

    # ---------------------------------------------------------------- documento
    def set_document(self, document: Document) -> None:
        if self._document is not None:
            try:
                self._document.layers_changed.disconnect(self._rebuild)
                self._document.active_layer_changed.disconnect(self._on_active_changed)
                self._document.layer_changed.disconnect(self._on_layer_changed)
                self._document.layer_pixels_changed.disconnect(self._on_layer_pixels_changed)
                self._document.mask_changed.disconnect(self._on_mask_changed)
            except TypeError:  # ya estaba desconectado
                pass
        self._document = document
        document.layers_changed.connect(self._rebuild)
        document.active_layer_changed.connect(self._on_active_changed)
        document.layer_changed.connect(self._on_layer_changed)
        document.layer_pixels_changed.connect(self._on_layer_pixels_changed)
        document.mask_changed.connect(self._on_mask_changed)
        self._rebuild()

    # -------------------------------------------------------------------- UI
    def _rebuild(self) -> None:
        self._syncing = True
        self.list.clear()
        self._rows.clear()
        if self._document is not None:
            for layer in reversed(self._document.layers):
                item = QListWidgetItem()
                item.setSizeHint(QSize(0, 52))
                item.setData(Qt.ItemDataRole.UserRole, layer)
                row = LayerRow(layer, self.list)
                row.clicked.connect(lambda l=layer: self._select_layer(l))
                row.shift_clicked.connect(lambda l=layer: self._toggle_selection(l))
                row.visibility_clicked.connect(lambda l=layer: self._toggle_visibility(l))
                row.mask_clicked.connect(lambda l=layer: self._toggle_mask(l))
                self.list.addItem(item)
                self.list.setItemWidget(item, row)
                self._rows.append(row)
        self._syncing = False
        self._sync_selection()
        self._refresh_controls()

    def _sync_selection(self) -> None:
        active = self._document.active_layer if self._document else None
        selected = set(
            id(layer) for layer in (self._document.layer_selection if self._document else [])
        )
        self._syncing = True
        current_row = -1
        for index in range(self.list.count()):
            item = self.list.item(index)
            row = self.list.itemWidget(item)
            layer = item.data(Qt.ItemDataRole.UserRole)
            is_active = layer is active
            if isinstance(row, LayerRow):
                row.set_selected(is_active or id(layer) in selected)
            if is_active:
                current_row = index
        self.list.setCurrentRow(current_row)
        self._syncing = False

    def _refresh_controls(self) -> None:
        active = self._document.active_layer if self._document else None
        index = self._document.layer_index(active) if self._document else -1
        enabled = active is not None
        self.opacity_slider.setEnabled(enabled)
        self.up_button.setEnabled(enabled and index < len(self._document.layers) - 1)
        self.down_button.setEnabled(enabled and index > 0)
        self.delete_button.setEnabled(enabled)
        self.background_button.setEnabled(enabled)
        self.mask_button.setEnabled(enabled and active is not None and active.mask is None)
        self.mask_button.setText(
            "Añadir Máscara" if active is None or active.mask is None else "Máscara activa"
        )
        self.duplicate_button.setEnabled(enabled)
        self.flip_h_button.setEnabled(enabled)
        self.flip_v_button.setEnabled(enabled)
        self.opacity_slider.blockSignals(True)
        self.opacity_slider.setValue(int(round((active.opacity if active else 1.0) * 100)))
        self.opacity_slider.blockSignals(False)
        self.opacity_value.setText(f"{self.opacity_slider.value()}%")
        self.blend_combo.setEnabled(enabled)
        self.blend_combo.blockSignals(True)
        index = self.blend_combo.findData(active.blend_mode if active else "normal")
        self.blend_combo.setCurrentIndex(max(0, index))
        self.blend_combo.blockSignals(False)
        effects = active.effects if active is not None else None
        has_effects = effects is not None and not effects.is_empty
        self.fx_button.setProperty("active", has_effects)
        self.fx_button.style().unpolish(self.fx_button)
        self.fx_button.style().polish(self.fx_button)
        self.fx_button.setEnabled(enabled)

    def refresh_controls(self) -> None:
        """Sincroniza controles (fusión, opacidad, fx) con la capa activa."""
        self._refresh_controls()

    def _row_for(self, layer: Layer) -> LayerRow | None:
        for row in self._rows:
            if row.layer is layer:
                return row
        return None

    # ------------------------------------------------------------------ señales
    def _on_current_item_changed(self, current: QListWidgetItem | None, _previous) -> None:
        if self._syncing or current is None or self._document is None:
            return
        layer = current.data(Qt.ItemDataRole.UserRole)
        if layer is not None:
            self._document.set_active_layer(layer)

    def _on_active_changed(self, _layer) -> None:
        self._sync_selection()
        self._refresh_controls()

    def _on_layer_changed(self, layer: Layer) -> None:
        row = self._row_for(layer)
        if row is not None:
            row.refresh()
        self._refresh_controls()

    def _on_layer_pixels_changed(self, layer: Layer) -> None:
        row = self._row_for(layer)
        if row is not None:
            row.refresh_thumbnail()

    def _on_mask_changed(self, layer: Layer) -> None:
        row = self._row_for(layer)
        if row is not None:
            row.refresh_mask()
        self._refresh_controls()

    def _toggle_mask(self, layer: Layer) -> None:
        """Alterna entre editar la imagen o la máscara de la capa."""
        if self._document is None or layer.mask is None:
            return
        self._document.set_active_layer(layer)
        self._document.toggle_mask_edit(layer)
        row = self._row_for(layer)
        if row is not None:
            row.refresh_mask()

    def _select_layer(self, layer: Layer) -> None:
        if self._document is not None:
            self._document.set_active_layer(layer)
            self._document.clear_layer_selection()

    def _toggle_selection(self, layer: Layer) -> None:
        """Shift + clic: añade o quita la capa de la multiselección."""
        if self._document is not None:
            self._document.toggle_layer_selection(layer)

    def _toggle_visibility(self, layer: Layer) -> None:
        if self._document is not None:
            self._document.set_layer_visible(layer, not layer.visible)

    def _move_up(self) -> None:
        if self._document and self._document.active_layer:
            self._document.move_layer(self._document.active_layer, 1)

    def _move_down(self) -> None:
        if self._document and self._document.active_layer:
            self._document.move_layer(self._document.active_layer, -1)

    def _delete_layer(self) -> None:
        if self._document and self._document.active_layer:
            self._document.remove_layer(self._document.active_layer)

    def _on_blend_changed(self, _index: int) -> None:
        if self._syncing or self._document is None:
            return
        layer = self._document.active_layer
        if layer is None:
            return
        mode = self.blend_combo.currentData()
        if mode and mode != layer.blend_mode:
            self._document.set_blend_mode(layer, str(mode))

    def _open_effects(self) -> None:
        if self._document is None:
            return
        layer = self._document.active_layer
        if layer is not None:
            self.effects_requested.emit(layer)

    def _on_opacity_changed(self, value: int) -> None:
        self.opacity_value.setText(f"{value}%")
        if self._document and self._document.active_layer:
            self._document.set_layer_opacity(
                self._document.active_layer, value / 100.0, record=False
            )

    def _on_opacity_pressed(self) -> None:
        if self._document:
            self._document.begin_meta()

    def _on_opacity_released(self) -> None:
        if self._document:
            self._document.commit_meta("Opacidad")
