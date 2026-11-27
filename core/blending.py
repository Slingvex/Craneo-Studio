"""Modos de fusión de capas de Craneo Studio.

La composición definitiva (exportación, cuentagotas, varita) se calcula en
NumPy/Pillow con la fórmula del estándar de composición (W3C), de modo que una
capa semitransparente sobre fondo transparente no se oscurezca.
"""

from __future__ import annotations

import numpy as np
from PIL import Image

# (clave, etiqueta visible)
BLEND_MODES: tuple[tuple[str, str], ...] = (
    ("normal", "Normal"),
    ("multiply", "Multiplicar"),
    ("screen", "Trama"),
    ("overlay", "Superponer"),
    ("soft_light", "Luz suave"),
)

BLEND_LABELS: dict[str, str] = dict(BLEND_MODES)


def blend_channels(base: np.ndarray, top: np.ndarray, mode: str) -> np.ndarray:
    """Función de mezcla B(Cb, Cs) sobre canales normalizados (0..1)."""
    if mode == "multiply":
        return base * top
    if mode == "screen":
        return base + top - base * top
    if mode == "overlay":
        return np.where(
            base <= 0.5,
            2.0 * base * top,
            1.0 - 2.0 * (1.0 - base) * (1.0 - top),
        )
    if mode == "soft_light":
        dark = ((16.0 * base - 12.0) * base + 4.0) * base
        soft = np.where(base <= 0.25, dark, np.sqrt(np.maximum(base, 0.0)))
        return np.where(
            top <= 0.5,
            base - (1.0 - 2.0 * top) * base * (1.0 - base),
            base + (2.0 * top - 1.0) * (soft - base),
        )
    return top


def _alpha_bounds(alpha: np.ndarray) -> tuple[int, int, int, int] | None:
    rows = np.flatnonzero(alpha.any(axis=1))
    if rows.size == 0:
        return None
    cols = np.flatnonzero(alpha.any(axis=0))
    y0, y1 = int(rows[0]), int(rows[-1]) + 1
    x0, x1 = int(cols[0]), int(cols[-1]) + 1
    return x0, y0, x1, y1


def _blend_numpy(base: np.ndarray, top: np.ndarray, mode: str) -> np.ndarray:
    backdrop = base.astype(np.float32) / 255.0
    source = top.astype(np.float32) / 255.0
    source_alpha = source[..., 3:4]
    base_alpha = backdrop[..., 3:4]
    mixed = blend_channels(backdrop[..., :3], source[..., :3], mode)

    out_alpha = source_alpha + base_alpha * (1.0 - source_alpha)
    safe = np.maximum(out_alpha, 1e-6)
    colour = (
        (1.0 - base_alpha) * source_alpha * source[..., :3]
        + base_alpha * source_alpha * mixed
        + (1.0 - source_alpha) * base_alpha * backdrop[..., :3]
    ) / safe
    result = np.concatenate([colour, out_alpha], axis=-1)
    return np.clip(result * 255.0 + 0.5, 0.0, 255.0).astype(np.uint8)


def composite_rgba(
    base: np.ndarray,
    top: np.ndarray,
    mode: str = "normal",
    opacity: float = 1.0,
) -> np.ndarray:
    """Compone `top` sobre `base` (ambos RGBA uint8 del mismo tamaño) en sitio."""
    if opacity <= 0.001:
        return base
    top_alpha = top[..., 3]
    bounds = _alpha_bounds(top_alpha)
    if bounds is None:
        return base
    x0, y0, x1, y1 = bounds
    source = top[y0:y1, x0:x1]
    if opacity < 0.999:
        source = source.copy()
        source[..., 3] = (source[..., 3].astype(np.float32) * opacity).astype(np.uint8)
    backdrop = base[y0:y1, x0:x1]
    if mode in ("normal", "", None):
        merged = np.asarray(
            Image.alpha_composite(Image.fromarray(backdrop), Image.fromarray(source))
        )
    else:
        merged = _blend_numpy(backdrop, source, mode)
    base[y0:y1, x0:x1] = merged
    return base
