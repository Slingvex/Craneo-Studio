"""Estilos de capa no destructivos de Craneo Studio.

Se calculan a partir del canal alfa de la capa: los efectos exteriores (sombra,
resplandor y contorno) se componen por debajo de los píxeles y las
superposiciones (color, degradado, resplandor interior y bisel) se pintan sobre
ellos sin modificar los datos originales de la capa.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageFilter


def parse_color(text: str) -> tuple[int, int, int]:
    """Convierte "#rgb"/"#rrggbb" en una tupla RGB."""
    raw = (text or "#000000").strip().lstrip("#")
    if len(raw) == 3:
        raw = "".join(channel * 2 for channel in raw)
    if len(raw) != 6:
        raw = "000000"
    try:
        return int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16)
    except ValueError:
        return 0, 0, 0


def color_to_hex(color) -> str:
    """Acepta QColor o tupla RGB y devuelve "#rrggbb"."""
    if isinstance(color, str):
        red, green, blue = parse_color(color)
        return f"#{red:02x}{green:02x}{blue:02x}"
    red, green, blue = int(color.red()), int(color.green()), int(color.blue())
    return f"#{red:02x}{green:02x}{blue:02x}"


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


@dataclass(frozen=True)
class StrokeEffect:
    """Contorno alrededor de la silueta de la capa."""

    enabled: bool = False
    width: int = 6
    color: str = "#ffffff"


@dataclass(frozen=True)
class ShadowEffect:
    """Sombra paralela con distancia, desenfoque y opacidad."""

    enabled: bool = False
    color: str = "#000000"
    opacity: int = 65
    distance_x: int = 10
    distance_y: int = 10
    blur: int = 8


@dataclass(frozen=True)
class GlowEffect:
    """Resplandor exterior de color neón."""

    enabled: bool = False
    color: str = "#4d8bd0"
    size: int = 14
    opacity: int = 85


@dataclass(frozen=True)
class InnerGlowEffect:
    """Aura hacia dentro de los bordes de la silueta."""

    enabled: bool = False
    color: str = "#ffe9a8"
    size: int = 12
    opacity: int = 80


@dataclass(frozen=True)
class ColorOverlayEffect:
    """Tiñe toda la silueta con un color sólido."""

    enabled: bool = False
    color: str = "#4d8bd0"
    opacity: int = 100


@dataclass(frozen=True)
class GradientOverlayEffect:
    """Degradado lineal de dos colores sobre la silueta."""

    enabled: bool = False
    color_a: str = "#ff5f6d"
    color_b: str = "#ffc371"
    angle: int = 90
    opacity: int = 100


@dataclass(frozen=True)
class BevelEffect:
    """Bisel y relieve simulando luz superior izquierda."""

    enabled: bool = False
    depth: int = 8
    soften: int = 4
    opacity: int = 75
    highlight: str = "#ffffff"
    shadow: str = "#000000"


@dataclass(frozen=True)
class LayerEffects:
    """Conjunto de efectos aplicados a una capa sin destruir sus píxeles."""

    stroke: StrokeEffect = field(default_factory=StrokeEffect)
    shadow: ShadowEffect = field(default_factory=ShadowEffect)
    glow: GlowEffect = field(default_factory=GlowEffect)
    inner_glow: InnerGlowEffect = field(default_factory=InnerGlowEffect)
    color_overlay: ColorOverlayEffect = field(default_factory=ColorOverlayEffect)
    gradient_overlay: GradientOverlayEffect = field(default_factory=GradientOverlayEffect)
    bevel: BevelEffect = field(default_factory=BevelEffect)

    @property
    def is_empty(self) -> bool:
        return not any(
            (
                self.stroke.enabled,
                self.shadow.enabled,
                self.glow.enabled,
                self.inner_glow.enabled,
                self.color_overlay.enabled,
                self.gradient_overlay.enabled,
                self.bevel.enabled,
            )
        )

    def labels(self) -> list[str]:
        names = []
        if self.stroke.enabled:
            names.append("Contorno")
        if self.shadow.enabled:
            names.append("Sombra")
        if self.glow.enabled:
            names.append("Resplandor")
        if self.inner_glow.enabled:
            names.append("Resplandor interior")
        if self.color_overlay.enabled:
            names.append("Superposición de color")
        if self.gradient_overlay.enabled:
            names.append("Superposición de degradado")
        if self.bevel.enabled:
            names.append("Bisel y relieve")
        return names

    def padding(self) -> int:
        """Píxeles necesarios alrededor de la capa para dibujar los efectos."""
        pad = 0
        if self.stroke.enabled:
            pad = max(pad, int(self.stroke.width))
        if self.glow.enabled:
            pad = max(pad, int(math.ceil(self.glow.size * 3)))
        if self.shadow.enabled:
            spread = max(abs(self.shadow.distance_x), abs(self.shadow.distance_y))
            pad = max(pad, int(math.ceil(self.shadow.blur * 3)) + spread)
        return pad + 2 if pad else 0


def dilate(mask: np.ndarray, radius: int) -> np.ndarray:
    """Dilata una máscara uint8 con un núcleo cuadrado (ventana deslizante)."""
    radius = int(radius)
    if radius <= 0:
        return mask
    height, width = mask.shape
    kernel = radius * 2 + 1
    padded = np.pad(mask, ((0, 0), (radius, radius)), constant_values=0)
    horizontal = np.lib.stride_tricks.sliding_window_view(padded, kernel, axis=1).max(axis=-1)
    padded = np.pad(horizontal, ((radius, radius), (0, 0)), constant_values=0)
    vertical = np.lib.stride_tricks.sliding_window_view(padded, kernel, axis=0).max(axis=-1)
    return vertical.reshape(height, width).astype(np.uint8)


def erode(mask: np.ndarray, radius: int) -> np.ndarray:
    """Erosiona una máscara uint8 (inverso de dilatar el fondo)."""
    radius = int(radius)
    if radius <= 0:
        return mask
    inverted = 255 - mask
    grown = dilate(inverted, radius)
    return (255 - grown).astype(np.uint8)


def gaussian_blur(mask: np.ndarray, radius: float) -> np.ndarray:
    if radius <= 0:
        return mask
    blurred = Image.fromarray(mask).filter(ImageFilter.GaussianBlur(float(radius)))
    return np.asarray(blurred)


def shifted(mask: np.ndarray, dx: int, dy: int) -> np.ndarray:
    dx, dy = int(dx), int(dy)
    if dx == 0 and dy == 0:
        return mask
    height, width = mask.shape
    result = np.zeros_like(mask)
    src_x0, src_y0 = max(0, -dx), max(0, -dy)
    dst_x0, dst_y0 = max(0, dx), max(0, dy)
    span_x = min(width - src_x0, width - dst_x0)
    span_y = min(height - src_y0, height - dst_y0)
    if span_x <= 0 or span_y <= 0:
        return result
    result[dst_y0 : dst_y0 + span_y, dst_x0 : dst_x0 + span_x] = mask[
        src_y0 : src_y0 + span_y, src_x0 : src_x0 + span_x
    ]
    return result


def _tinted(mask: np.ndarray, color: str, opacity: float = 1.0) -> Image.Image:
    red, green, blue = parse_color(color)
    rgba = np.zeros(mask.shape + (4,), dtype=np.uint8)
    rgba[..., 0] = red
    rgba[..., 1] = green
    rgba[..., 2] = blue
    alpha = mask.astype(np.float32) * _clamp01(opacity)
    rgba[..., 3] = np.clip(alpha, 0.0, 255.0).astype(np.uint8)
    return Image.fromarray(rgba)


def _gradient(values: np.ndarray, color_a: str, color_b: str) -> np.ndarray:
    first = np.array(parse_color(color_a), dtype=np.float32)
    second = np.array(parse_color(color_b), dtype=np.float32)
    return first + (second - first) * values[..., None]


def _overlay_rgb(canvas: np.ndarray, effects: LayerEffects) -> np.ndarray:
    """Aplica superposiciones de color y degradado sobre la silueta."""
    rgb = canvas[..., :3].astype(np.float32)
    height, width = canvas.shape[:2]

    overlay = effects.color_overlay
    if overlay.enabled and overlay.opacity > 0:
        amount = _clamp01(overlay.opacity / 100.0)
        color = np.array(parse_color(overlay.color), dtype=np.float32)
        rgb = rgb * (1.0 - amount) + color * amount

    gradient = effects.gradient_overlay
    if gradient.enabled and gradient.opacity > 0 and height and width:
        angle = math.radians(float(gradient.angle))
        dx, dy = math.cos(angle), math.sin(angle)
        yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
        projection = xx * dx + yy * dy
        low, high = float(projection.min()), float(projection.max())
        factor = (projection - low) / max(high - low, 1e-6)
        colors = _gradient(factor, gradient.color_a, gradient.color_b)
        amount = _clamp01(gradient.opacity / 100.0)
        rgb = rgb * (1.0 - amount) + colors * amount

    return np.clip(rgb, 0, 255)


def render_layer_effects(
    pixels: np.ndarray,
    effects: LayerEffects,
    padding: int | None = None,
) -> np.ndarray:
    """Devuelve RGBA (con relleno) con los efectos aplicados a la capa."""
    if effects is None or effects.is_empty:
        return pixels

    pad = effects.padding() if padding is None else max(0, int(padding))
    height, width = pixels.shape[:2]
    canvas = np.zeros((height + pad * 2, width + pad * 2, 4), dtype=np.uint8)
    canvas[pad : pad + height, pad : pad + width] = pixels
    alpha = canvas[..., 3]

    out = Image.new("RGBA", (width + pad * 2, height + pad * 2), (0, 0, 0, 0))

    shadow = effects.shadow
    if shadow.enabled:
        mask = shifted(alpha, shadow.distance_x, shadow.distance_y)
        mask = gaussian_blur(mask, shadow.blur)
        out = Image.alpha_composite(
            out, _tinted(mask, shadow.color, shadow.opacity / 100.0)
        )

    glow = effects.glow
    if glow.enabled and glow.size > 0:
        mask = gaussian_blur(alpha, glow.size)
        out = Image.alpha_composite(out, _tinted(mask, glow.color, glow.opacity / 100.0))

    stroke = effects.stroke
    if stroke.enabled and stroke.width > 0:
        grown = dilate(alpha, int(stroke.width))
        ring = np.clip(grown.astype(np.int16) - alpha.astype(np.int16), 0, 255).astype(np.uint8)
        out = Image.alpha_composite(out, _tinted(ring, stroke.color))

    # ------------------------------------------------- arte sobre la silueta
    art = canvas.copy()
    art[..., :3] = _overlay_rgb(canvas, effects)
    top = Image.fromarray(art)

    inner = effects.inner_glow
    if inner.enabled and inner.size > 0:
        # El fondo fuera de la capa cuenta como transparente: se rellena para
        # que la erosión recorte el borde de la silueta y no el del array.
        size = max(1, int(inner.size))
        padded_alpha = np.pad(alpha, size, constant_values=0)
        hollow = erode(padded_alpha, size)[size:-size, size:-size]
        ring = np.clip(alpha.astype(np.int16) - hollow.astype(np.int16), 0, 255).astype(np.uint8)
        ring = gaussian_blur(ring, max(0.6, inner.size / 3.0))
        ring = np.clip(
            ring.astype(np.float32) * alpha.astype(np.float32) / 255.0, 0, 255
        ).astype(np.uint8)
        top = Image.alpha_composite(top, _tinted(ring, inner.color, inner.opacity / 100.0))

    bevel = effects.bevel
    if bevel.enabled and bevel.depth > 0:
        depth = int(bevel.depth)
        soften = max(0.0, float(bevel.soften))
        scale = _clamp01(bevel.opacity / 100.0)
        base = alpha.astype(np.int16)

        light = base - shifted(alpha, depth, depth).astype(np.int16)
        light = np.clip(light, 0, 255).astype(np.uint8)
        light = gaussian_blur(light, soften)
        shade = base - shifted(alpha, -depth, -depth).astype(np.int16)
        shade = np.clip(shade, 0, 255).astype(np.uint8)
        shade = gaussian_blur(shade, soften)

        top = Image.alpha_composite(
            top, _tinted(light, bevel.highlight, 0.9 * scale)
        )
        top = Image.alpha_composite(top, _tinted(shade, bevel.shadow, 0.7 * scale))

    out = Image.alpha_composite(out, top)
    return np.asarray(out).copy()
