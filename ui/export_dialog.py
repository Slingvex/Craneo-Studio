"""Diálogo de exportación final (PNG con transparencia, JPG y WEBP)."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from core.project import EXPORT_SCALES, export_extension, export_image, export_svg

FORMAT_INFO = {
    "PNG": "PNG conserva la transparencia del lienzo (ideal para logos y stickers).",
    "JPG": "JPG no admite transparencia: el área vacía se rellena en blanco.",
    "WEBP": "WEBP mantiene la transparencia con archivos más ligeros.",
    "SVG": (
        "SVG exporta los trazados como vectores reales y las capas ráster "
        "incrustadas: escala sin perder nitidez."
    ),
}

SCALE_LABELS = {1: "1× (tamaño real)", 2: "2× (alta resolución)", 4: "4× (ultra)"}


class ExportDialog(QDialog):
    """Elige formato, calidad y destino de la imagen final."""

    def __init__(
        self,
        document,
        parent=None,
        suggested_name: str = "craneo",
        artboard_index: int | None = None,
        initial_format: str | None = None,
    ) -> None:
        super().__init__(parent)
        self.document = document
        self.last_error = ""
        self.exported_path: Path | None = None
        self._suggested_name = suggested_name
        self._artboard_index = artboard_index

        self.setWindowTitle("Exportar imagen")
        self.setMinimumWidth(560)
        self.setModal(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(12)

        title = QLabel("EXPORTAR IMAGEN FINAL", self)
        title.setObjectName("PanelHeader")
        layout.addWidget(title)

        format_row = QHBoxLayout()
        format_row.setSpacing(8)
        format_label = QLabel("Formato", self)
        format_label.setObjectName("MutedLabel")
        format_label.setMinimumWidth(78)
        self.format_combo = QComboBox(self)
        for fmt in ("PNG", "JPG", "WEBP", "SVG"):
            self.format_combo.addItem(fmt, fmt)
        self.format_combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.format_combo.currentIndexChanged.connect(self._on_format_changed)
        format_row.addWidget(format_label)
        format_row.addWidget(self.format_combo, 1)
        layout.addLayout(format_row)

        quality_row = QHBoxLayout()
        quality_row.setSpacing(8)
        quality_label = QLabel("Calidad", self)
        quality_label.setObjectName("MutedLabel")
        quality_label.setMinimumWidth(78)
        self.quality_slider = QSlider(Qt.Orientation.Horizontal, self)
        self.quality_slider.setRange(1, 100)
        self.quality_slider.setValue(90)
        self.quality_slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.quality_value = QLabel("90 %", self)
        self.quality_value.setObjectName("ValueLabel")
        self.quality_value.setMinimumWidth(46)
        self.quality_slider.valueChanged.connect(
            lambda value: self.quality_value.setText(f"{value} %")
        )
        quality_row.addWidget(quality_label)
        quality_row.addWidget(self.quality_slider, 1)
        quality_row.addWidget(self.quality_value)
        layout.addLayout(quality_row)

        scale_row = QHBoxLayout()
        scale_row.setSpacing(8)
        scale_label = QLabel("Escala", self)
        scale_label.setObjectName("MutedLabel")
        scale_label.setMinimumWidth(78)
        self.scale_combo = QComboBox(self)
        for factor in EXPORT_SCALES:
            self.scale_combo.addItem(SCALE_LABELS.get(factor, f"{factor}×"), factor)
        self.scale_combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.scale_combo.setToolTip(
            "Multiplica el tamaño de salida en PNG, JPG y WEBP (el SVG ya es escalable)"
        )
        self.scale_combo.currentIndexChanged.connect(self._on_scale_changed)
        self.scale_value = QLabel("", self)
        self.scale_value.setObjectName("ValueLabel")
        self.scale_value.setMinimumWidth(150)
        scale_row.addWidget(scale_label)
        scale_row.addWidget(self.scale_combo, 1)
        scale_row.addWidget(self.scale_value)
        layout.addLayout(scale_row)

        self.area_row = QWidget(self)
        area_layout = QHBoxLayout(self.area_row)
        area_layout.setContentsMargins(0, 0, 0, 0)
        area_layout.setSpacing(8)
        area_label = QLabel("Área", self.area_row)
        area_label.setObjectName("MutedLabel")
        area_label.setMinimumWidth(78)
        self.artboard_combo = QComboBox(self.area_row)
        self.artboard_combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.artboard_combo.setToolTip(
            "Exporta el documento completo o solo una mesa de trabajo"
        )
        self.artboard_combo.addItem("Documento completo", -1)
        for index, artboard in enumerate(getattr(document, "artboards", []) or []):
            self.artboard_combo.addItem(f"Mesa: {artboard.name}", index)
        if artboard_index is not None:
            position = self.artboard_combo.findData(int(artboard_index))
            if position >= 0:
                self.artboard_combo.setCurrentIndex(position)
        self.artboard_combo.currentIndexChanged.connect(self._on_artboard_changed)
        area_layout.addWidget(area_label)
        area_layout.addWidget(self.artboard_combo, 1)
        layout.addWidget(self.area_row)

        path_row = QHBoxLayout()
        path_row.setSpacing(8)
        path_label = QLabel("Archivo", self)
        path_label.setObjectName("MutedLabel")
        path_label.setMinimumWidth(78)
        self.path_edit = QLineEdit(self)
        self.path_edit.setPlaceholderText("Elige dónde guardar la imagen…")
        self.browse_button = QPushButton("Examinar…", self)
        self.browse_button.setObjectName("OptionButton")
        self.browse_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.browse_button.clicked.connect(self.browse)
        path_row.addWidget(path_label)
        path_row.addWidget(self.path_edit, 1)
        path_row.addWidget(self.browse_button)
        layout.addLayout(path_row)

        self.info_label = QLabel(FORMAT_INFO["PNG"], self)
        self.info_label.setObjectName("HintLabel")
        self.info_label.setWordWrap(True)
        layout.addWidget(self.info_label)

        self.error_label = QLabel("", self)
        self.error_label.setObjectName("DangerButton")
        self.error_label.setWordWrap(True)
        layout.addWidget(self.error_label)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Exportar")
        buttons.button(QDialogButtonBox.StandardButton.Ok).setObjectName("AccentButton")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._set_default_path()
        self._on_format_changed()
        if initial_format:
            position = self.format_combo.findText(str(initial_format).upper())
            if position >= 0:
                self.format_combo.setCurrentIndex(position)

    # ------------------------------------------------------------------ estado
    def format(self) -> str:
        return str(self.format_combo.currentData() or "PNG")

    def quality(self) -> int:
        return int(self.quality_slider.value())

    def scale(self) -> int:
        return int(self.scale_combo.currentData() or 1)

    def artboard(self) -> int | None:
        """Índice de mesa de trabajo elegido, o None para el documento entero."""
        value = self.artboard_combo.currentData()
        if value is None or int(value) < 0:
            return None
        return int(value)

    def crop_rect(self) -> tuple[int, int, int, int] | None:
        index = self.artboard()
        if index is None:
            return None
        return self.document.artboard_crop(index)

    def _on_artboard_changed(self, *_args) -> None:
        self._on_scale_changed()

    def output_path(self) -> Path:
        raw = self.path_edit.text().strip()
        if not raw:
            return Path()
        path = Path(raw)
        expected = export_extension(self.format())
        if path.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp", ".svg"):
            path = path.with_suffix(expected)
        elif self.format() == "SVG" and path.suffix.lower() != ".svg":
            path = path.with_suffix(".svg")
        elif self.format() != "SVG" and path.suffix.lower() == ".svg":
            path = path.with_suffix(expected)
        return path

    def _set_default_path(self) -> None:
        target = Path.home() / "Pictures" / f"{self._suggested_name}.png"
        self.path_edit.setText(str(target))

    def _on_format_changed(self, *_args) -> None:
        fmt = self.format()
        self.quality_slider.setEnabled(fmt in ("JPG", "WEBP"))
        self.scale_combo.setEnabled(fmt != "SVG")
        self.info_label.setText(FORMAT_INFO[fmt])
        current = self.path_edit.text().strip()
        if current:
            self.path_edit.setText(str(Path(current).with_suffix(export_extension(fmt))))
        self._on_scale_changed()

    def _on_scale_changed(self, *_args) -> None:
        if not hasattr(self, "scale_value"):
            return
        if self.format() == "SVG":
            self.scale_value.setText("Vectorial: sin escala fija")
            return
        factor = self.scale()
        crop = self.crop_rect()
        width, height = (
            (crop[2], crop[3]) if crop is not None else (self.document.width, self.document.height)
        )
        self.scale_value.setText(f"{width * factor} × {height * factor} px")

    def browse(self) -> None:
        fmt = self.format()
        extension = export_extension(fmt)
        kind = "Vector SVG" if fmt == "SVG" else f"Imagen {fmt}"
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Exportar imagen",
            self.path_edit.text().strip() or str(Path.home() / f"{self._suggested_name}{extension}"),
            f"{kind} (*{extension})",
        )
        if path:
            self.path_edit.setText(path)

    # --------------------------------------------------------------- resultado
    def export_now(self) -> bool:
        path = self.output_path()
        if not str(path):
            self.last_error = "Elige un archivo de destino para exportar."
            self.error_label.setText(self.last_error)
            return False
        try:
            if self.format() == "SVG":
                self.exported_path = export_svg(self.document, path, crop=self.crop_rect())
            else:
                self.exported_path = export_image(
                    self.document,
                    path,
                    self.format(),
                    self.quality(),
                    scale=self.scale(),
                    crop=self.crop_rect(),
                )
        except OSError as exc:
            self.last_error = f"No se pudo guardar: {exc}"
            self.error_label.setText(self.last_error)
            return False
        self.last_error = ""
        self.error_label.setText("")
        return True

    def accept(self) -> None:
        if not self.export_now():
            return
        super().accept()

