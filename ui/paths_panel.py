"""Panel Trazados: lista de capas vectoriales y acciones no destructivas."""

from __future__ import annotations

from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from core.document import Document
from core.vector import VectorLayer, component_from_path, selection_from_path


class PathThumb(QWidget):
    """Miniatura del trazado dibujada con QPainter (vetorial, sin ráster)."""

    def __init__(self, layer: VectorLayer, size: int = 30, parent=None) -> None:
        super().__init__(parent)
        self.layer = layer
        self._size = size
        self.setFixedSize(size, size)
        self.setToolTip(f"{len(layer.components)} trazado(s)")

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), QColor("#1a1a1a"))
        bounds = self.layer.path().boundingRect()
        if bounds.isEmpty():
            painter.end()
            return
        margin = 3.0
        scale = min(
            (self._size - margin * 2) / max(bounds.width(), 1.0),
            (self._size - margin * 2) / max(bounds.height(), 1.0),
        )
        painter.translate(margin, margin)
        painter.scale(scale, scale)
        painter.translate(-bounds.left(), -bounds.top())
        painter.setPen(QPen(QColor("#8fc4f0"), 1.6 / max(scale, 0.05)))
        painter.setBrush(QColor(143, 196, 240, 60))
        painter.drawPath(self.layer.path())
        painter.end()


class PathRow(QWidget):
    """Fila del panel: miniatura, nombre y número de componentes."""

    clicked = pyqtSignal()

    def __init__(self, layer: VectorLayer, parent=None) -> None:
        super().__init__(parent)
        self.layer = layer
        self._selected = False
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 5, 8, 5)
        layout.setSpacing(8)
        layout.addWidget(PathThumb(layer))

        texts = QVBoxLayout()
        texts.setSpacing(0)
        name = QLabel(layer.name, self)
        name.setObjectName("LayerName")
        detail = QLabel(
            f"{len(layer.components)} componente(s) · {layer.element_count} ancla(s)",
            self,
        )
        detail.setObjectName("HintLabel")
        texts.addWidget(name)
        texts.addWidget(detail)
        layout.addLayout(texts, 1)

    def set_selected(self, selected: bool) -> None:
        if self._selected != selected:
            self._selected = selected
            self.update()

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

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self.clicked.emit()
        super().mousePressEvent(event)


class PathsPanel(QFrame):
    """Pestaña Trazados: lista, duplicar, combinar y conversiones."""

    message = pyqtSignal(str)
    changed = pyqtSignal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("LayersPanel")
        self._document: Document | None = None
        self._rows: list[PathRow] = []
        self._syncing = False

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 12, 10, 12)
        root.setSpacing(10)

        header = QLabel("TRAZADOS", self)
        header.setObjectName("PanelHeader")
        root.addWidget(header)

        self.list = QListWidget(self)
        self.list.setObjectName("LayerList")
        self.list.setUniformItemSizes(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.currentItemChanged.connect(self._on_current_changed)
        root.addWidget(self.list, 1)

        row = QHBoxLayout()
        row.setSpacing(6)
        self.duplicate_button = self._icon_button("⧉", "Duplicar el trazado seleccionado")
        self.combine_button = self._icon_button("⊕", "Combinar componentes en un trazado")
        self.delete_button = self._icon_button("✕", "Eliminar el trazado")
        self.duplicate_button.clicked.connect(self.duplicate_path)
        self.combine_button.clicked.connect(self.combine_path)
        self.delete_button.clicked.connect(self.delete_path)
        row.addStretch(1)
        row.addWidget(self.duplicate_button)
        row.addWidget(self.combine_button)
        row.addWidget(self.delete_button)
        root.addLayout(row)

        self.to_selection_button = QPushButton("Trazado → Selección", self)
        self.to_selection_button.setObjectName("OptionButton")
        self.to_selection_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.to_selection_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.to_selection_button.setToolTip(
            "Convierte el trazado vectorial activo en una selección de píxeles"
        )
        self.to_selection_button.clicked.connect(self.path_to_selection)
        root.addWidget(self.to_selection_button)

        self.from_selection_button = QPushButton("Selección → Trazado", self)
        self.from_selection_button.setObjectName("OptionButton")
        self.from_selection_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.from_selection_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.from_selection_button.setToolTip(
            "Crea un trazado vectorial a partir de la selección activa"
        )
        self.from_selection_button.clicked.connect(self.selection_to_path)
        root.addWidget(self.from_selection_button)

        hint = QLabel(
            "P · pluma   A · selección directa   U · formas   "
            "los trazados se guardan en .craneo",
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

    # ------------------------------------------------------------------ modelo
    def set_document(self, document: Document) -> None:
        if self._document is not None:
            for signal, slot in (
                (self._document.layers_changed, self._rebuild),
                (self._document.active_layer_changed, self._on_active_changed),
                (self._document.layer_changed, self._on_layer_changed),
                (self._document.selection_changed, self._refresh_controls),
            ):
                try:
                    signal.disconnect(slot)
                except TypeError:
                    pass
        self._document = document
        document.layers_changed.connect(self._rebuild)
        document.active_layer_changed.connect(self._on_active_changed)
        document.layer_changed.connect(self._on_layer_changed)
        document.selection_changed.connect(self._refresh_controls)
        self._rebuild()

    def vector_layers(self) -> list[VectorLayer]:
        if self._document is None:
            return []
        return [layer for layer in self._document.layers if isinstance(layer, VectorLayer)]

    def active_path(self) -> VectorLayer | None:
        layer = self._document.active_layer if self._document else None
        if isinstance(layer, VectorLayer):
            return layer
        return None

    def _rebuild(self) -> None:
        self._syncing = True
        self.list.clear()
        self._rows.clear()
        for layer in reversed(self.vector_layers()):
            item = QListWidgetItem()
            item.setSizeHint(QSize(0, 46))
            item.setData(Qt.ItemDataRole.UserRole, layer)
            row = PathRow(layer, self.list)
            row.clicked.connect(lambda l=layer: self._select(l))
            self.list.addItem(item)
            self.list.setItemWidget(item, row)
            self._rows.append(row)
        self._syncing = False
        self._sync_selection()
        self._refresh_controls()

    def _sync_selection(self) -> None:
        active = self.active_path()
        self._syncing = True
        current = -1
        for index in range(self.list.count()):
            item = self.list.item(index)
            row = self.list.itemWidget(item)
            layer = item.data(Qt.ItemDataRole.UserRole)
            if isinstance(row, PathRow):
                row.set_selected(layer is active)
            if layer is active:
                current = index
        self.list.setCurrentRow(current)
        self._syncing = False

    def _refresh_controls(self) -> None:
        has_path = self.active_path() is not None
        has_selection = bool(
            self._document is not None and self._document.selection is not None
        )
        self.duplicate_button.setEnabled(has_path)
        self.combine_button.setEnabled(has_path)
        self.delete_button.setEnabled(has_path)
        self.to_selection_button.setEnabled(has_path)
        self.from_selection_button.setEnabled(has_selection)

    # ----------------------------------------------------------------- acciones
    def _select(self, layer: VectorLayer) -> None:
        if self._document is not None:
            self._document.set_active_layer(layer)

    def _on_current_changed(self, current, _previous) -> None:
        if self._syncing or current is None or self._document is None:
            return
        layer = current.data(Qt.ItemDataRole.UserRole)
        if layer is not None:
            self._document.set_active_layer(layer)

    def _on_active_changed(self, _layer) -> None:
        self._sync_selection()
        self._refresh_controls()

    def _on_layer_changed(self, _layer) -> None:
        self._refresh_controls()

    def duplicate_path(self) -> VectorLayer | None:
        layer = self.active_path()
        if self._document is None or layer is None:
            self.message.emit("Selecciona un trazado para duplicarlo")
            return None
        copy = self._document.duplicate_layer(layer)
        if copy is not None:
            self.message.emit(f"Trazado duplicado: {copy.name}")
            self.changed.emit()
        return copy

    def combine_path(self) -> int:
        layer = self.active_path()
        if self._document is None or layer is None:
            self.message.emit("Selecciona un trazado para combinar")
            return 0
        count = self._document.combine_vector_components(layer)
        self.message.emit(f"Componentes combinados en {count} trazado(s)")
        self._rebuild()
        self.changed.emit()
        return count

    def delete_path(self) -> None:
        layer = self.active_path()
        if self._document is None or layer is None:
            return
        self._document.remove_layer(layer)
        self.message.emit("Trazado eliminado")

    def path_to_selection(self) -> bool:
        layer = self.active_path()
        if self._document is None or layer is None:
            self.message.emit("Selecciona un trazado vectorial")
            return False
        selection = selection_from_path(
            self._document.width, self._document.height, layer.path()
        )
        if selection is None:
            self.message.emit("El trazado está vacío")
            return False
        self._document.set_selection(selection)
        self.message.emit("Trazado convertido en selección")
        self._refresh_controls()
        return True

    def selection_to_path(self) -> VectorLayer | None:
        document = self._document
        selection = document.selection if document is not None else None
        if document is None or selection is None:
            self.message.emit("Crea una selección antes de convertirla en trazado")
            return None
        path = selection.to_path()
        components = component_from_path(
            path,
            fill="#4d8bd0",
            stroke=None,
            stroke_width=0.0,
            name="Selección",
        )
        if not components:
            self.message.emit("La selección no se pudo convertir en trazado")
            return None
        layer = document.add_vector_layer("Trazado de selección", components)
        self.message.emit(
            f"Selección convertida en trazado · {len(components)} componente(s)"
        )
        self._rebuild()
        self.changed.emit()
        return layer
