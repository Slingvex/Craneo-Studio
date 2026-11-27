"""Formas vectoriales rasterizadas con antialiasing (rectángulo, elipse, línea, flecha).

Cada forma se dibuja a 3× y se reduce con LANCZOS para obtener bordes suaves, y
se devuelve ajustada a su caja con el desplazamiento en coordenadas de documento.
"""

from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw

SUPERSAMPLE = 3

SHAPES: tuple[tuple[str, str], ...] = (
    ("rect", "Rectángulo"),
    ("ellipse", "Elipse"),
    ("line", "Línea"),
    ("arrow", "Flecha"),
)

SHAPE_LABELS: dict[str, str] = dict(SHAPES)


def constrain_points(
    kind: str, start: tuple[float, float], end: tuple[float, float]
) -> tuple[float, float]:
    """Ajusta el punto final: cuadrado/círculo perfecto o ángulos de 45°."""
    x0, y0 = start
    x1, y1 = end
    if kind in ("rect", "ellipse"):
        size = max(abs(x1 - x0), abs(y1 - y0))
        sign_x = 1.0 if x1 >= x0 else -1.0
        sign_y = 1.0 if y1 >= y0 else -1.0
        return x0 + size * sign_x, y0 + size * sign_y
    dx, dy = x1 - x0, y1 - y0
    length = math.hypot(dx, dy)
    if length < 1e-6:
        return x1, y1
    angle = round(math.atan2(dy, dx) / (math.pi / 4.0)) * (math.pi / 4.0)
    return x0 + math.cos(angle) * length, y0 + math.sin(angle) * length


def render_shape(
    kind: str,
    start: tuple[float, float],
    end: tuple[float, float],
    fill: tuple[int, int, int] | None,
    stroke: tuple[int, int, int],
    width: int = 4,
    constrain: bool = False,
) -> tuple[np.ndarray, float, float]:
    """Rasteriza la forma; devuelve (píxeles RGBA, desplazamiento x, y)."""
    x0, y0 = float(start[0]), float(start[1])
    x1, y1 = float(end[0]), float(end[1])
    if constrain:
        x1, y1 = constrain_points(kind, (x0, y0), (x1, y1))

    arrow_head = max(float(width) * 3.2, 14.0)
    half = max(float(width), 1.0) / 2.0 + 2.0
    if kind == "arrow":
        half = max(half, arrow_head * 0.75)

    left = min(x0, x1) - half
    right = max(x0, x1) + half
    top = min(y0, y1) - half
    bottom = max(y0, y1) + half

    scale = SUPERSAMPLE
    out_width = max(1, int(round((right - left))))
    out_height = max(1, int(round((bottom - top))))
    wide = max(1, out_width * scale)
    tall = max(1, out_height * scale)

    image = Image.new("RGBA", (wide, tall), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    def point(x: float, y: float) -> tuple[float, float]:
        return ((x - left) * scale, (y - top) * scale)

    line_width = max(1, int(round(max(float(width), 1.0) * scale)))
    line_width = min(line_width, max(1, min(wide, tall) - 1))
    fill_rgba = (fill[0], fill[1], fill[2], 255) if fill is not None else None
    stroke_rgba = (stroke[0], stroke[1], stroke[2], 255)

    if kind in ("rect", "ellipse"):
        box = [point(min(x0, x1), min(y0, y1)), point(max(x0, x1), max(y0, y1))]
        if kind == "rect":
            draw.rectangle(box, fill=fill_rgba, outline=stroke_rgba, width=line_width)
        else:
            draw.ellipse(box, fill=fill_rgba, outline=stroke_rgba, width=line_width)
    elif kind == "line":
        draw.line([point(x0, y0), point(x1, y1)], fill=stroke_rgba, width=line_width)
    else:
        length = math.hypot(x1 - x0, y1 - y0)
        if length < 1e-6:
            draw.line([point(x0, y0), point(x1, y1)], fill=stroke_rgba, width=line_width)
        else:
            ux, uy = (x1 - x0) / length, (y1 - y0) / length
            head = min(arrow_head, length)
            base_x, base_y = x1 - ux * head, y1 - uy * head
            draw.line(
                [point(x0, y0), point(base_x, base_y)],
                fill=stroke_rgba,
                width=line_width,
            )
            px, py = -uy, ux
            spread = head * 0.52
            triangle = [
                point(x1, y1),
                point(base_x + px * spread, base_y + py * spread),
                point(base_x - px * spread, base_y - py * spread),
            ]
            draw.polygon(triangle, fill=stroke_rgba)

    if scale > 1:
        image = image.resize((out_width, out_height), Image.Resampling.LANCZOS)
    return np.asarray(image).copy(), left, top


def shape_bounds(
    kind: str, start: tuple[float, float], end: tuple[float, float]
) -> tuple[float, float, float, float]:
    """Caja (x, y, ancho, alto) de la forma sin rasterizar."""
    x0, y0 = start
    x1, y1 = end
    return min(x0, x1), min(y0, y1), abs(x1 - x0), abs(y1 - y0)
