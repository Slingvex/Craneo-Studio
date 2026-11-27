"""Barra de tareas contextual flotante sobre el lienzo (Fase 8).

Muestra las 3-4 acciones más útiles según la selección, la capa activa o el tipo
de contenido, con un diseño discreto pegado a la parte inferior del lienzo.
"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QWidget


class ContextualBar(QFrame):
    """Widget flotante con acciones que cambian según el contexto."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ContextualBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setCursor(Qt.CursorShape.ArrowCursor)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 7, 10, 7)
        layout.setSpacing(6)

        self.title_label = QLabel("Contexto", self)
        self.title_label.setObjectName("ContextTitle")
        layout.addWidget(self.title_label)

        self._button_row = QHBoxLayout()
        self._button_row.setContentsMargins(0, 0, 0, 0)
        self._button_row.setSpacing(5)
        layout.addLayout(self._button_row)

        self._buttons: list[QPushButton] = []
        self._actions: list[tuple[str, str]] = []
        self.hide()

    # ------------------------------------------------------------------ API
    def action_labels(self) -> list[str]:
        return [label for label, _tip in self._actions]

    def button_for(self, label: str) -> QPushButton | None:
        for button in self._buttons:
            if button.text() == label:
                return button
        return None

    def trigger(self, label: str) -> bool:
        """Activa una acción por su texto (útil en pruebas y atajos)."""
        button = self.button_for(label)
        if button is None:
            return False
        button.click()
        return True

    def set_actions(
        self, title: str, actions: list[tuple[str, object, str]], visible: bool = True
    ) -> None:
        """Reconstruye la barra: lista de (texto, callback, tooltip)."""
        self._clear()
        self.title_label.setText(title)
        self._actions = []
        for label, callback, tip in actions:
            button = QPushButton(label, self)
            button.setObjectName("ContextAction")
            button.setToolTip(tip)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(callback)
            self._button_row.addWidget(button)
            self._buttons.append(button)
            self._actions.append((label, tip))
        self.setVisible(bool(visible and actions))
        if not self.isHidden():
            self.adjustSize()
            self.reposition()

    def _clear(self) -> None:
        for button in self._buttons:
            self._button_row.removeWidget(button)
            button.deleteLater()
        self._buttons = []
        self._actions = []

    def reposition(self) -> None:
        """Centra la barra en la parte inferior de su widget padre."""
        parent = self.parentWidget()
        if parent is None:
            return
        self.adjustSize()
        margin = 18
        x = max(margin, (parent.width() - self.width()) // 2)
        y = max(margin, parent.height() - self.height() - margin)
        self.move(x, y)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.reposition()
