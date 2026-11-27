"""Tutorial interactivo de Craneo Studio sobre un lienzo de práctica.

Cuatro pasos con tarjetas visuales: capas y mover, recortar y lazo, texto y
estilos fx, máscaras y exportación. Cada paso se completa practicando sobre el
lienzo que aparece a la derecha.
"""

from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPen
from PyQt6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

CANVAS_WIDTH = 420
CANVAS_HEIGHT = 280


class TutorialStep:
    """Un paso del tutorial con su tarjeta y su tarea de práctica."""

    def __init__(self, title: str, keys: str, summary: str, task: str) -> None:
        self.title = title
        self.keys = keys
        self.summary = summary
        self.task = task


TUTORIAL_STEPS: tuple[TutorialStep, ...] = (
    TutorialStep(
        "Capas y mover",
        "V",
        "Cada elemento vive en su propia capa: puedes moverlo, escalarlo o rotarlo "
        "sin afectar al resto. El panel derecho de capas muestra el orden de apilado.",
        "Arrastra el cuadrado naranja para completar el paso.",
    ),
    TutorialStep(
        "Recortar y Lazo",
        "C / L",
        "El Marco y el Lazo deciden dónde actúan el pincel, el bote y los ajustes. "
        "El lazo poligonal (Shift + L) une puntos con líneas rectas.",
        "Arrastra sobre el lienzo para dibujar una selección.",
    ),
    TutorialStep(
        "Texto y estilos fx",
        "T / fx",
        "El texto sigue siendo editable. Con fx añades contorno, sombra, resplandor, "
        "superposiciones y bisel sin destruir la capa.",
        "Escribe un texto para verlo con contorno y resplandor.",
    ),
    TutorialStep(
        "Máscaras y exportación",
        "Máscara / Ctrl+E",
        "La máscara oculta partes sin borrar píxeles: negro oculta, blanco revela y "
        "gris deja semitransparencia. Exporta el resultado a PNG, JPG o WEBP.",
        "Pinta sobre el lienzo para ocultar partes con la máscara.",
    ),
)


class PracticeCanvas(QWidget):
    """Lienzo de práctica interactivo: cambia de comportamiento según el paso."""

    progress_changed = pyqtSignal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(CANVAS_WIDTH, CANVAS_HEIGHT)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)
        self.step = 0
        self.square = QPointF(120.0, 120.0)
        self.square_start = QPointF(self.square)
        self.selection = QRectF()
        self.text = ""
        self.mask_strokes: list[tuple[QPointF, float]] = []
        self._drag_origin: QPointF | None = None
        self._dragging_square = False

    # ------------------------------------------------------------- estado
    def set_step(self, index: int) -> None:
        self.step = max(0, min(len(TUTORIAL_STEPS) - 1, int(index)))
        self._drag_origin = None
        self._dragging_square = False
        self.update()

    def reset(self) -> None:
        self.square = QPointF(120.0, 120.0)
        self.square_start = QPointF(self.square)
        self.selection = QRectF()
        self.text = ""
        self.mask_strokes = []
        self._drag_origin = None
        self._dragging_square = False
        self.update()
        self.progress_changed.emit()

    def is_done(self) -> bool:
        if self.step == 0:
            return (self.square - self.square_start).manhattanLength() > 15.0
        if self.step == 1:
            return self.selection.width() > 8.0 and self.selection.height() > 8.0
        if self.step == 2:
            return bool(self.text.strip())
        return len(self.mask_strokes) > 0

    def set_text(self, text: str) -> None:
        self.text = text
        self.update()
        self.progress_changed.emit()

    def paint_mask_at(self, point: QPointF, radius: float = 18.0) -> None:
        self.mask_strokes.append((QPointF(point), float(radius)))
        self.update()
        self.progress_changed.emit()

    # ------------------------------------------------------------- pintura
    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        gradient = QLinearGradient(0, 0, 0, CANVAS_HEIGHT)
        gradient.setColorAt(0.0, QColor("#26313d"))
        gradient.setColorAt(1.0, QColor("#171b21"))
        painter.fillRect(self.rect(), QBrush(gradient))

        painter.setPen(QPen(QColor("#2f3742"), 1))
        for x in range(0, CANVAS_WIDTH, 28):
            painter.drawLine(x, 0, x, CANVAS_HEIGHT)
        for y in range(0, CANVAS_HEIGHT, 28):
            painter.drawLine(0, y, CANVAS_WIDTH, y)

        self._paint_scene(painter)
        self._paint_mask(painter)
        self._paint_selection(painter)

        painter.setPen(QPen(QColor("#3d4652"), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(0, 0, CANVAS_WIDTH - 1, CANVAS_HEIGHT - 1)
        painter.end()

    def _paint_scene(self, painter: QPainter) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#3b4653"))
        painter.drawEllipse(QPointF(330.0, 78.0), 46.0, 46.0)
        painter.setBrush(QColor("#2b333d"))
        painter.drawRoundedRect(QRectF(40.0, 190.0, 340.0, 56.0), 10.0, 10.0)

        if self.step == 2 and self.text.strip():
            font = QFont("Segoe UI", 26, QFont.Weight.Bold)
            painter.setFont(font)
            # Contorno (fx) y resplandor antes del relleno del texto.
            for offset_x, offset_y in (
                (-2, 0),
                (2, 0),
                (0, -2),
                (0, 2),
                (-2, -2),
                (2, 2),
            ):
                painter.setPen(QColor(255, 255, 255, 210))
                painter.drawText(
                    QPointF(60.0 + offset_x, 120.0 + offset_y), self.text
                )
            painter.setPen(QColor("#ffd166"))
            painter.drawText(QPointF(60.0, 120.0), self.text)

        rect = QRectF(self.square.x() - 34, self.square.y() - 34, 68, 68)
        painter.setPen(QPen(QColor("#ffb46b"), 2))
        painter.setBrush(QColor("#e8873c"))
        painter.drawRoundedRect(rect, 8.0, 8.0)
        painter.setBrush(QColor(255, 255, 255, 40))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(rect.adjusted(8, 8, -30, -30), 5.0, 5.0)

        if self.step == 0:
            painter.setPen(QPen(QColor("#4d8bd0"), 1, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(rect.adjusted(-6, -6, 6, 6))

    def _paint_mask(self, painter: QPainter) -> None:
        if not self.mask_strokes:
            return
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(18, 18, 18, 235))
        for point, radius in self.mask_strokes:
            painter.drawEllipse(point, radius, radius)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#8f8f8f"), 1, Qt.PenStyle.DotLine))
        for point, radius in self.mask_strokes:
            painter.drawEllipse(point, radius, radius)

    def _paint_selection(self, painter: QPainter) -> None:
        if self.selection.isNull() or self.selection.isEmpty():
            return
        painter.setBrush(QColor(77, 139, 208, 45))
        painter.setPen(QPen(QColor("#9ac3ea"), 1, Qt.PenStyle.DashLine))
        painter.drawRect(self.selection)

    # ------------------------------------------------------------- eventos
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            return
        point = event.position()
        self._drag_origin = QPointF(point)
        if self.step == 0:
            distance = (point - self.square).manhattanLength()
            self._dragging_square = distance < 70.0
        elif self.step == 3:
            self.paint_mask_at(point)
        event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        point = event.position()
        if self._drag_origin is None:
            return
        if self.step == 0 and self._dragging_square:
            self.square = QPointF(
                max(40.0, min(CANVAS_WIDTH - 40.0, point.x())),
                max(40.0, min(CANVAS_HEIGHT - 40.0, point.y())),
            )
            self.update()
            self.progress_changed.emit()
        elif self.step == 1:
            self.selection = QRectF(self._drag_origin, QPointF(point)).normalized()
            self.update()
        elif self.step == 3:
            self.paint_mask_at(point)
        event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self.step == 1 and self._drag_origin is not None:
            self.selection = QRectF(
                self._drag_origin, event.position()
            ).normalized()
            self.update()
        self._drag_origin = None
        self._dragging_square = False
        self.progress_changed.emit()
        event.accept()


class TutorialDialog(QDialog):
    """Tutorial guiado con tarjetas, práctica y control de progreso."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Tutorial interactivo — Craneo Studio")
        self.setModal(True)
        self.setMinimumSize(880, 620)
        self.steps = list(TUTORIAL_STEPS)
        self.completed: list[bool] = [False] * len(self.steps)
        self.index = 0

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 16)
        root.setSpacing(12)

        header = QHBoxLayout()
        brand = QLabel("CRANEO", self)
        brand.setObjectName("Brand")
        accent = QLabel("STUDIO", self)
        accent.setObjectName("BrandAccent")
        header.addWidget(brand)
        header.addWidget(accent)
        header.addStretch(1)
        self.progress_label = QLabel("", self)
        self.progress_label.setObjectName("StatusChip")
        header.addWidget(self.progress_label)
        root.addLayout(header)

        body = QHBoxLayout()
        body.setSpacing(16)

        # ------------------------------------------------------- tarjetas
        cards = QVBoxLayout()
        cards.setSpacing(8)
        title = QLabel("PASOS", self)
        title.setObjectName("PanelHeader")
        cards.addWidget(title)
        self.card_buttons: list[QPushButton] = []
        for step_index, step in enumerate(self.steps):
            button = QPushButton(f"{step_index + 1}.  {step.title}", self)
            button.setObjectName("OptionButton")
            button.setCheckable(True)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setMinimumHeight(38)
            button.clicked.connect(
                lambda _checked=False, index=step_index: self.set_step(index)
            )
            cards.addWidget(button)
            self.card_buttons.append(button)
        cards.addStretch(1)
        reset_button = QPushButton("Reiniciar práctica", self)
        reset_button.setObjectName("OptionButton")
        reset_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        reset_button.clicked.connect(self.reset_practice)
        cards.addWidget(reset_button)
        body.addLayout(cards, 0)

        # -------------------------------------------------------- práctica
        practice_box = QVBoxLayout()
        practice_box.setSpacing(8)
        self.step_title = QLabel("", self)
        self.step_title.setObjectName("GuideTitle")
        practice_box.addWidget(self.step_title)

        self.summary = QLabel("", self)
        self.summary.setObjectName("MutedLabel")
        self.summary.setWordWrap(True)
        practice_box.addWidget(self.summary)

        self.practice = PracticeCanvas(self)
        self.practice.progress_changed.connect(self._sync_progress)
        practice_box.addWidget(self.practice)

        self.task_label = QLabel("", self)
        self.task_label.setObjectName("GuideText")
        self.task_label.setWordWrap(True)
        practice_box.addWidget(self.task_label)

        self.text_input = QLineEdit(self)
        self.text_input.setPlaceholderText("Escribe aquí el texto de práctica…")
        self.text_input.setVisible(False)
        self.text_input.textChanged.connect(self.practice.set_text)
        practice_box.addWidget(self.text_input)

        actions = QHBoxLayout()
        self.status_chip = QLabel("", self)
        self.status_chip.setObjectName("StatusChip")
        actions.addWidget(self.status_chip)
        actions.addStretch(1)
        self.prev_button = QPushButton("Anterior", self)
        self.prev_button.setObjectName("OptionButton")
        self.prev_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.prev_button.clicked.connect(self.previous_step)
        actions.addWidget(self.prev_button)
        self.next_button = QPushButton("Siguiente", self)
        self.next_button.setObjectName("AccentButton")
        self.next_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.next_button.clicked.connect(self.next_step)
        actions.addWidget(self.next_button)
        practice_box.addLayout(actions)
        body.addLayout(practice_box, 1)
        root.addLayout(body, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, parent=self)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText("Salir del tutorial")
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        root.addWidget(buttons)

        self.set_step(0)

    # --------------------------------------------------------------- lógica
    def set_step(self, index: int) -> None:
        self.index = max(0, min(len(self.steps) - 1, int(index)))
        step = self.steps[self.index]
        self.step_title.setText(f"{self.index + 1}. {step.title}  ·  {step.keys}")
        self.summary.setText(step.summary)
        self.task_label.setText(step.task)
        self.text_input.setVisible(self.index == 2)
        if self.index == 2:
            self.text_input.setFocus()
        self.practice.set_step(self.index)
        for position, button in enumerate(self.card_buttons):
            button.setChecked(position == self.index)
        self._sync_progress()

    def current_step(self) -> TutorialStep:
        return self.steps[self.index]

    def mark_completed(self) -> None:
        self.completed[self.index] = True
        self._sync_progress()

    def next_step(self) -> None:
        if self.practice.is_done():
            self.completed[self.index] = True
        if self.index < len(self.steps) - 1:
            self.set_step(self.index + 1)
        else:
            self._sync_progress()

    def previous_step(self) -> None:
        self.set_step(max(0, self.index - 1))

    def reset_practice(self) -> None:
        self.practice.reset()

    def _sync_progress(self) -> None:
        done = self.practice.is_done()
        if done:
            self.completed[self.index] = True
        total = len(self.steps)
        completed = sum(1 for value in self.completed if value)
        self.progress_label.setText(f"{completed} / {total} pasos completados")
        self.status_chip.setText(
            "✓ Paso completado" if done else "Practica en el lienzo para continuar"
        )
        for position, button in enumerate(self.card_buttons):
            mark = "✓ " if self.completed[position] else ""
            button.setText(f"{position + 1}.  {mark}{self.steps[position].title}")
        self.prev_button.setEnabled(self.index > 0)
        self.next_button.setText(
            "Terminar" if self.index == len(self.steps) - 1 else "Siguiente"
        )
