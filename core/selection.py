"""Selecciones basadas en máscaras NumPy."""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw


class Selection:
    """Máscara booleana del tamaño del lienzo con contorno opcional."""

    def __init__(self, mask: np.ndarray, outline: list[tuple[float, float]] | None = None) -> None:
        self.mask = np.ascontiguousarray(mask.astype(bool))
        self.outline = outline
        self.count = int(np.count_nonzero(self.mask))
        self._bounds = self._compute_bounds()

    def _compute_bounds(self) -> tuple[int, int, int, int] | None:
        if self.count == 0:
            return None
        rows = np.flatnonzero(self.mask.any(axis=1))
        cols = np.flatnonzero(self.mask.any(axis=0))
        x0, x1 = int(cols[0]), int(cols[-1]) + 1
        y0, y1 = int(rows[0]), int(rows[-1]) + 1
        return x0, y0, x1 - x0, y1 - y0

    @property
    def width(self) -> int:
        return int(self.mask.shape[1])

    @property
    def height(self) -> int:
        return int(self.mask.shape[0])

    @property
    def is_empty(self) -> bool:
        return self.count == 0

    @property
    def bounds(self) -> tuple[int, int, int, int] | None:
        return self._bounds

    def inverted(self) -> "Selection":
        return Selection(~self.mask)

    def to_path(self):
        """Trazado vectorial del contorno de la selección (rectilíneo o poligonal)."""
        from PyQt6.QtGui import QPainterPath

        path = QPainterPath()
        if self.is_empty:
            return path
        if self.outline and len(self.outline) > 2:
            first = self.outline[0]
            path.moveTo(float(first[0]), float(first[1]))
            for x, y in self.outline[1:]:
                path.lineTo(float(x), float(y))
            path.closeSubpath()
            return path

        mask = self.mask
        above = np.zeros_like(mask)
        above[1:] = mask[:-1]
        below = np.zeros_like(mask)
        below[:-1] = mask[1:]
        left_of = np.zeros_like(mask)
        left_of[:, 1:] = mask[:, :-1]
        right_of = np.zeros_like(mask)
        right_of[:, :-1] = mask[:, 1:]

        # Aristas dirigidas en sentido horario: inicio -> final.
        edges: dict[tuple[int, int], list[tuple[int, int]]] = {}

        def add(start: tuple[int, int], end: tuple[int, int]) -> None:
            edges.setdefault(start, []).append(end)

        for y, x in np.argwhere(mask & ~above):
            add((int(x), int(y)), (int(x) + 1, int(y)))
        for y, x in np.argwhere(mask & ~right_of):
            add((int(x) + 1, int(y)), (int(x) + 1, int(y) + 1))
        for y, x in np.argwhere(mask & ~below):
            add((int(x) + 1, int(y) + 1), (int(x), int(y) + 1))
        for y, x in np.argwhere(mask & ~left_of):
            add((int(x), int(y) + 1), (int(x), int(y)))
        if not edges or len(edges) > 120_000:
            bounds = self.bounds
            if bounds is not None:
                path.addRect(float(bounds[0]), float(bounds[1]),
                             float(bounds[2]), float(bounds[3]))
            return path

        while edges:
            start = next(iter(edges))
            path.moveTo(float(start[0]), float(start[1]))
            current = start
            closed = False
            for _ in range(len(edges) + 8):
                options = edges.get(current)
                if not options:
                    break
                nxt = options.pop()
                if not options:
                    del edges[current]
                path.lineTo(float(nxt[0]), float(nxt[1]))
                if nxt == start:
                    closed = True
                    break
                current = nxt
            if closed:
                path.closeSubpath()
        return path

    @classmethod
    def from_rect(
        cls, width: int, height: int, x0: float, y0: float, x1: float, y1: float
    ) -> "Selection":
        left = max(0, min(width, int(round(min(x0, x1)))))
        right = max(0, min(width, int(round(max(x0, x1)))))
        top = max(0, min(height, int(round(min(y0, y1)))))
        bottom = max(0, min(height, int(round(max(y0, y1)))))
        mask = np.zeros((int(height), int(width)), dtype=bool)
        mask[top:bottom, left:right] = True
        outline = [(float(left), float(top)), (float(right), float(top)),
                   (float(right), float(bottom)), (float(left), float(bottom))]
        return cls(mask, outline)

    @classmethod
    def from_ellipse(
        cls,
        width: int,
        height: int,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        feather: int = 0,
    ) -> "Selection":
        """Selección ovalada/circular con borde suavizado opcional (Fase 9)."""
        left = max(0, min(int(width), int(round(min(x0, x1)))))
        right = max(0, min(int(width), int(round(max(x0, x1)))))
        top = max(0, min(int(height), int(round(min(y0, y1)))))
        bottom = max(0, min(int(height), int(round(max(y0, y1)))))
        mask_image = Image.new("L", (max(1, int(width)), max(1, int(height))), 0)
        if right > left and bottom > top:
            ImageDraw.Draw(mask_image).ellipse([left, top, right - 1, bottom - 1], fill=255)
        feather = max(0, int(feather))
        if feather:
            from PIL import ImageFilter

            mask_image = mask_image.filter(ImageFilter.GaussianBlur(feather))
        mask = np.asarray(mask_image) > 127
        outline = None
        if mask.any():
            import math

            cx = (left + right) / 2.0
            cy = (top + bottom) / 2.0
            rx = max(1.0, (right - left) / 2.0)
            ry = max(1.0, (bottom - top) / 2.0)
            outline = [
                (
                    cx + rx * math.cos(2.0 * math.pi * index / 48.0),
                    cy + ry * math.sin(2.0 * math.pi * index / 48.0),
                )
                for index in range(48)
            ]
        return cls(mask, outline)

    @classmethod
    def from_mask(cls, mask: np.ndarray) -> "Selection":
        return cls(np.asarray(mask, dtype=bool))

    @classmethod
    def from_polygon(
        cls, width: int, height: int, points: list[tuple[float, float]]
    ) -> "Selection":
        mask_image = Image.new("L", (int(width), int(height)), 0)
        draw = ImageDraw.Draw(mask_image)
        draw.polygon([(float(x), float(y)) for x, y in points], fill=255)
        mask = np.asarray(mask_image) > 127
        return cls(mask, list(points))

    @classmethod
    def all(cls, width: int, height: int) -> "Selection":
        mask = np.ones((int(height), int(width)), dtype=bool)
        return cls(mask)
