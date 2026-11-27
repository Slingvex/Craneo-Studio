"""Motor de pintura de Craneo Studio (pincel, borrador, relleno y degradado).

Los trazos se acumulan en un mapa de cobertura y se recomponen desde una copia
"antes" del trazo, de modo que solapar sellos no oscurece el resultado y la
vista previa es inmediata.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np
from PIL import Image, ImageFilter
from PyQt6.QtGui import QColor


def rgba(color: QColor) -> tuple[int, int, int, int]:
    return color.red(), color.green(), color.blue(), color.alpha()


@dataclass
class PaintSettings:
    """Ajustes compartidos entre la barra de opciones y el lienzo."""

    brush_size: int = 24
    brush_hardness: int = 80
    brush_opacity: int = 100
    eraser_size: int = 40
    eraser_hardness: int = 60
    eraser_opacity: int = 100
    tolerance: int = 32
    fill_whole_selection: bool = True
    heal_size: int = 40
    # Tampón de clonar
    clone_size: int = 48
    clone_hardness: int = 80
    clone_opacity: int = 100
    # Sobreexponer / subexponer
    tone_mode: str = "dodge"
    tone_size: int = 60
    tone_amount: int = 35
    # Desenfocar / enfocar puntual
    soften_mode: str = "blur"
    soften_size: int = 50
    soften_strength: int = 65
    foreground: QColor = field(default_factory=lambda: QColor(20, 20, 20, 255))
    background: QColor = field(default_factory=lambda: QColor(255, 255, 255, 255))
    # Formas
    shape_kind: str = "rect"
    shape_fill: QColor = field(default_factory=lambda: QColor(77, 139, 208, 255))
    shape_stroke: QColor = field(default_factory=lambda: QColor(245, 245, 245, 255))
    shape_width: int = 6
    shape_fill_enabled: bool = True
    # Formas vectoriales (Fase 6)
    shape_radius: int = 0
    shape_sides: int = 6
    shape_star_ratio: int = 50
    vector_boolean: str = "combine"
    # Texto
    text_family: str = "Segoe UI"
    text_size: int = 64
    text_bold: bool = False
    text_italic: bool = False
    text_align: str = "left"
    text_color: QColor = field(default_factory=lambda: QColor(255, 255, 255, 255))
    text_curve: int = 0
    text_tracking: int = 0
    # Esponja (Fase 9)
    sponge_mode: str = "saturate"
    sponge_size: int = 60
    sponge_hardness: int = 60
    sponge_flow: int = 50
    # Degradado lineal/radial (Fase 9)
    gradient_kind: str = "linear"
    #: Suavizado de selecciones en píxeles.
    selection_feather: int = 0

    def text_content(self, text: str = "Texto"):
        """Contenido de texto con el estilo actual de las opciones."""
        from core.text import TextContent

        color = self.text_color
        return TextContent(
            text=text,
            family=self.text_family,
            size=int(self.text_size),
            bold=bool(self.text_bold),
            italic=bool(self.text_italic),
            align=self.text_align,
            color=f"#{color.red():02x}{color.green():02x}{color.blue():02x}",
            curve=int(self.text_curve),
            tracking=int(self.text_tracking),
        )

    def foreground_rgb(self) -> tuple[int, int, int]:
        color = self.foreground
        return color.red(), color.green(), color.blue()

    def background_rgb(self) -> tuple[int, int, int]:
        color = self.background
        return color.red(), color.green(), color.blue()

    def swap_colors(self) -> None:
        self.foreground, self.background = self.background, self.foreground


@lru_cache(maxsize=128)
def brush_stamp(radius: int, hardness: int) -> np.ndarray:
    """Máscara circular de cobertura con caída suave según la dureza."""
    radius = max(int(radius), 1)
    hardness = max(0, min(100, int(hardness)))
    size = radius * 2 + 1
    yy, xx = np.mgrid[-radius : radius + 1, -radius : radius + 1]
    distance = np.sqrt(xx * xx + yy * yy) / float(radius)
    edge = 1.0 - min(hardness / 100.0, 0.98)
    alpha = np.clip((1.0 - distance) / max(edge, 0.02), 0.0, 1.0)
    alpha = alpha * alpha * (3.0 - 2.0 * alpha)
    alpha[distance > 1.0] = 0.0
    return (alpha * 255.0).astype(np.uint8)


class StrokeSession:
    """Trazo en curso sobre una capa, en coordenadas locales de la capa."""

    def __init__(
        self,
        document,
        layer,
        mode: str,
        radius: float,
        hardness: int,
        opacity: int,
        color: tuple[int, int, int],
        selection: np.ndarray | None = None,
    ) -> None:
        self.document = document
        self.layer = layer
        self.mode = mode
        self.before = layer.pixels.copy()
        height, width = self.before.shape[:2]
        self.alpha = np.zeros((height, width), dtype=np.uint8)
        self.selection = selection
        self.color = np.array(color, dtype=np.float32)
        self.radius = max(float(radius), 0.7)
        self._stamp = brush_stamp(int(round(self.radius)), int(hardness))
        self.opacity_byte = int(round(max(1, min(100, int(opacity))) * 255 / 100))
        self.spacing = max(1.0, self.radius * 0.25)
        self._last: tuple[float, float] | None = None
        self.dirty: tuple[int, int, int, int] | None = None
        self._call_rect: tuple[int, int, int, int] | None = None
        self.label = "Pincel" if mode == "brush" else "Borrador"

    # ------------------------------------------------------------------ trazo
    def stroke_to(self, x: float, y: float) -> tuple[int, int, int, int] | None:
        """Añade sellos interpolados hasta (x, y) y devuelve el rect modificado."""
        self._call_rect = None
        if self._last is None:
            self._stamp_at(x, y)
            self._last = (x, y)
            return self._call_rect

        start_x, start_y = self._last
        dx, dy = x - start_x, y - start_y
        distance = math.hypot(dx, dy)
        if distance < self.spacing * 0.5:
            return self._call_rect

        steps = max(1, int(math.ceil(distance / self.spacing)))
        for index in range(1, steps + 1):
            factor = index / steps
            self._stamp_at(start_x + dx * factor, start_y + dy * factor)
        self._last = (x, y)
        return self._call_rect

    def _stamp_at(self, center_x: float, center_y: float) -> None:
        height, width = self.before.shape[:2]
        radius = self._stamp.shape[0] // 2
        left = int(math.floor(center_x - radius))
        top = int(math.floor(center_y - radius))
        right = left + self._stamp.shape[1]
        bottom = top + self._stamp.shape[0]
        if right <= 0 or bottom <= 0 or left >= width or top >= height:
            return

        x0, y0 = max(left, 0), max(top, 0)
        x1, y1 = min(right, width), min(bottom, height)
        stamp = self._stamp[y0 - top : y1 - top, x0 - left : x1 - left]
        if self.selection is not None:
            clip = self.selection[y0:y1, x0:x1]
            if not clip.any():
                return
            stamp = stamp * clip

        scaled = (stamp.astype(np.uint16) * self.opacity_byte // 255).astype(np.uint8)
        region = self.alpha[y0:y1, x0:x1]
        np.maximum(region, scaled, out=region)
        self._compose(x0, y0, x1, y1)

        if self._call_rect is None:
            self._call_rect = (x0, y0, x1, y1)
        else:
            rx0, ry0, rx1, ry1 = self._call_rect
            self._call_rect = (min(rx0, x0), min(ry0, y0), max(rx1, x1), max(ry1, y1))
        if self.dirty is None:
            self.dirty = self._call_rect
        else:
            dx0, dy0, dx1, dy1 = self.dirty
            self.dirty = (min(dx0, x0), min(dy0, y0), max(dx1, x1), max(dy1, y1))

    def _compose(self, x0: int, y0: int, x1: int, y1: int) -> None:
        coverage = self.alpha[y0:y1, x0:x1].astype(np.float32) / 255.0
        target = self.layer.pixels[y0:y1, x0:x1]
        before = self.before[y0:y1, x0:x1]

        if self.mode == "eraser":
            keep = before[..., 3].astype(np.float32) * (1.0 - coverage)
            target[..., 3] = np.clip(keep, 0, 255).astype(np.uint8)
            return

        dst_alpha = before[..., 3].astype(np.float32) / 255.0
        out_alpha = coverage + dst_alpha * (1.0 - coverage)
        safe = np.maximum(out_alpha, 1e-6)
        rgb = (
            self.color[None, None, :] * coverage[..., None]
            + before[..., :3].astype(np.float32) * dst_alpha[..., None] * (1.0 - coverage[..., None])
        ) / safe[..., None]
        target[..., :3] = np.clip(rgb, 0, 255).astype(np.uint8)
        target[..., 3] = np.clip(out_alpha * 255.0, 0, 255).astype(np.uint8)

    def finish(self) -> bool:
        """Cierra el trazo y lo registra en el historial."""
        if self.dirty is None:
            return False
        x0, y0, x1, y1 = self.dirty
        before = self.before[y0:y1, x0:x1].copy()
        after = self.layer.pixels[y0:y1, x0:x1].copy()
        return self.document.commit_pixel_edit(
            self.layer, (x0, y0, x1 - x0, y1 - y0), before, after, self.label
        )


class BrushSession:
    """Base de los pinceles que recomponen su área desde una copia "antes"."""

    label = "Pincel"

    def __init__(
        self,
        document,
        layer,
        radius: float,
        hardness: int,
        opacity: int = 100,
        selection: np.ndarray | None = None,
    ) -> None:
        self.document = document
        self.layer = layer
        self.before = layer.pixels.copy()
        height, width = self.before.shape[:2]
        self.alpha = np.zeros((height, width), dtype=np.uint8)
        self.selection = selection
        self.radius = max(float(radius), 0.7)
        self._stamp = brush_stamp(int(round(self.radius)), int(hardness))
        self.opacity = max(0.0, min(1.0, float(opacity) / 100.0))
        self.spacing = max(1.0, self.radius * 0.25)
        self._last: tuple[float, float] | None = None
        self.dirty: tuple[int, int, int, int] | None = None
        self._call_rect: tuple[int, int, int, int] | None = None

    # ------------------------------------------------------------------ trazo
    def stroke_to(self, x: float, y: float) -> tuple[int, int, int, int] | None:
        self._call_rect = None
        if self._last is None:
            self._stamp_at(x, y)
            self._last = (x, y)
            return self._call_rect

        start_x, start_y = self._last
        dx, dy = x - start_x, y - start_y
        distance = math.hypot(dx, dy)
        if distance < self.spacing * 0.5:
            return self._call_rect

        steps = max(1, int(math.ceil(distance / self.spacing)))
        for index in range(1, steps + 1):
            factor = index / steps
            self._stamp_at(start_x + dx * factor, start_y + dy * factor)
        self._last = (x, y)
        return self._call_rect

    def _stamp_at(self, center_x: float, center_y: float) -> None:
        height, width = self.before.shape[:2]
        radius = self._stamp.shape[0] // 2
        left = int(math.floor(center_x - radius))
        top = int(math.floor(center_y - radius))
        right = left + self._stamp.shape[1]
        bottom = top + self._stamp.shape[0]
        if right <= 0 or bottom <= 0 or left >= width or top >= height:
            return

        x0, y0 = max(left, 0), max(top, 0)
        x1, y1 = min(right, width), min(bottom, height)
        stamp = self._stamp[y0 - top : y1 - top, x0 - left : x1 - left]
        if self.selection is not None:
            clip = self.selection[y0:y1, x0:x1]
            if not clip.any():
                return
            stamp = stamp * clip

        region = self.alpha[y0:y1, x0:x1]
        np.maximum(region, stamp, out=region)
        self._compose(x0, y0, x1, y1)

        if self._call_rect is None:
            self._call_rect = (x0, y0, x1, y1)
        else:
            rx0, ry0, rx1, ry1 = self._call_rect
            self._call_rect = (min(rx0, x0), min(ry0, y0), max(rx1, x1), max(ry1, y1))
        if self.dirty is None:
            self.dirty = self._call_rect
        else:
            dx0, dy0, dx1, dy1 = self.dirty
            self.dirty = (min(dx0, x0), min(dy0, y0), max(dx1, x1), max(dy1, y1))

    def _coverage(self, x0: int, y0: int, x1: int, y1: int) -> np.ndarray:
        return self.alpha[y0:y1, x0:x1].astype(np.float32) / 255.0 * self.opacity

    def _compose(self, x0: int, y0: int, x1: int, y1: int) -> None:  # pragma: no cover
        raise NotImplementedError

    def finish(self, label: str | None = None) -> bool:
        """Cierra el trazo y lo registra en el historial."""
        if self.dirty is None:
            return False
        x0, y0, x1, y1 = self.dirty
        before = self.before[y0:y1, x0:x1].copy()
        after = self.layer.pixels[y0:y1, x0:x1].copy()
        return self.document.commit_pixel_edit(
            self.layer,
            (x0, y0, x1 - x0, y1 - y0),
            before,
            after,
            label or self.label,
        )


class CloneStampSession(BrushSession):
    """Copia píxeles desde un punto de origen manteniendo el desplazamiento."""

    label = "Tampón de clonar"

    def __init__(
        self,
        document,
        layer,
        radius: float,
        hardness: int,
        opacity: int,
        offset: tuple[float, float],
        selection: np.ndarray | None = None,
    ) -> None:
        super().__init__(document, layer, radius, hardness, opacity, selection)
        self.offset = (float(offset[0]), float(offset[1]))

    def _compose(self, x0: int, y0: int, x1: int, y1: int) -> None:
        coverage = self._coverage(x0, y0, x1, y1)[..., None]
        height, width = self.before.shape[:2]
        offset_x = int(round(self.offset[0]))
        offset_y = int(round(self.offset[1]))

        source = np.zeros((y1 - y0, x1 - x0, 4), dtype=np.uint8)
        src_x0 = max(0, x0 + offset_x)
        src_y0 = max(0, y0 + offset_y)
        src_x1 = min(width, x1 + offset_x)
        src_y1 = min(height, y1 + offset_y)
        if src_x1 > src_x0 and src_y1 > src_y0:
            dst_x0 = src_x0 - offset_x - x0
            dst_y0 = src_y0 - offset_y - y0
            source[
                dst_y0 : dst_y0 + (src_y1 - src_y0),
                dst_x0 : dst_x0 + (src_x1 - src_x0),
            ] = self.before[src_y0:src_y1, src_x0:src_x1]

        target = self.layer.pixels[y0:y1, x0:x1]
        blended = target.astype(np.float32) * (1.0 - coverage) + source.astype(np.float32) * coverage
        self.layer.pixels[y0:y1, x0:x1] = np.clip(blended, 0, 255).astype(np.uint8)


class ToneStrokeSession(BrushSession):
    """Aclara, oscurece, desenfoca o enfoca de forma localizada."""

    def __init__(
        self,
        document,
        layer,
        mode: str,
        radius: float,
        hardness: int,
        strength: int,
        selection: np.ndarray | None = None,
    ) -> None:
        super().__init__(document, layer, radius, hardness, 100, selection)
        self.mode = mode
        self.amount = max(0.01, min(1.0, float(strength) / 100.0))
        self.label = {
            "dodge": "Sobreexponer",
            "burn": "Subexponer",
            "blur": "Desenfocar",
            "sharpen": "Enfocar",
        }.get(mode, "Retoque tonal")

    def _compose(self, x0: int, y0: int, x1: int, y1: int) -> None:
        coverage = self._coverage(x0, y0, x1, y1)
        base = self.before[y0:y1, x0:x1].astype(np.float32)
        target = self.layer.pixels[y0:y1, x0:x1]
        rgb = base[..., :3]

        if self.mode == "dodge":
            amount = coverage * self.amount * 0.55
            rgb = rgb + (255.0 - rgb) * amount[..., None]
        elif self.mode == "burn":
            amount = coverage * self.amount * 0.55
            rgb = rgb * (1.0 - amount[..., None])
        else:
            image = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8), "RGBA")
            blurred = np.asarray(image.filter(ImageFilter.GaussianBlur(3.0))).astype(np.float32)
            if self.mode == "sharpen":
                detail = rgb - blurred[..., :3]
                rgb = rgb + detail * (coverage * self.amount * 2.0)[..., None]
            else:
                blended = rgb * (1.0 - coverage[..., None]) + blurred[..., :3] * coverage[..., None]
                rgb = blended

        target[..., :3] = np.clip(rgb, 0, 255).astype(np.uint8)
        target[..., 3] = base[..., 3].astype(np.uint8)


class SpongeSession(BrushSession):
    """Esponja: satura o desatura zonas con pincel (Fase 9)."""

    def __init__(
        self,
        document,
        layer,
        mode: str,
        radius: float,
        hardness: int,
        flow: int,
        selection: np.ndarray | None = None,
    ) -> None:
        super().__init__(document, layer, radius, hardness, 100, selection)
        self.mode = "desaturate" if mode == "desaturate" else "saturate"
        self.amount = max(0.01, min(1.0, float(flow) / 100.0))
        self.label = "Esponja (saturar)" if self.mode == "saturate" else "Esponja (desaturar)"

    def _compose(self, x0: int, y0: int, x1: int, y1: int) -> None:
        coverage = self._coverage(x0, y0, x1, y1)
        base = self.before[y0:y1, x0:x1].astype(np.float32)
        target = self.layer.pixels[y0:y1, x0:x1]
        rgb = base[..., :3]
        gray = (
            rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114
        )[..., None]
        strength = coverage[..., None] * self.amount
        if self.mode == "saturate":
            factor = 1.0 + strength * 1.2
        else:
            factor = 1.0 - strength
        adjusted = gray + (rgb - gray) * factor
        target[..., :3] = np.clip(adjusted, 0, 255).astype(np.uint8)
        target[..., 3] = base[..., 3].astype(np.uint8)


class MaskStrokeSession(BrushSession):
    """Pinta la máscara de capa: negro oculta, blanco revela, gris atenúa."""

    label = "Pintar máscara"

    def __init__(
        self,
        document,
        layer,
        radius: float,
        hardness: int,
        opacity: int,
        value: int,
        selection: np.ndarray | None = None,
    ) -> None:
        super().__init__(document, layer, radius, hardness, opacity, selection)
        self.value = int(max(0, min(255, value)))
        self.before = layer.mask.copy() if layer.mask is not None else None

    def _compose(self, x0: int, y0: int, x1: int, y1: int) -> None:
        if self.layer.mask is None or self.before is None:
            return
        coverage = self._coverage(x0, y0, x1, y1)
        base = self.before[y0:y1, x0:x1].astype(np.float32)
        blended = base * (1.0 - coverage) + float(self.value) * coverage
        self.layer.mask[y0:y1, x0:x1] = np.clip(blended, 0, 255).astype(np.uint8)
        self.document.mask_changed.emit(self.layer)

    def finish(self, label: str | None = None) -> bool:
        if self.dirty is None or self.layer.mask is None or self.before is None:
            return False
        x0, y0, x1, y1 = self.dirty
        before = self.before[y0:y1, x0:x1].copy()
        after = self.layer.mask[y0:y1, x0:x1].copy()
        return self.document.commit_mask_edit(
            self.layer, (x0, y0, x1 - x0, y1 - y0), before, after, label or self.label
        )


def _similar_mask(pixels: np.ndarray, seed: np.ndarray, tolerance: int) -> np.ndarray:
    rgb = pixels[..., :3].astype(np.int16)
    alpha = pixels[..., 3].astype(np.int16)
    difference = np.abs(rgb - seed[:3].astype(np.int16)).max(axis=2)
    alpha_difference = np.abs(alpha - int(seed[3]))
    return (difference <= tolerance) & (alpha_difference <= tolerance)


def flood_mask(
    pixels: np.ndarray, x: int, y: int, tolerance: int, contiguous: bool = True
) -> np.ndarray:
    """Máscara de píxeles de color similar (contiguos o de toda la imagen)."""
    height, width = pixels.shape[:2]
    x = int(min(max(int(round(x)), 0), width - 1))
    y = int(min(max(int(round(y)), 0), height - 1))
    similar = _similar_mask(pixels, pixels[y, x], int(tolerance))
    if not contiguous:
        return similar

    mask = np.zeros((height, width), dtype=bool)
    if not similar[y, x]:
        return mask

    stack: list[tuple[int, int]] = [(x, y)]
    while stack:
        seed_x, seed_y = stack.pop()
        if mask[seed_y, seed_x] or not similar[seed_y, seed_x]:
            continue
        row = similar[seed_y]
        left = seed_x
        while left > 0 and row[left - 1]:
            left -= 1
        right = seed_x
        while right + 1 < width and row[right + 1]:
            right += 1
        mask[seed_y, left : right + 1] = True

        for neighbor in (seed_y - 1, seed_y + 1):
            if not 0 <= neighbor < height:
                continue
            segment = similar[neighbor, left : right + 1] & ~mask[neighbor, left : right + 1]
            if not segment.any():
                continue
            indices = np.flatnonzero(segment)
            starts = indices[np.concatenate(([True], np.diff(indices) > 1))]
            for start in starts:
                stack.append((left + int(start), neighbor))
    return mask


def fill_mask(pixels: np.ndarray, mask: np.ndarray, color: tuple[int, int, int]) -> None:
    pixels[mask] = np.array([color[0], color[1], color[2], 255], dtype=np.uint8)


def apply_linear_gradient(
    layer,
    start: tuple[float, float],
    end: tuple[float, float],
    color_a: tuple[int, int, int],
    color_b: tuple[int, int, int],
    opacity: int = 100,
    selection: np.ndarray | None = None,
) -> tuple[int, int, int, int] | None:
    """Compone un degradado lineal (en coordenadas locales de la capa)."""
    height, width = layer.pixels.shape[:2]
    dx = end[0] - start[0]
    dy = end[1] - start[1]
    length_squared = dx * dx + dy * dy
    if length_squared < 1e-6:
        return None

    if selection is not None:
        rows = np.flatnonzero(selection.any(axis=1))
        cols = np.flatnonzero(selection.any(axis=0))
        if rows.size == 0 or cols.size == 0:
            return None
        x0, x1 = int(cols[0]), int(cols[-1]) + 1
        y0, y1 = int(rows[0]), int(rows[-1]) + 1
        clip = selection[y0:y1, x0:x1]
    else:
        x0, y0, x1, y1 = 0, 0, width, height
        clip = None

    yy, xx = np.mgrid[y0:y1, x0:x1]
    factor = ((xx - start[0]) * dx + (yy - start[1]) * dy) / length_squared
    factor = np.clip(factor, 0.0, 1.0).astype(np.float32)

    coverage = np.full_like(factor, max(0.0, min(1.0, opacity / 100.0)), dtype=np.float32)
    if clip is not None:
        coverage *= clip.astype(np.float32)

    first = np.array(color_a, dtype=np.float32)
    second = np.array(color_b, dtype=np.float32)
    gradient = first + (second - first) * factor[..., None]

    target = layer.pixels[y0:y1, x0:x1]
    dst_alpha = target[..., 3].astype(np.float32) / 255.0
    out_alpha = coverage + dst_alpha * (1.0 - coverage)
    safe = np.maximum(out_alpha, 1e-6)
    rgb = (
        gradient * coverage[..., None]
        + target[..., :3].astype(np.float32) * dst_alpha[..., None] * (1.0 - coverage[..., None])
    ) / safe[..., None]

    target[..., :3] = np.clip(rgb, 0, 255).astype(np.uint8)
    target[..., 3] = np.clip(out_alpha * 255.0, 0, 255).astype(np.uint8)
    return x0, y0, x1 - x0, y1 - y0


def apply_radial_gradient(
    layer,
    center: tuple[float, float],
    edge: tuple[float, float],
    color_a: tuple[int, int, int],
    color_b: tuple[int, int, int],
    opacity: int = 100,
    selection: np.ndarray | None = None,
) -> tuple[int, int, int, int] | None:
    """Compone un degradado radial desde `center` hasta `edge`."""
    height, width = layer.pixels.shape[:2]
    radius = ((edge[0] - center[0]) ** 2 + (edge[1] - center[1]) ** 2) ** 0.5
    if radius < 1e-6:
        return None

    if selection is not None:
        rows = np.flatnonzero(selection.any(axis=1))
        cols = np.flatnonzero(selection.any(axis=0))
        if rows.size == 0 or cols.size == 0:
            return None
        x0, x1 = int(cols[0]), int(cols[-1]) + 1
        y0, y1 = int(rows[0]), int(rows[-1]) + 1
        clip = selection[y0:y1, x0:x1]
    else:
        x0, y0, x1, y1 = 0, 0, width, height
        clip = None

    yy, xx = np.mgrid[y0:y1, x0:x1]
    distance = np.sqrt((xx - center[0]) ** 2 + (yy - center[1]) ** 2)
    factor = np.clip(distance / radius, 0.0, 1.0).astype(np.float32)

    coverage = np.full_like(factor, max(0.0, min(1.0, opacity / 100.0)), dtype=np.float32)
    if clip is not None:
        coverage *= clip.astype(np.float32)

    first = np.array(color_a, dtype=np.float32)
    second = np.array(color_b, dtype=np.float32)
    gradient = first + (second - first) * factor[..., None]

    target = layer.pixels[y0:y1, x0:x1]
    dst_alpha = target[..., 3].astype(np.float32) / 255.0
    out_alpha = coverage + dst_alpha * (1.0 - coverage)
    safe = np.maximum(out_alpha, 1e-6)
    rgb = (
        gradient * coverage[..., None]
        + target[..., :3].astype(np.float32) * dst_alpha[..., None] * (1.0 - coverage[..., None])
    ) / safe[..., None]

    target[..., :3] = np.clip(rgb, 0, 255).astype(np.uint8)
    target[..., 3] = np.clip(out_alpha * 255.0, 0, 255).astype(np.uint8)
    return x0, y0, x1 - x0, y1 - y0
