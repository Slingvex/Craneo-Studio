"""Diálogo de edición de texto de Craneo Studio."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QFont, QFontDatabase
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFontComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from core.text import ALIGNMENT_LABELS, ALIGNMENTS, TextContent
from ui.color_widgets import ColorButton


class TextDialog(QDialog):
    """Cuadro de edición de texto: contenido, fuente, tamaño, estilo y color."""

    def __init__(self, content: TextContent, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Texto")
        self.setMinimumWidth(420)

        self.editor = QPlainTextEdit(self)
        self.editor.setPlainText(content.text)
        self.editor.setTabChangesFocus(True)
        self.editor.setFixedHeight(110)
        self.editor.setStyleSheet(
            "QPlainTextEdit { background-color: #232323; border: 1px solid #3d3d3d;"
            " border-radius: 4px; padding: 6px; color: #e6e6e6; }"
        )

        self.font_combo = QFontComboBox(self)
        self.font_combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        families = QFontDatabase.families()
        if families:
            self.font_combo.setCurrentFont(QFont(content.family))
        self.size_spin = QSpinBox(self)
        self.size_spin.setRange(4, 600)
        self.size_spin.setSuffix(" px")
        self.size_spin.setValue(int(content.size))

        self.bold_button = QToolButton(self)
        self.bold_button.setText("B")
        self.bold_button.setCheckable(True)
        self.bold_button.setChecked(content.bold)
        self.bold_button.setFixedSize(28, 26)
        self.bold_button.setToolTip("Negrita")
        self.bold_button.setStyleSheet("font-weight: 800;")

        self.italic_button = QToolButton(self)
        self.italic_button.setText("I")
        self.italic_button.setCheckable(True)
        self.italic_button.setChecked(content.italic)
        self.italic_button.setFixedSize(28, 26)
        self.italic_button.setToolTip("Cursiva")
        self.italic_button.setStyleSheet("font-style: italic; font-weight: 600;")

        self.align_combo = QComboBox(self)
        for key in ALIGNMENTS:
            self.align_combo.addItem(ALIGNMENT_LABELS[key], key)
        index = self.align_combo.findData(content.align)
        self.align_combo.setCurrentIndex(max(0, index))
        self.align_combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self.color_button = ColorButton(QColor(content.color), self, "Color del texto")

        style_row = QWidget(self)
        style_layout = QHBoxLayout(style_row)
        style_layout.setContentsMargins(0, 0, 0, 0)
        style_layout.setSpacing(6)
        style_layout.addWidget(self.bold_button)
        style_layout.addWidget(self.italic_button)
        style_layout.addWidget(QLabel("Alineación", self))
        style_layout.addWidget(self.align_combo)
        style_layout.addWidget(QLabel("Color", self))
        style_layout.addWidget(self.color_button)
        style_layout.addStretch(1)

        form = QFormLayout()
        form.setSpacing(9)
        form.addRow("Fuente", self.font_combo)
        form.addRow("Tamaño", self.size_spin)
        form.addRow("Estilo", style_row)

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
        layout.setSpacing(12)
        layout.addWidget(QLabel("Contenido", self))
        layout.addWidget(self.editor)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def content(self) -> TextContent:
        color = self.color_button.color()
        align = self.align_combo.currentData() or "left"
        return TextContent(
            text=self.editor.toPlainText(),
            family=self.font_combo.currentFont().family(),
            size=int(self.size_spin.value()),
            bold=self.bold_button.isChecked(),
            italic=self.italic_button.isChecked(),
            align=str(align),
            color=f"#{color.red():02x}{color.green():02x}{color.blue():02x}",
        )
