"""Genera ``assets/icon.ico`` (16/32/48/64/128/256 px) para Craneo Studio.

El dibujo se hace con Pillow a 8x de resolución y se reduce con LANCZOS, así
los tamaños pequeños quedan nítidos. Uso::

    .venv\\Scripts\\python.exe tools\\make_icon.py

Estética: cuadrado oscuro redondeado con brillo cian, emblema de cráneo limpio
(en blanco-cian) sobre el fondo y un aro de acento azul.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "assets" / "icon.ico"
SIZES = (16, 32, 48, 64, 128, 256)

# Paleta
BG_TOP = (26, 42, 54)
BG_BOTTOM = (9, 13, 17)
ACCENT = (79, 209, 224)
ACCENT_DEEP = (43, 127, 184)
BONE_TOP = (240, 252, 255)
BONE_BOTTOM = (150, 224, 240)


def _rounded_mask(size: int, inset: int, radius: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (inset, inset, size - 1 - inset, size - 1 - inset), radius=radius, fill=255
    )
    return mask


def _background(size: int) -> Image.Image:
    """Fondo con degradado vertical, brillo cian y borde de acento."""
    gradient = Image.new("RGB", (1, size))
    pixels = gradient.load()
    for y in range(size):
        t = y / max(1, size - 1)
        pixels[0, y] = tuple(
            round(BG_TOP[i] + (BG_BOTTOM[i] - BG_TOP[i]) * t) for i in range(3)
        )
    base = gradient.resize((size, size), Image.Resampling.BILINEAR).convert("RGBA")

    # Halo cian difuso arriba a la izquierda.
    glow = Image.new("L", (size, size), 0)
    gd = ImageDraw.Draw(glow)
    gd.ellipse(
        (-0.22 * size, -0.30 * size, 0.62 * size, 0.56 * size),
        fill=70,
    )
    glow = glow.filter(ImageFilter.GaussianBlur(size * 0.10))
    tint = Image.new("RGBA", (size, size), ACCENT + (255,))
    transparent = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    base = Image.alpha_composite(base, Image.composite(tint, transparent, glow))

    # Aro interior de acento.
    ring = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    rd = ImageDraw.Draw(ring)
    inset = round(size * 0.035)
    rd.rounded_rectangle(
        (inset, inset, size - 1 - inset, size - 1 - inset),
        radius=round(size * 0.22),
        outline=ACCENT + (150,),
        width=max(1, round(size * 0.012)),
    )
    base = Image.alpha_composite(base, ring)

    mask = _rounded_mask(size, 0, round(size * 0.235))
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(base, (0, 0), mask)
    return out


def _skull(size: int, detailed: bool) -> Image.Image:
    """Emblema de cráneo con degradado y cuencas oscuras."""
    layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    shape = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(shape)

    def px(x: float) -> float:
        return x * size

    # Craneo: caja redondeada + mandíbula más estrecha.
    draw.rounded_rectangle(
        (px(0.285), px(0.205), px(0.715), px(0.625)),
        radius=px(0.185),
        fill=255,
    )
    draw.rounded_rectangle(
        (px(0.375), px(0.555), px(0.625), px(0.760)),
        radius=px(0.075),
        fill=255,
    )

    # Degradado vertical del hueso.
    grad = Image.new("RGB", (1, size))
    gp = grad.load()
    for y in range(size):
        t = y / max(1, size - 1)
        gp[0, y] = tuple(
            round(BONE_TOP[i] + (BONE_BOTTOM[i] - BONE_TOP[i]) * t) for i in range(3)
        )
    bone = grad.resize((size, size), Image.Resampling.BILINEAR).convert("RGBA")
    layer.paste(bone, (0, 0), shape)

    # Sombras y cuencas encima del hueso.
    detail = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    dd = ImageDraw.Draw(detail)
    socket = BG_BOTTOM + (255,)
    dd.ellipse(
        (px(0.335), px(0.360), px(0.470), px(0.495)), fill=socket
    )
    dd.ellipse(
        (px(0.530), px(0.360), px(0.665), px(0.495)), fill=socket
    )
    dd.polygon(
        [
            (px(0.500), px(0.515)),
            (px(0.462), px(0.580)),
            (px(0.538), px(0.580)),
        ],
        fill=socket,
    )
    if detailed:
        for x in (0.455, 0.500, 0.545):
            dd.rectangle(
                (px(x - 0.008), px(0.650), px(x + 0.008), px(0.735)),
                fill=socket,
            )
        # Reflejo superior para dar volumen.
        dd.arc(
            (px(0.310), px(0.230), px(0.690), px(0.600)),
            start=200,
            end=340,
            fill=(255, 255, 255, 90),
            width=max(1, round(size * 0.014)),
        )

    return Image.alpha_composite(layer, detail)


def render(px: int) -> Image.Image:
    scale = 8
    size = px * scale
    img = _background(size)
    img = Image.alpha_composite(img, _skull(size, detailed=px >= 32))
    return img.resize((px, px), Image.Resampling.LANCZOS)


def build(output: Path = OUTPUT) -> Path:
    output.parent.mkdir(parents=True, exist_ok=True)
    frames = [render(size) for size in SIZES]
    largest = frames[-1]
    largest.save(
        output,
        format="ICO",
        sizes=[(s, s) for s in SIZES],
        append_images=frames[:-1],
    )
    # PNG de apoyo para accesos directos y documentación.
    largest.save(output.with_suffix(".png"), format="PNG")
    return output


def main() -> int:
    path = build()
    with Image.open(path) as ico:
        sizes = sorted(ico.ico.sizes())
    print(f"Icono generado: {path}")
    print(f"Resoluciones incluidas: {sizes}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
