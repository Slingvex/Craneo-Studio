"""Capas de texto editables.

El texto se rasteriza con Qt (QFontDatabase), por lo que admite cualquier
fuente instalada en el sistema, además de tamaño, negrita, cursiva y alineación.
La capa guarda el contenido original (`TextContent`) para poder reeditarlo.
"""

from __future__ import annotations

import numpy as np
from dataclasses import dataclass, replace
from math import cos, radians, sin

import numpy as np
from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter

ALIGNMENTS = ("left", "center", "right")

ALIGNMENT_LABELS = {"left": "Izquierda", "center": "Centro", "right": "Derecha"}


@dataclass(frozen=True)
class TextContent:
    """Contenido y estilo de una capa de texto."""

    text: str = "Craneo Studio"
    family: str = "Segoe UI"
    size: int = 64
    bold: bool = False
    italic: bool = False
    align: str = "left"
    color: str = "#ffffff"
    #: Curvatura del texto en arco: 0 = recto, positivo/negativo = dirección.
    curve: int = 0
    #: Espaciado extra entre letras, en píxeles (puede ser negativo).
    tracking: int = 0

    def with_text(self, text: str) -> "TextContent":
        return replace(self, text=text)

    def with_curve(self, curve: int) -> "TextContent":
        return replace(self, curve=int(curve))

    def with_tracking(self, tracking: int) -> "TextContent":
        return replace(self, tracking=int(tracking))

    def arcs(self) -> bool:
        return int(self.curve) != 0

    def label(self) -> str:
        first = (self.text or "").strip().splitlines()
        name = first[0].strip() if first else ""
        if not name:
            return "Texto"
        return name if len(name) <= 24 else name[:21] + "…"


def text_font(content: TextContent) -> QFont:
    font = QFont(content.family or "Segoe UI")
    font.setPixelSize(max(1, int(content.size)))
    font.setBold(bool(content.bold))
    font.setItalic(bool(content.italic))
    return font


def _paint_tracked(painter: QPainter, font: QFont, metrics, text: str, x: float, baseline: float, tracking: int) -> float:
    """Dibuja una línea con espaciado extra entre letras y devuelve el avance."""
    if not tracking:
        painter.drawText(QPointF(x, baseline), text)
        return metrics.horizontalAdvance(text)
    pen_x = x
    for char in text:
        painter.drawText(QPointF(pen_x, baseline), char)
        pen_x += metrics.horizontalAdvance(char) + tracking
    return pen_x - x - tracking


def _draw_arc(painter: QPainter, font: QFont, metrics, content: TextContent, width: int, height: int) -> None:
    """Texto curvo en arco/círculo, letra a letra sobre una circunferencia."""
    text = " ".join((content.text or "").splitlines())
    if not text:
        return
    advance = metrics.horizontalAdvance(text) + max(0, content.tracking) * max(0, len(text) - 1)
    curvature = max(-100.0, min(100.0, float(content.curve)))
    span = radians(abs(curvature) * 1.8)
    radius = max(1.0, advance / max(span, 1e-3))
    direction = 1.0 if curvature > 0 else -1.0
    center_x = width / 2.0
    center_y = height / 2.0 + direction * radius
    total = radians(abs(curvature) * 1.8)
    start_angle = -total / 2.0
    pen_x = -advance / 2.0
    for char in text:
        char_width = metrics.horizontalAdvance(char)
        if char.strip():
            angle = start_angle + (pen_x + char_width / 2.0) / radius
            x = center_x + radius * sin(angle)
            y = center_y - direction * radius * cos(angle)
            painter.save()
            painter.translate(x, y)
            painter.rotate(-direction * (angle * 180.0 / 3.141592653589793))
            painter.drawText(QPointF(-char_width / 2.0, metrics.ascent() / 3.0), char)
            painter.restore()
        pen_x += char_width + content.tracking


def render_text(content: TextContent) -> np.ndarray:
    """Rasteriza el texto y devuelve un array RGBA ajustado al contenido."""
    font = text_font(content)
    metrics = QFontMetricsF(font)
    lines = (content.text or "").split("\n")
    if not lines:
        lines = [""]

    if content.arcs():
        text = " ".join(lines)
        tracking = max(0, content.tracking)
        span = max(32, int(metrics.horizontalAdvance(text) + tracking * len(text)))
        size = max(32, int(span * 1.2), int(content.size * 2.2))
        image = QImage(size, size, QImage.Format.Format_RGBA8888)
        image.fill(QColor(0, 0, 0, 0))
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.setFont(font)
        color = QColor(content.color)
        painter.setPen(color if color.isValid() else QColor("#ffffff"))
        _draw_arc(painter, font, metrics, content, size, size)
        painter.end()
        bits = image.constBits()
        bits.setsize(image.sizeInBytes())
        raw = np.frombuffer(bits, dtype=np.uint8)
        rows = raw.reshape(size, image.bytesPerLine())[:, : size * 4].reshape(size, size, 4)
        return np.ascontiguousarray(rows).copy()

    line_spacing = metrics.lineSpacing()
    pad = max(2, int(round(content.size * 0.12)))
    advances = [
        metrics.horizontalAdvance(line) + content.tracking * max(0, len(line) - 1)
        for line in lines
    ]
    block_width = max(advances) if advances else 0.0
    width = max(1, int(round(block_width)) + pad * 2)
    height = max(1, int(round(line_spacing * len(lines))) + pad * 2)

    image = QImage(width, height, QImage.Format.Format_RGBA8888)
    image.fill(QColor(0, 0, 0, 0))
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    painter.setFont(font)
    color = QColor(content.color)
    if not color.isValid():
        color = QColor("#ffffff")
    painter.setPen(color)

    ascent = metrics.ascent()
    for index, line in enumerate(lines):
        advance = advances[index]
        if content.align == "center":
            x = pad + (block_width - advance) / 2.0
        elif content.align == "right":
            x = pad + (block_width - advance)
        else:
            x = float(pad)
        baseline = pad + ascent + index * line_spacing
        _paint_tracked(painter, font, metrics, line, x, baseline, int(content.tracking))
    painter.end()

    bits = image.constBits()
    bits.setsize(image.sizeInBytes())
    raw = np.frombuffer(bits, dtype=np.uint8)
    stride = image.bytesPerLine()
    rows = raw.reshape(height, stride)[:, : width * 4].reshape(height, width, 4)
    return np.ascontiguousarray(rows).copy()


def selection_from_text(content: TextContent, width: int, height: int, origin: tuple[int, int] = (0, 0)):
    """Selección con la forma de las letras (máscara de texto, Fase 9)."""
    from core.selection import Selection

    rendered = render_text(content)
    mask = np.zeros((int(height), int(width)), dtype=bool)
    ox, oy = int(origin[0]), int(origin[1])
    h, w = rendered.shape[:2]
    x0, y0 = max(0, ox), max(0, oy)
    x1, y1 = min(int(width), ox + w), min(int(height), oy + h)
    if x1 > x0 and y1 > y0:
        mask[y0:y1, x0:x1] = rendered[y0 - oy : y1 - oy, x0 - ox : x1 - ox, 3] > 40
    return Selection.from_mask(mask)


def alignment_flag(align: str) -> Qt.AlignmentFlag:  # pragma: no cover - ayuda de UI
    return {
        "center": Qt.AlignmentFlag.AlignHCenter,
        "right": Qt.AlignmentFlag.AlignRight,
    }.get(align, Qt.AlignmentFlag.AlignLeft)
