"""Panel de Historia visual: navega por los estados del `UndoStack` (Fase 8)."""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)


class HistoryPanel(QFrame):
    """Lista de pasos del historial con salto directo a cualquier estado."""

    message = pyqtSignal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("HistoryPanel")
        self._document = None
        self._syncing = False

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 12, 10, 12)
        root.setSpacing(10)

        header = QLabel("HISTORIA", self)
        header.setObjectName("PanelHeader")
        root.addWidget(header)

        self.list = QListWidget(self)
        self.list.setObjectName("HistoryList")
        self.list.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.list.setUniformItemSizes(True)
        self.list.currentRowChanged.connect(self._on_row_changed)
        root.addWidget(self.list, 1)

        controls = QHBoxLayout()
        controls.setSpacing(6)
        self.undo_button = QPushButton("Deshacer", self)
        self.undo_button.setObjectName("OptionButton")
        self.undo_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.undo_button.clicked.connect(self._undo)
        self.redo_button = QPushButton("Rehacer", self)
        self.redo_button.setObjectName("OptionButton")
        self.redo_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.redo_button.clicked.connect(self._redo)
        controls.addWidget(self.undo_button)
        controls.addWidget(self.redo_button)
        root.addLayout(controls)

        hint = QLabel(
            "Haz clic en un estado para volver a él; los pasos posteriores quedan "
            "disponibles para rehacer.",
            self,
        )
        hint.setObjectName("HintLabel")
        hint.setWordWrap(True)
        root.addWidget(hint)

        self.refresh()

    # ------------------------------------------------------------- documento
    def set_document(self, document) -> None:
        if self._document is not None:
            try:
                self._document.history.changed.disconnect(self.refresh)
            except TypeError:  # ya estaba desconectado
                pass
        self._document = document
        if document is not None:
            document.history.changed.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        self._syncing = True
        self.list.clear()
        if self._document is None:
            self._syncing = False
            return
        history = self._document.history
        initial = QListWidgetItem("Documento abierto")
        initial.setData(Qt.ItemDataRole.UserRole, 0)
        self.list.addItem(initial)
        position = history.position
        for index, label in enumerate(history.entries(), start=1):
            item = QListWidgetItem(f"{index}. {label}")
            item.setData(Qt.ItemDataRole.UserRole, index)
            if index > position:
                # Pasos futuros: se pueden recuperar con un clic (rehacer).
                item.setForeground(Qt.GlobalColor.darkGray)
                item.setToolTip("Paso deshecho: haz clic para rehacerlo")
            self.list.addItem(item)
        self.list.setCurrentRow(history.position)
        self.undo_button.setEnabled(history.can_undo)
        self.redo_button.setEnabled(history.can_redo)
        self._syncing = False

    # --------------------------------------------------------------- eventos
    def _on_row_changed(self, row: int) -> None:
        if self._syncing or self._document is None or row < 0:
            return
        item = self.list.item(row)
        if item is None:
            return
        target = int(item.data(Qt.ItemDataRole.UserRole) or 0)
        if target == self._document.history.position:
            return
        self._document.history.jump_to(target)
        self.message.emit(f"Historial: estado {target} de {len(self._document.history)}")

    def _undo(self) -> None:
        if self._document is not None:
            self._document.history.undo()

    def _redo(self) -> None:
        if self._document is not None:
            self._document.history.redo()
