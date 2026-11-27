"""Ajustes de color y filtros de Craneo Studio (NumPy + Pillow).

Todas las funciones reciben y devuelven arrays RGBA uint8 del mismo tamaño, de
modo que el diálogo de ajustes puede previsualizar en vivo sobre la capa y el
canal alfa nunca se pierde.
"""

from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageFilter

ADJUST_LABELS: dict[str, str] = {
    "brightness": "Brillo y contraste",
    "hue": "Tono, saturación y luminosidad",
    "levels": "Niveles",
    "curves": "Curvas",
    "blur": "Desenfoque gaussiano",
    "motion": "Desenfoque de movimiento",
    "sharpen": "Enfocar",
    "mosaic": "Pixelar (mosaico)",
    "grayscale": "Blanco y negro",
    "invert": "Invertir colores",
}

# Ajustes que no necesitan controles (se aplican con un clic).
SIMPLE_ADJUSTMENTS = ("grayscale", "invert")


def _with_rgb(pixels: np.ndarray, rgb: np.ndarray) -> np.ndarray:
    out = np.array(pixels, dtype=np.uint8, copy=True)
    out[..., :3] = np.clip(rgb, 0, 255).astype(np.uint8)
    return out


def brightness_contrast(
    pixels: np.ndarray, brightness: int = 0, contrast: int = 0
) -> np.ndarray:
    """Ajusta brillo (-100..100) y contraste (-100..100)."""
    rgb = pixels[..., :3].astype(np.float32)
    offset = float(np.clip(brightness, -100, 100)) * 2.55
    amount = float(np.clip(contrast, -100, 100)) * 2.55
    factor = (259.0 * (amount + 255.0)) / (255.0 * (259.0 - amount))
    return _with_rgb(pixels, (rgb - 128.0) * factor + 128.0 + offset)


def hue_saturation(
    pixels: np.ndarray,
    hue: int = 0,
    saturation: int = 0,
    lightness: int = 0,
) -> np.ndarray:
    """Rota el tono (-180..180°) y escala saturación y luminosidad (-100..100)."""
    rgb = Image.fromarray(np.ascontiguousarray(pixels[..., :3]), "RGB")
    hsv = np.asarray(rgb.convert("HSV")).astype(np.float32)

    hsv[..., 0] = (hsv[..., 0] + float(hue) / 360.0 * 255.0) % 255.0
    hsv[..., 1] = np.clip(hsv[..., 1] * (1.0 + float(saturation) / 100.0), 0.0, 255.0)
    hsv[..., 2] = np.clip(hsv[..., 2] * (1.0 + float(lightness) / 100.0), 0.0, 255.0)

    shifted = Image.fromarray(hsv.astype(np.uint8), "HSV").convert("RGB")
    return _with_rgb(pixels, np.asarray(shifted).astype(np.float32))


def levels(
    pixels: np.ndarray,
    shadows: int = 0,
    gamma: int = 100,
    highlights: int = 255,
) -> np.ndarray:
    """Niveles: punto negro, gamma de medios tonos y punto blanco."""
    black = float(np.clip(shadows, 0, 254))
    white = float(np.clip(highlights, 1, 255))
    if white <= black:
        white = min(255.0, black + 1.0)
    exponent = max(0.02, float(gamma) / 100.0)
    rgb = np.clip((pixels[..., :3].astype(np.float32) - black) / (white - black), 0.0, 1.0)
    rgb = np.power(rgb, 1.0 / exponent) * 255.0
    return _with_rgb(pixels, rgb)


def _curve_lut(points: list[tuple[float, float]]) -> np.ndarray:
    """Tabla de 256 valores interpolando los puntos de control de una curva."""
    cleaned = sorted({(float(x), float(y)) for x, y in points})
    if not cleaned:
        return np.arange(256, dtype=np.float32)
    if cleaned[0][0] > 0.0:
        cleaned.insert(0, (0.0, cleaned[0][1]))
    if cleaned[-1][0] < 255.0:
        cleaned.append((255.0, cleaned[-1][1]))
    xs = np.array([point[0] for point in cleaned], dtype=np.float32)
    ys = np.array([point[1] for point in cleaned], dtype=np.float32)
    lut = np.interp(np.arange(256, dtype=np.float32), xs, ys)
    return np.clip(lut, 0.0, 255.0)


def curves(
    pixels: np.ndarray,
    points: dict[str, list[tuple[float, float]]] | None = None,
) -> np.ndarray:
    """Curvas por canal (RGB compuesto, R, G y B) con interpolación por puntos."""
    points = points or {}
    out = np.array(pixels, dtype=np.uint8, copy=True)
    master = _curve_lut(points.get("rgb", [(0, 0), (255, 255)]))
    indices = np.clip(pixels[..., 0], 0, 255).astype(np.uint8)
    for channel, key in ((0, "r"), (1, "g"), (2, "b")):
        lut = _curve_lut(points.get(key, [(0, 0), (255, 255)]))
        values = lut[np.clip(pixels[..., channel], 0, 255).astype(np.uint8)]
        out[..., channel] = np.clip(master[values.astype(np.uint8)], 0, 255).astype(np.uint8)
    out[..., 3] = pixels[..., 3]
    return out


def _shift(array: np.ndarray, dx: int, dy: int) -> np.ndarray:
    """Desplaza un array sin envolver (rellena con ceros)."""
    height, width = array.shape[:2]
    out = np.zeros_like(array)
    src_x0, src_y0 = max(0, -dx), max(0, -dy)
    dst_x0, dst_y0 = max(0, dx), max(0, dy)
    span_x = min(width - src_x0, width - dst_x0)
    span_y = min(height - src_y0, height - dst_y0)
    if span_x <= 0 or span_y <= 0:
        return out
    out[dst_y0 : dst_y0 + span_y, dst_x0 : dst_x0 + span_x] = array[
        src_y0 : src_y0 + span_y, src_x0 : src_x0 + span_x
    ]
    return out


def gaussian_blur(pixels: np.ndarray, radius: float = 0.0) -> np.ndarray:
    """Desenfoca en espacio premultiplicado para no arrastrar halos transparentes."""
    radius = max(0.0, float(radius))
    if radius < 0.25:
        return np.array(pixels, dtype=np.uint8, copy=True)

    alpha = pixels[..., 3:4].astype(np.float32) / 255.0
    premultiplied = np.concatenate(
        [pixels[..., :3].astype(np.float32) * alpha, pixels[..., 3:4].astype(np.float32)],
        axis=2,
    )
    image = Image.fromarray(np.clip(premultiplied, 0, 255).astype(np.uint8), "RGBA")
    blurred = np.asarray(image.filter(ImageFilter.GaussianBlur(radius))).astype(np.float32)

    out_alpha = blurred[..., 3:4]
    safe = np.maximum(out_alpha / 255.0, 1.0 / 255.0)
    rgb = blurred[..., :3] / safe
    out = np.concatenate([np.clip(rgb, 0, 255), out_alpha], axis=2)
    return np.clip(out, 0, 255).astype(np.uint8)


def motion_blur(pixels: np.ndarray, angle: int = 0, distance: int = 12) -> np.ndarray:
    """Desenfoque direccional: promedia copias desplazadas a lo largo del ángulo."""
    steps = int(np.clip(distance, 0, 60))
    if steps < 1:
        return np.array(pixels, dtype=np.uint8, copy=True)

    alpha = pixels[..., 3:4].astype(np.float32) / 255.0
    premultiplied = np.concatenate(
        [pixels[..., :3].astype(np.float32) * alpha, pixels[..., 3:4].astype(np.float32)],
        axis=2,
    )
    radians = math.radians(float(angle))
    dx, dy = math.cos(radians), math.sin(radians)

    # Muestras repartidas por la distancia: el coste se mantiene acotado y el
    # resultado es equivalente a promediar desplazamientos de medio píxel.
    count = max(1, min(steps, 16))
    total = np.zeros_like(premultiplied)
    samples = count * 2 + 1
    for index in range(samples):
        offset = -steps / 2.0 + index * (steps / count)
        total += _shift(premultiplied, int(round(dx * offset)), int(round(dy * offset)))
    average = total / float(samples)

    out_alpha = average[..., 3:4]
    safe = np.maximum(out_alpha / 255.0, 1.0 / 255.0)
    rgb = average[..., :3] / safe
    out = np.concatenate([np.clip(rgb, 0, 255), out_alpha], axis=2)
    return np.clip(out, 0, 255).astype(np.uint8)


def sharpen(pixels: np.ndarray, amount: int = 80) -> np.ndarray:
    """Enfoca con máscara de desenfoque (unsharp mask) sin tocar el alfa."""
    strength = max(0.0, float(amount)) / 100.0
    if strength <= 0.0:
        return np.array(pixels, dtype=np.uint8, copy=True)
    blurred = gaussian_blur(pixels, 1.6).astype(np.float32)
    original = pixels[..., :3].astype(np.float32)
    detail = original - blurred[..., :3]
    return _with_rgb(pixels, original + detail * strength)


def mosaic(pixels: np.ndarray, block: int = 8) -> np.ndarray:
    """Pixelado por bloques que conserva el alfa suavizado de la capa."""
    size = int(np.clip(block, 1, 128))
    if size <= 1:
        return np.array(pixels, dtype=np.uint8, copy=True)

    height, width = pixels.shape[:2]
    rows = max(1, math.ceil(height / size))
    cols = max(1, math.ceil(width / size))
    pad_h, pad_w = rows * size, cols * size
    padded = np.zeros((pad_h, pad_w, 4), dtype=np.float32)
    padded[:height, :width] = pixels
    count = np.zeros((rows, cols), dtype=np.float32)
    sums = np.zeros((rows, cols, 3), dtype=np.float32)
    alpha_sums = np.zeros((rows, cols), dtype=np.float32)

    for row in range(size):
        for col in range(size):
            chunk = padded[row::size, col::size]
            count += 1.0
            sums += chunk[..., :3]
            alpha_sums += chunk[..., 3]

    means = sums / count[..., None]
    mean_alpha = alpha_sums / count
    small = np.concatenate([means, mean_alpha[..., None]], axis=2)
    small = np.clip(small, 0, 255).astype(np.uint8)

    image = Image.fromarray(small, "RGBA").resize((pad_w, pad_h), Image.Resampling.NEAREST)
    out = np.asarray(image).copy()[:height, :width]

    # Conserva la transparencia original: el mosaico solo redefine el color.
    out[..., 3] = pixels[..., 3]
    out[pixels[..., 3] == 0, :3] = 0
    return out


def grayscale(pixels: np.ndarray) -> np.ndarray:
    """Convierte a escala de grises con luminancia Rec. 601."""
    rgb = pixels[..., :3].astype(np.float32)
    luma = rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114
    out = np.array(pixels, dtype=np.uint8, copy=True)
    out[..., 0] = out[..., 1] = out[..., 2] = np.clip(luma, 0, 255).astype(np.uint8)
    return out


def invert(pixels: np.ndarray) -> np.ndarray:
    """Invierte los colores conservando la transparencia."""
    out = np.array(pixels, dtype=np.uint8, copy=True)
    out[..., :3] = 255 - out[..., :3]
    return out


def luminance_histogram(pixels: np.ndarray) -> np.ndarray:
    """Histograma de 256 niveles de la luminancia de los píxeles opacos."""
    rgb = pixels[..., :3].astype(np.float32)
    luma = rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114
    values = np.clip(luma, 0, 255).astype(np.uint8)
    weights = (pixels[..., 3] > 0)
    if not weights.any():
        return np.zeros(256, dtype=np.int64)
    return np.bincount(values[weights].ravel(), minlength=256)


def apply_adjustment(pixels: np.ndarray, mode: str, **params) -> np.ndarray:
    """Aplica el ajuste `mode` con los parámetros dados."""
    if mode == "brightness":
        return brightness_contrast(
            pixels,
            int(params.get("brightness", 0)),
            int(params.get("contrast", 0)),
        )
    if mode == "hue":
        return hue_saturation(
            pixels,
            int(params.get("hue", 0)),
            int(params.get("saturation", 0)),
            int(params.get("lightness", 0)),
        )
    if mode == "levels":
        return levels(
            pixels,
            int(params.get("shadows", 0)),
            int(params.get("gamma", 100)),
            int(params.get("highlights", 255)),
        )
    if mode == "curves":
        return curves(pixels, params.get("points"))
    if mode == "blur":
        return gaussian_blur(pixels, float(params.get("radius", 0)))
    if mode == "motion":
        return motion_blur(
            pixels,
            int(params.get("angle", 0)),
            int(params.get("distance", 12)),
        )
    if mode == "sharpen":
        return sharpen(pixels, int(params.get("amount", 80)))
    if mode == "mosaic":
        return mosaic(pixels, int(params.get("block", 8)))
    if mode == "grayscale":
        return grayscale(pixels)
    if mode == "invert":
        return invert(pixels)
    raise ValueError(f"Ajuste desconocido: {mode}")
