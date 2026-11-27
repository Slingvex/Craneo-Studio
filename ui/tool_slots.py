"""Ranuras de herramientas agrupadas al estilo Photoshop (Fase 8).

Cada grupo lógico de la barra izquierda contiene una o varias *slots*: botones
que muestran la herramienta activa de su familia y despliegan las variantes con
clic sostenido, clic derecho o Shift + tecla.
"""

from __future__ import annotations

from dataclasses import dataclass

from PyQt6.QtCore import QPoint, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QPainter, QPainterPath
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMenu, QVBoxLayout

from ui.canvas_view import Tool


@dataclass(frozen=True)
class ToolSlot:
    """Familia de herramientas que comparten una ranura en la barra."""

    title: str
    tools: tuple[Tool, ...]


@dataclass(frozen=True)
class ToolGroup:
    """Bloque visual de la barra lateral con sus ranuras."""

    title: str
    slots: tuple[ToolSlot, ...]


#: Los seis grupos lógicos de Photoshop, en orden.
TOOL_GROUPS: tuple[ToolGroup, ...] = (
    ToolGroup(
        "Mover y selección",
        (
            ToolSlot("Mover", (Tool.MOVE,)),
            ToolSlot(
                "Selección",
                (
                    Tool.SELECT_RECT,
                    Tool.SELECT_ELLIPSE,
                    Tool.SELECT_LASSO,
                    Tool.SELECT_MAGNETIC,
                    Tool.SELECT_POLYGON,
                    Tool.SELECT_WAND,
                ),
            ),
        ),
    ),
    ToolGroup(
        "Recorte y medición",
        (
            ToolSlot("Recorte", (Tool.CROP,)),
            ToolSlot("Gotero", (Tool.EYEDROPPER,)),
        ),
    ),
    ToolGroup(
        "Retoque",
        (
            ToolSlot(
                "Retoque",
                (Tool.HEAL, Tool.PATCH, Tool.CLONE, Tool.BLUR, Tool.DODGE, Tool.SPONGE),
            ),
        ),
    ),
    ToolGroup(
        "Pintura",
        (ToolSlot("Pintura", (Tool.BRUSH, Tool.ERASER, Tool.GRADIENT, Tool.BUCKET)),),
    ),
    ToolGroup(
        "Vector y texto",
        (ToolSlot("Vector", (Tool.PEN, Tool.PATH_SELECT, Tool.SHAPE, Tool.TEXT)),),
    ),
    ToolGroup(
        "Navegación",
        (ToolSlot("Navegar", (Tool.HAND, Tool.ZOOM)),),
    ),
)

def slot_for(tool: Tool) -> ToolSlot | None:
    """Slot al que pertenece una herramienta."""
    for group in TOOL_GROUPS:
        for slot in group.slots:
            if tool in slot.tools:
                return slot
    return None


class ToolSlotButton(QFrame):
    """Botón de ranura: icono/nombre/atajo de la variante activa y flecha."""

    chosen = pyqtSignal(object)
    HOLD_MS = 320

    def __init__(self, entries: list[tuple[Tool, QIcon, str, str]], parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("ToolButton")
        self.setFixedSize(66, 46)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setProperty("checked", False)
        self.entries = list(entries)
        self.tools = [entry[0] for entry in self.entries]
        self._current = self.tools[0]
        self._hold = QTimer(self)
        self._hold.setSingleShot(True)
        self._hold.setInterval(self.HOLD_MS)
        self._hold.timeout.connect(self._open_menu)
        self._menu_open = False

        layout = QHBoxLayout(self)
        layout.setContentsMargins(7, 4, 10, 4)
        layout.setSpacing(6)

        self.icon_label = QLabel(self)
        self.icon_label.setFixedSize(22, 22)
        self.icon_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(self.icon_label)

        texts = QVBoxLayout()
        texts.setContentsMargins(0, 0, 0, 0)
        texts.setSpacing(0)
        self.name_label = QLabel(self)
        self.name_label.setObjectName("ToolName")
        self.name_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.key_label = QLabel(self)
        self.key_label.setObjectName("ToolKey")
        self.key_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        texts.addWidget(self.name_label)
        texts.addWidget(self.key_label)
        layout.addLayout(texts)

        self.set_tool(self._current)
        labels = " / ".join(entry[2] for entry in self.entries)
        self.setToolTip(
            f"{labels}\nMantén pulsado o clic derecho para ver las variantes"
            if len(self.entries) > 1
            else labels
        )

    # ----------------------------------------------------------- presentación
    @property
    def current_tool(self) -> Tool:
        return self._current

    def _entry(self, tool: Tool):
        for entry in self.entries:
            if entry[0] is tool:
                return entry
        return self.entries[0]

    def set_tool(self, tool: Tool) -> None:
        if tool not in self.tools:
            return
        self._current = tool
        _tool, icon, label, key = self._entry(tool)
        self.icon_label.setPixmap(icon.pixmap(22, 22))
        self.name_label.setText(label)
        self.key_label.setText(key)

    def set_checked(self, checked: bool) -> None:
        if bool(self.property("checked")) == checked:
            return
        self.setProperty("checked", checked)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        if len(self.entries) < 2:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#9fb6cc"))
        path = QPainterPath()
        path.moveTo(self.width() - 9.0, self.height() - 4.0)
        path.lineTo(self.width() - 3.0, self.height() - 4.0)
        path.lineTo(self.width() - 3.0, self.height() - 10.0)
        path.closeSubpath()
        painter.drawPath(path)
        painter.end()

    # ---------------------------------------------------------------- ratón
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.RightButton:
            self._open_menu()
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self._hold.start()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            was_waiting = self._hold.isActive()
            self._hold.stop()
            if was_waiting and not self._menu_open:
                self.chosen.emit(self._current)
                event.accept()
                return
            if self._menu_open:
                self._menu_open = False
                event.accept()
                return
        super().mouseReleaseEvent(event)

    def _open_menu(self) -> None:
        self._hold.stop()
        if len(self.entries) < 2:
            self.chosen.emit(self._current)
            return
        menu = QMenu(self)
        for tool, icon, label, key in self.entries:
            action = menu.addAction(icon, f"{label}\t{key}")
            action.setCheckable(True)
            action.setChecked(tool is self._current)
            action.triggered.connect(lambda _checked=False, t=tool: self._choose(t))
        self._menu_open = True
        menu.exec(self.mapToGlobal(QPoint(-2, self.height() - 2)))
        self._menu_open = False

    def _choose(self, tool: Tool) -> bool:
        self.set_tool(tool)
        self.chosen.emit(tool)
        return True
