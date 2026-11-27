"""Pantalla de inicio de Craneo Studio: lienzo nuevo, abrir proyecto y recientes."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)

from core.recent import load_recent
from core.project import PROJECT_FILTER

PRESETS: tuple[tuple[str, int, int], ...] = (
    ("Miniatura YouTube — 1280 × 720", 1280, 720),
    ("Cuadrado — 1080 × 1080", 1080, 1080),
    ("Vertical — 1080 × 1920", 1080, 1920),
    ("Escritorio — 1920 × 1080", 1920, 1080),
)


class StartDialog(QDialog):
    """Vista rápida de bienvenida con acciones y proyectos recientes."""

    def __init__(
        self,
        parent=None,
        recent_file: str | Path | None = None,
    ) -> None:
        super().__init__(parent)
        self.action: str | None = None
        self.canvas_size: tuple[int, int] = (1280, 720)
        self.project_path: str | None = None
        self._recent_file = recent_file

        self.setWindowTitle("Craneo Studio — Inicio")
        self.setModal(True)
        self.setMinimumSize(560, 560)

        root = QVBoxLayout(self)
        root.setContentsMargins(26, 24, 26, 22)
        root.setSpacing(14)

        brand_row = QHBoxLayout()
        brand_row.setSpacing(6)
        brand = QLabel("CRANEO", self)
        brand.setObjectName("Brand")
        accent = QLabel("STUDIO", self)
        accent.setObjectName("BrandAccent")
        brand_row.addWidget(brand)
        brand_row.addWidget(accent)
        brand_row.addStretch(1)
        root.addLayout(brand_row)

        subtitle = QLabel(
            "Editor de imágenes y miniaturas. Empieza con un lienzo nuevo, "
            "continúa un proyecto editable o abre uno reciente.",
            self,
        )
        subtitle.setObjectName("MutedLabel")
        subtitle.setWordWrap(True)
        root.addWidget(subtitle)

        root.addWidget(self._section("NUEVO LIENZO"))
        new_row = QHBoxLayout()
        new_row.setSpacing(8)
        self.preset_combo = QComboBox(self)
        for label, width, height in PRESETS:
            self.preset_combo.addItem(label, (width, height))
        self.preset_combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        new_row.addWidget(self.preset_combo, 1)
        self.create_button = QPushButton("Crear lienzo", self)
        self.create_button.setObjectName("AccentButton")
        self.create_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.create_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.create_button.clicked.connect(self._create_canvas)
        new_row.addWidget(self.create_button)
        root.addLayout(new_row)

        root.addWidget(self._section("PROYECTO"))
        self.open_button = QPushButton("Abrir proyecto (.craneo)…", self)
        self.open_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.open_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_button.clicked.connect(self.browse)
        root.addWidget(self.open_button)

        root.addWidget(self._section("APRENDER"))
        self.tutorial_button = QPushButton("Tutorial interactivo (4 pasos)", self)
        self.tutorial_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.tutorial_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.tutorial_button.setToolTip(
            "Practica capas, selección, texto con fx, máscaras y exportación paso a paso"
        )
        self.tutorial_button.clicked.connect(self.open_tutorial)
        root.addWidget(self.tutorial_button)

        root.addWidget(self._section("RECIENTES"))
        self.recent_list = QListWidget(self)
        self.recent_list.setObjectName("LayerList")
        self.recent_list.setMinimumHeight(180)
        self.recent_list.itemActivated.connect(self._open_item)
        self.recent_list.itemDoubleClicked.connect(self._open_item)
        root.addWidget(self.recent_list, 1)

        self.empty_label = QLabel("Todavía no hay proyectos guardados.", self)
        self.empty_label.setObjectName("HintLabel")
        root.addWidget(self.empty_label)

        footer = QHBoxLayout()
        footer.addStretch(1)
        self.skip_button = QPushButton("Continuar sin proyecto", self)
        self.skip_button.setObjectName("OptionButton")
        self.skip_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.skip_button.clicked.connect(self.reject)
        footer.addWidget(self.skip_button)
        root.addLayout(footer)

        self.refresh_recent()

    # --------------------------------------------------------------------- UI
    def _section(self, text: str) -> QLabel:
        label = QLabel(text, self)
        label.setObjectName("PanelHeader")
        return label

    def refresh_recent(self) -> None:
        self.recent_list.clear()
        entries = load_recent(self._recent_file)
        for entry in entries:
            path = Path(entry)
            item = QListWidgetItem(path.name)
            item.setData(Qt.ItemDataRole.UserRole, entry)
            item.setToolTip(entry)
            self.recent_list.addItem(item)
        self.empty_label.setVisible(not entries)

    # ---------------------------------------------------------------- acciones
    def _create_canvas(self) -> None:
        size = self.preset_combo.currentData()
        self.canvas_size = tuple(int(value) for value in size) if size else (1280, 720)
        self.action = "new"
        self.accept()

    def browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Abrir proyecto", "", PROJECT_FILTER
        )
        if path:
            self.open_path(path)

    def open_path(self, path: str | Path) -> None:
        self.action = "open"
        self.project_path = str(path)
        self.accept()

    def open_tutorial(self) -> None:
        self.action = "tutorial"
        self.accept()

    def _open_item(self, item: QListWidgetItem) -> None:
        entry = item.data(Qt.ItemDataRole.UserRole)
        if entry:
            self.open_path(str(entry))
