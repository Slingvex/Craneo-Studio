"""Capas de ajuste no destructivas (Fase 9).

Una `AdjustmentLayer` no guarda una copia de la imagen: en cada composición
evalúa el resultado de las capas inferiores, aplica el ajuste pedido y mezcla el
resultado según su opacidad y su máscara de capa. Los píxeles originales de las
capas de abajo nunca se modifican.
"""

from __future__ import annotations

import copy

import numpy as np

from core.adjustments import apply_adjustment
from core.document import Layer

ADJUSTMENT_TYPES: tuple[tuple[str, str], ...] = (
    ("levels", "Niveles"),
    ("brightness", "Brillo y contraste"),
    ("hue", "Tono y saturación"),
    ("curves", "Curvas"),
)

ADJUSTMENT_LABELS: dict[str, str] = dict(ADJUSTMENT_TYPES)


def _identity_points() -> list[list[int]]:
    return [[0, 0], [64, 64], [128, 128], [192, 192], [255, 255]]


def default_params(adjustment: str) -> dict:
    """Parámetros iniciales neutros para cada tipo de ajuste."""
    if adjustment == "levels":
        return {"shadows": 0, "gamma": 100, "highlights": 255}
    if adjustment == "brightness":
        return {"brightness": 0, "contrast": 0}
    if adjustment == "hue":
        return {"hue": 0, "saturation": 0, "lightness": 0}
    if adjustment == "curves":
        channels = {name: [list(point) for point in _identity_points()] for name in ("rgb", "r", "g", "b")}
        return {"points": channels}
    return {}


class AdjustmentLayer(Layer):
    """Ajuste en vivo con máscara integrada (usa `Layer.mask`)."""

    kind = "adjustment"

    def __init__(
        self,
        name: str,
        adjustment: str = "brightness",
        params: dict | None = None,
        width: int = 1280,
        height: int = 720,
    ) -> None:
        super().__init__(
            name, np.zeros((max(1, int(height)), max(1, int(width)), 4), dtype=np.uint8)
        )
        self.adjustment = adjustment if adjustment in ADJUSTMENT_LABELS else "brightness"
        self.params = default_params(self.adjustment)
        if params:
            self.set_params(params)
        self._document = None
        self._cache_key = None
        self._cache = None

    # -------------------------------------------------------------- parámetros
    def set_adjustment(self, adjustment: str, params: dict | None = None) -> bool:
        if adjustment not in ADJUSTMENT_LABELS:
            return False
        changed = adjustment != self.adjustment
        self.adjustment = adjustment
        defaults = default_params(adjustment)
        merged = defaults
        if params:
            merged.update(params)
        if merged != self.params:
            changed = True
        self.params = merged
        self._cache_key = None
        return changed

    def set_params(self, params: dict) -> bool:
        changed = False
        for key, value in (params or {}).items():
            if isinstance(value, dict) and isinstance(self.params.get(key), dict):
                nested = dict(self.params[key])
                nested.update(value)
                value = nested
            if self.params.get(key) != value:
                self.params[key] = value
                changed = True
        if changed:
            self._cache_key = None
        return changed

    def params_copy(self) -> dict:
        return copy.deepcopy(self.params)

    # ------------------------------------------------------------- composición
    def adjusted(self, below: np.ndarray) -> np.ndarray:
        """Aplica el ajuste a un compuesto RGBA de las capas inferiores."""
        below = np.asarray(below, dtype=np.uint8)
        if below.ndim != 3 or below.shape[2] != 4:
            return np.array(below, dtype=np.uint8, copy=True)
        if below.shape[:2] != (self.height, self.width):
            # La capa de ajuste se crea del tamaño del lienzo; si el lienzo cambia,
            # se reevalúa igualmente sobre la imagen disponible.
            pass
        params = dict(self.params)
        if self.adjustment == "curves":
            points = params.get("points") or {}
            params["points"] = {
                key: [tuple(point) for point in value] for key, value in points.items()
            }
        return apply_adjustment(below, self.adjustment, **params)

    def render(self, below: np.ndarray) -> np.ndarray:
        """Mezcla ajuste y original según opacidad y máscara (salida RGBA)."""
        below = np.asarray(below, dtype=np.uint8)
        adjusted = self.adjusted(below)
        height, width = below.shape[:2]
        strength = np.full((height, width), max(0.0, min(1.0, self.opacity)), dtype=np.float32)
        if self.mask is not None:
            mask = self.mask
            if mask.shape != (height, width):
                from PIL import Image as PILImage

                mask = np.asarray(
                    PILImage.fromarray(mask, "L").resize((width, height), PILImage.Resampling.BILINEAR)
                )
            strength *= mask.astype(np.float32) / 255.0
        out = np.empty_like(below)
        blend = strength[..., None]
        out[..., :3] = (
            below[..., :3].astype(np.float32) * (1.0 - blend)
            + adjusted[..., :3].astype(np.float32) * blend
        ).astype(np.uint8)
        out[..., 3] = below[..., 3]
        return out

    def display_pixels(self) -> np.ndarray:
        """Vista previa: el resultado de ajustar el compuesto de abajo."""
        document = self._document
        if document is None:
            return super().display_pixels()
        below = document.composite_below(self)
        return self.render(np.asarray(below, dtype=np.uint8))

    @property
    def image(self):  # noqa: D401 - coherente con Layer.image
        from PIL import Image

        return Image.fromarray(np.ascontiguousarray(self.display_pixels()), "RGBA")
