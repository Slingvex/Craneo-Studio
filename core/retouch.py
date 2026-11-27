"""Retoque de Craneo Studio: corrector puntual y recorte de fondo.

El corrector rellena una máscara difundiendo los colores vecinos (sin
dependencias externas), y "Quitar fondo" propaga un relleno por inundación
desde los bordes de la capa con tolerancia ajustable.
"""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from core.painting import flood_mask


def stroke_mask(
    width: int,
    height: int,
    points: list[tuple[float, float]],
    radius: float,
) -> np.ndarray:
    """Máscara de un trazo libre con extremos redondeados."""
    mask = Image.new("L", (max(1, int(width)), max(1, int(height))), 0)
    if not points:
        return np.zeros((int(height), int(width)), dtype=bool)
    draw = ImageDraw.Draw(mask)
    span = max(1, int(round(float(radius) * 2.0)))
    if len(points) > 1:
        draw.line(
            [(float(x), float(y)) for x, y in points],
            fill=255,
            width=span,
            joint="curve",
        )
    dot = max(0.8, float(radius))
    for x, y in points:
        draw.ellipse([x - dot, y - dot, x + dot, y + dot], fill=255)
    return np.asarray(mask) > 127


def heal_pixels(pixels: np.ndarray, mask: np.ndarray, feather: float = 1.4) -> np.ndarray:
    """Sustituye los píxeles de `mask` interpolando los colores de alrededor."""
    mask = np.asarray(mask, dtype=bool)
    if mask.shape != pixels.shape[:2] or not mask.any():
        return np.array(pixels, dtype=np.uint8, copy=True)

    height, width = mask.shape
    rows = np.flatnonzero(mask.any(axis=1))
    cols = np.flatnonzero(mask.any(axis=0))
    margin = 8
    y0 = max(0, int(rows[0]) - margin)
    y1 = min(height, int(rows[-1]) + 1 + margin)
    x0 = max(0, int(cols[0]) - margin)
    x1 = min(width, int(cols[-1]) + 1 + margin)

    target = pixels[y0:y1, x0:x1]
    region = mask[y0:y1, x0:x1]
    colors = target[..., :3].astype(np.float32) * (~region)[..., None]
    weights = (~region).astype(np.float32)
    if weights.sum() <= 0:
        return np.array(pixels, dtype=np.uint8, copy=True)

    # Difusión discreta desde los píxeles conocidos hacia el hueco.
    radius = max(1, max(region.shape[0], region.shape[1]))
    for _ in range(int(radius) + 2):
        if weights.min() > 0:
            break
        padded_w = np.pad(weights, 1)
        padded_c = np.pad(colors, ((1, 1), (1, 1), (0, 0)))
        sum_w = (
            padded_w[:-2, 1:-1]
            + padded_w[2:, 1:-1]
            + padded_w[1:-1, :-2]
            + padded_w[1:-1, 2:]
        )
        sum_c = (
            padded_c[:-2, 1:-1]
            + padded_c[2:, 1:-1]
            + padded_c[1:-1, :-2]
            + padded_c[1:-1, 2:]
        )
        fill = (weights <= 0) & (sum_w > 0)
        if not fill.any():
            break
        colors[fill] = sum_c[fill] / sum_w[fill][:, None]
        weights[fill] = 1.0

    filled = colors / np.maximum(weights, 1e-6)[..., None]
    smooth = np.asarray(
        Image.fromarray(np.clip(filled, 0, 255).astype(np.uint8), "RGB").filter(
            ImageFilter.GaussianBlur(1.2)
        )
    ).astype(np.float32)

    soft = np.asarray(
        Image.fromarray((region * 255).astype(np.uint8)).filter(
            ImageFilter.GaussianBlur(float(feather))
        )
    ).astype(np.float32) / 255.0
    blend = soft[..., None]

    out = np.array(pixels, dtype=np.uint8, copy=True)
    patch = target[..., :3].astype(np.float32) * (1.0 - blend) + smooth * blend
    out[y0:y1, x0:x1, :3] = np.clip(patch, 0, 255).astype(np.uint8)
    return out


def background_mask(pixels: np.ndarray, tolerance: int = 32) -> np.ndarray:
    """Fondo conectado a los bordes de la capa (sujeto principal protegido)."""
    height, width = pixels.shape[:2]
    if height < 2 or width < 2:
        return np.zeros((height, width), dtype=bool)

    seeds = [
        (0, 0),
        (width - 1, 0),
        (0, height - 1),
        (width - 1, height - 1),
        (width // 2, 0),
        (width // 2, height - 1),
        (0, height // 2),
        (width - 1, height // 2),
    ]
    mask = np.zeros((height, width), dtype=bool)
    for x, y in seeds:
        if mask[y, x]:
            continue
        if pixels[y, x, 3] == 0:
            mask[y, x] = True
            continue
        mask |= flood_mask(pixels, x, y, int(tolerance))
    return mask


def remove_background(
    pixels: np.ndarray, tolerance: int = 32, feather: float = 1.4
) -> tuple[np.ndarray, np.ndarray]:
    """Devuelve (píxeles con fondo transparente, máscara del fondo)."""
    mask = background_mask(pixels, tolerance)
    out = np.array(pixels, dtype=np.uint8, copy=True)
    if not mask.any():
        return out, mask

    if feather > 0.05:
        soft = np.asarray(
            Image.fromarray((mask * 255).astype(np.uint8)).filter(
                ImageFilter.GaussianBlur(float(feather))
            )
        ).astype(np.float32) / 255.0
    else:
        soft = mask.astype(np.float32)

    out[..., 3] = np.clip(
        out[..., 3].astype(np.float32) * (1.0 - soft), 0, 255
    ).astype(np.uint8)
    return out, mask
