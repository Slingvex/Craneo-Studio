"""Base de diálogos que previsualizan cambios de píxeles en vivo."""

from __future__ import annotations

import numpy as np
from PyQt6.QtCore import QRect, Qt
from PyQt6.QtGui import QColor, QPainter, QPixmap
from PyQt6.QtWidgets import QDialog, QLabel

from ui.canvas_view import qimage_from_array

PREVIEW_WIDTH = 296
PREVIEW_HEIGHT = 182


class LivePixelDialog(QDialog):
    """Muestra el resultado sobre la capa y lo registra como un solo paso."""

    def __init__(self, document, layer, parent=None) -> None:
        super().__init__(parent)
        self.document = document
        self.layer = layer
        self._original = np.array(layer.pixels, dtype=np.uint8, copy=True)
        self._changed = False
        self._label = "Ajuste"

        self.preview = QLabel(self)
        self.preview.setFixedSize(PREVIEW_WIDTH, PREVIEW_HEIGHT)
        self.preview.setObjectName("EffectsPreview")
        self.preview.setToolTip("Vista previa en vivo sobre la capa activa")
        self.update_preview(self._original)

    # ------------------------------------------------------------ acceso
    def original(self) -> np.ndarray:
        return self._original

    def show_pixels(self, pixels: np.ndarray) -> None:
        """Aplica los píxeles a la capa (vista previa) y refresca la miniatura."""
        array = np.ascontiguousarray(np.asarray(pixels, dtype=np.uint8))
        self.layer.set_pixels(array)
        self._changed = True
        self.document.notify_layer_pixels(self.layer)
        self.update_preview(array)

    def update_preview(self, pixels: np.ndarray) -> None:
        array = np.ascontiguousarray(np.asarray(pixels, dtype=np.uint8))
        image = qimage_from_array(array).scaled(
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
        painter.drawImage(
            (PREVIEW_WIDTH - image.width()) // 2,
            (PREVIEW_HEIGHT - image.height()) // 2,
            image,
        )
        painter.setPen(QColor("#3a3a3a"))
        painter.drawRect(0, 0, PREVIEW_WIDTH - 1, PREVIEW_HEIGHT - 1)
        painter.end()
        self.preview.setPixmap(pixmap)

    # ------------------------------------------------------------ resultado
    def accept(self) -> None:
        if self._changed:
            self.document.commit_layer_pixels(self.layer, self._original, self._label)
        super().accept()

    def reject(self) -> None:
        if self._changed:
            self.layer.set_pixels(self._original)
            self.document.notify_layer_pixels(self.layer)
            self._changed = False
        super().reject()
