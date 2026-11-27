"""Proyectos editables (.craneo) y exportación final de Craneo Studio.

Un archivo `.craneo` es un ZIP con `project.json` (lienzo, orden de capas,
transformaciones, textos, fusión y estilos fx) y un PNG por capa.
"""

from __future__ import annotations

import io
import json
import zipfile
from dataclasses import asdict, dataclass, fields
from pathlib import Path

import numpy as np
from PIL import Image

from core.document import Layer, LayerTransform
from core.guides import Artboard, Guide, GuideSet
from core.effects import (
    BevelEffect,
    ColorOverlayEffect,
    GlowEffect,
    GradientOverlayEffect,
    InnerGlowEffect,
    LayerEffects,
    ShadowEffect,
    StrokeEffect,
)
from core.text import TextContent

PROJECT_EXTENSION = ".craneo"
PROJECT_FILTER = "Proyecto de Craneo Studio (*.craneo);;Todos los archivos (*)"
PROJECT_VERSION = 1

EXPORT_FORMATS: tuple[str, ...] = ("PNG", "JPG", "WEBP", "SVG")

#: Escalas disponibles para exportaciones ráster.
EXPORT_SCALES: tuple[int, ...] = (1, 2, 4)

SVG_NAMESPACE = "http://www.w3.org/2000/svg"

JPEG_EXTENSIONS = (".jpg", ".jpeg")


@dataclass
class ProjectData:
    """Contenido de un proyecto cargado desde disco."""

    width: int
    height: int
    layers: list[Layer]
    active_index: int | None = None
    name: str = ""
    guides: GuideSet | None = None
    artboards: list[Artboard] | None = None
    active_artboard: int = 0
    grid_visible: bool = False
    grid_size: int = 50
    snap_enabled: bool = True


def _filtered(cls, data: dict | None):
    data = data or {}
    values = {}
    for item in fields(cls):
        if item.name in data:
            values[item.name] = data[item.name]
    return cls(**values)


def effects_from_dict(data: dict | None) -> LayerEffects:
    data = data or {}
    return LayerEffects(
        stroke=_filtered(StrokeEffect, data.get("stroke")),
        shadow=_filtered(ShadowEffect, data.get("shadow")),
        glow=_filtered(GlowEffect, data.get("glow")),
        inner_glow=_filtered(InnerGlowEffect, data.get("inner_glow")),
        color_overlay=_filtered(ColorOverlayEffect, data.get("color_overlay")),
        gradient_overlay=_filtered(GradientOverlayEffect, data.get("gradient_overlay")),
        bevel=_filtered(BevelEffect, data.get("bevel")),
    )


def text_from_dict(data: dict | None) -> TextContent | None:
    if not data:
        return None
    return _filtered(TextContent, data)


def layer_metadata(layer: Layer) -> dict:
    transform = layer.transform
    return {
        "name": layer.name,
        "visible": bool(layer.visible),
        "opacity": float(layer.opacity),
        "blend_mode": layer.blend_mode,
        "transform": {
            "x": float(transform.x),
            "y": float(transform.y),
            "rotation": float(transform.rotation),
            "scale_x": float(transform.scale_x),
            "scale_y": float(transform.scale_y),
            "skew_x": float(getattr(transform, "skew_x", 0.0)),
            "skew_y": float(getattr(transform, "skew_y", 0.0)),
        },
        "quad": (
            [list(point) for point in layer.quad]
            if getattr(layer, "quad", None) is not None
            else None
        ),
        "adjustment": (
            {"type": layer.adjustment, "params": layer.params_copy()}
            if getattr(layer, "kind", "raster") == "adjustment"
            else None
        ),
        "effects": asdict(layer.effects) if layer.effects is not None else None,
        "text": asdict(layer.text) if layer.text is not None else None,
        "editing_mask": bool(layer.editing_mask),
        "clipped": bool(getattr(layer, "clipped", False)),
        "kind": getattr(layer, "kind", "raster"),
        "vector": (
            layer.to_dict() if getattr(layer, "kind", "raster") == "vector" else None
        ),
    }


def save_project(document, path: str | Path) -> Path:
    """Guarda el documento completo como archivo `.craneo`."""
    file_path = Path(path)
    if file_path.suffix.lower() != PROJECT_EXTENSION:
        file_path = file_path.with_suffix(PROJECT_EXTENSION)

    entries = []
    buffers: list[tuple[str, bytes]] = []
    for index, layer in enumerate(document.layers):
        metadata = layer_metadata(layer)
        image_name = f"layers/{index}.png"
        metadata["image"] = image_name
        entries.append(metadata)
        buffer = io.BytesIO()
        source = layer.image
        if getattr(layer, "kind", "raster") == "adjustment":
            # La capa de ajuste no tiene ráster propio: se guarda su lienzo vacío.
            source = Image.fromarray(np.ascontiguousarray(layer.pixels), "RGBA")
        source.save(buffer, format="PNG")
        buffers.append((image_name, buffer.getvalue()))
        if layer.mask is not None:
            mask_name = f"masks/{index}.png"
            metadata["mask"] = mask_name
            mask_buffer = io.BytesIO()
            Image.fromarray(np.ascontiguousarray(layer.mask), "L").save(
                mask_buffer, format="PNG"
            )
            buffers.append((mask_name, mask_buffer.getvalue()))

    project = {
        "format": "craneo-studio",
        "version": PROJECT_VERSION,
        "canvas": {"width": int(document.width), "height": int(document.height)},
        "layers": entries,
        "active": document.layer_index(document.active_layer),
        "guides": document.guides.to_dict() if hasattr(document, "guides") else {},
        "artboards": [
            board.to_dict() for board in getattr(document, "artboards", []) or []
        ],
        "active_artboard": int(getattr(document, "active_artboard_index", 0) or 0),
        "grid": {
            "visible": bool(getattr(document, "show_grid", False)),
            "size": int(getattr(document, "grid_size", 50) or 50),
        },
        "snap": bool(getattr(document, "snap_enabled", True)),
    }

    file_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(file_path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "project.json", json.dumps(project, ensure_ascii=False, indent=2)
        )
        for image_name, payload in buffers:
            archive.writestr(image_name, payload)
    return file_path


def load_project(path: str | Path) -> ProjectData:
    """Lee un `.craneo` y reconstruye sus capas y metadatos."""
    file_path = Path(path)
    with zipfile.ZipFile(file_path) as archive:
        try:
            project = json.loads(archive.read("project.json").decode("utf-8"))
        except KeyError as exc:  # noqa: TRY003 - mensaje para el usuario
            raise ValueError("El archivo no es un proyecto de Craneo Studio") from exc

        canvas = project.get("canvas", {})
        width = max(1, int(canvas.get("width", 0) or 1))
        height = max(1, int(canvas.get("height", 0) or 1))

        layers: list[Layer] = []
        for index, entry in enumerate(project.get("layers", [])):
            image_name = entry.get("image") or f"layers/{index}.png"
            with Image.open(io.BytesIO(archive.read(image_name))) as raw:
                image = raw.convert("RGBA")
                image.load()

            transform_data = entry.get("transform", {})
            transform = LayerTransform(
                x=float(transform_data.get("x", 0.0)),
                y=float(transform_data.get("y", 0.0)),
                rotation=float(transform_data.get("rotation", 0.0)),
                scale_x=float(transform_data.get("scale_x", 1.0)),
                scale_y=float(transform_data.get("scale_y", 1.0)),
                skew_x=float(transform_data.get("skew_x", 0.0)),
                skew_y=float(transform_data.get("skew_y", 0.0)),
            )
            name = str(entry.get("name", f"Capa {index + 1}"))
            adjustment = entry.get("adjustment") or None
            if adjustment:
                from core.adjustment_layer import AdjustmentLayer

                layer = AdjustmentLayer(
                    name,
                    str(adjustment.get("type", "brightness")),
                    adjustment.get("params"),
                    image.width,
                    image.height,
                )
            elif entry.get("kind") == "vector" or entry.get("vector"):
                from core.vector import VectorLayer

                layer = VectorLayer.from_dict(
                    name, image.width, image.height, entry.get("vector")
                )
                layer.transform = transform
            else:
                layer = Layer(name, image, transform)
            layer.visible = bool(entry.get("visible", True))
            layer.opacity = min(1.0, max(0.0, float(entry.get("opacity", 1.0))))
            layer.blend_mode = str(entry.get("blend_mode", "normal"))
            layer.effects = effects_from_dict(entry.get("effects"))
            layer.text = text_from_dict(entry.get("text"))
            layer.clipped = bool(entry.get("clipped", False))
            quad = entry.get("quad")
            if quad:
                layer.quad = tuple(
                    (float(point[0]), float(point[1])) for point in quad[:4]
                )
            mask_name = entry.get("mask")
            if mask_name:
                with Image.open(io.BytesIO(archive.read(mask_name))) as raw_mask:
                    mask = np.asarray(raw_mask.convert("L"), dtype=np.uint8).copy()
                if mask.shape == (image.height, image.width):
                    layer.mask = mask
                    layer.editing_mask = bool(entry.get("editing_mask", False))
            layers.append(layer)

    active = project.get("active")
    active_index = int(active) if isinstance(active, int) and 0 <= active < len(layers) else None

    guides = GuideSet()
    guides.load_dict(project.get("guides"))
    artboards = [
        Artboard.from_dict(item) for item in project.get("artboards", []) or []
    ]
    if not artboards:
        artboards = [Artboard("Mesa de trabajo 1", 0, 0, width, height)]
    grid = project.get("grid", {}) or {}
    active_artboard = int(project.get("active_artboard", 0) or 0)
    active_artboard = max(0, min(active_artboard, len(artboards) - 1))
    return ProjectData(
        width,
        height,
        layers,
        active_index,
        file_path.stem,
        guides=guides,
        artboards=artboards,
        active_artboard=active_artboard,
        grid_visible=bool(grid.get("visible", False)),
        grid_size=int(grid.get("size", 50) or 50),
        snap_enabled=bool(project.get("snap", True)),
    )


def export_image(
    document,
    path: str | Path,
    fmt: str = "PNG",
    quality: int = 90,
    matte: tuple[int, int, int] = (255, 255, 255),
    scale: int = 1,
    crop: tuple[int, int, int, int] | None = None,
) -> Path:
    """Renderiza el documento compuesto y lo guarda en PNG, JPG o WEBP."""
    file_path = Path(path)
    image = document.composite()
    if crop is not None:
        x, y, width, height = (int(value) for value in crop)
        box = (x, y, x + max(1, width), y + max(1, height))
        image = image.crop(box)
    fmt = fmt.upper()
    quality = max(1, min(100, int(quality)))
    scale = max(1, min(8, int(scale)))
    if scale > 1:
        image = image.resize(
            (image.width * scale, image.height * scale), Image.Resampling.LANCZOS
        )

    if fmt in ("JPG", "JPEG"):
        file_path = file_path.with_suffix(".jpg")
        file_path.parent.mkdir(parents=True, exist_ok=True)
        background = Image.new("RGB", image.size, matte)
        background.paste(image, mask=image.getchannel("A"))
        background.save(file_path, format="JPEG", quality=quality, optimize=True)
    elif fmt == "WEBP":
        file_path = file_path.with_suffix(".webp")
        file_path.parent.mkdir(parents=True, exist_ok=True)
        image.save(file_path, format="WEBP", quality=quality)
    else:
        file_path = file_path.with_suffix(".png")
        file_path.parent.mkdir(parents=True, exist_ok=True)
        image.save(file_path, format="PNG")
    return file_path


def export_extension(fmt: str) -> str:
    fmt = fmt.upper()
    if fmt in ("JPG", "JPEG"):
        return ".jpg"
    if fmt == "WEBP":
        return ".webp"
    if fmt == "SVG":
        return ".svg"
    return ".png"


def _pil_to_qimage(image: Image.Image):
    """QImage propia desde una imagen Pillow RGBA (sin depender de ui)."""
    from PyQt6.QtGui import QImage

    if image.mode != "RGBA":
        image = image.convert("RGBA")
    data = image.tobytes("raw", "RGBA")
    qimage = QImage(
        data, image.width, image.height, image.width * 4, QImage.Format.Format_RGBA8888
    )
    return qimage.copy()


def export_svg(
    document, path: str | Path, crop: tuple[int, int, int, int] | None = None
) -> Path:
    """Exporta el documento a SVG: trazados reales y capas ráster incrustadas."""
    from PyQt6.QtCore import QRect, QSize
    from PyQt6.QtGui import QColor, QPainter, QTransform
    from PyQt6.QtSvg import QSvgGenerator

    from core.effects import render_layer_effects

    file_path = Path(path).with_suffix(".svg")
    file_path.parent.mkdir(parents=True, exist_ok=True)
    offset_x, offset_y = 0, 0
    if crop is not None:
        offset_x, offset_y, crop_width, crop_height = (int(value) for value in crop)
        width, height = max(1, crop_width), max(1, crop_height)
    else:
        width, height = int(document.width), int(document.height)

    generator = QSvgGenerator()
    generator.setFileName(str(file_path))
    generator.setSize(QSize(width, height))
    generator.setViewBox(QRect(0, 0, width, height))
    generator.setTitle("Craneo Studio")
    generator.setDescription("Exportación vectorial de Craneo Studio")
    generator.setResolution(96)

    painter = QPainter(generator)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    painter.translate(-offset_x, -offset_y)
    try:
        for layer in document.layers:
            if not layer.visible or layer.opacity <= 0.001:
                continue
            if abs(layer.transform.scale_x) < 0.01 or abs(layer.transform.scale_y) < 0.01:
                continue
            transform = layer.transform
            if getattr(layer, "kind", "raster") == "vector":
                writer = QTransform()
                writer.translate(transform.x, transform.y)
                writer.rotate(transform.rotation)
                writer.scale(transform.scale_x, transform.scale_y)
                writer.translate(-layer.width / 2.0, -layer.height / 2.0)
                painter.save()
                painter.setOpacity(layer.opacity)
                painter.setTransform(writer)
                layer.paint(painter)
                painter.restore()
                continue

            raster = np.asarray(document.layer_raster(layer))
            if layer.effects is not None and not layer.effects.is_empty:
                raster = render_layer_effects(raster, layer.effects, padding=0)
            painter.save()
            painter.setOpacity(layer.opacity)
            painter.drawImage(0, 0, _pil_to_qimage(Image.fromarray(raster, "RGBA")))
            painter.restore()
    finally:
        painter.end()
    return file_path
