"""Documento y capas de Craneo Studio.

Los píxeles viven en un array NumPy RGBA (fuente de verdad) y se exponen como
imagen Pillow para composición y transformaciones. Las señales Qt mantienen la
interfaz sincronizada con el modelo.
"""

from __future__ import annotations

import copy

from dataclasses import dataclass
from math import cos, radians, sin
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps
from PyQt6.QtCore import QObject, pyqtSignal

from core.align import (
    align_components,
    align_layers,
    distribute_components,
    distribute_layers,
)
from core.blending import composite_rgba
from core.effects import LayerEffects, render_layer_effects
from core.guides import Artboard, GuideSet, collect_targets, layer_bounds, snap_point, snap_rect
from core.history import (
    LayerContentCommand,
    MaskPatchCommand,
    MaskPresenceCommand,
    MetaCommand,
    PixelPatchCommand,
    UndoStack,
)
from core.painting import apply_linear_gradient, fill_mask, flood_mask
from core.retouch import heal_pixels, remove_background
from core.selection import Selection
from core.shapes import SHAPE_LABELS, constrain_points, render_shape
from core.text import TextContent, render_text

SUPPORTED_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp")

# Mínimo de escala para evitar transformaciones singulares.
MIN_SCALE = 0.01


def _hex_color(rgb: tuple[int, int, int] | None) -> str | None:
    """Convierte un color RGB a notación hexadecimal para el motor vectorial."""
    if rgb is None:
        return None
    return "#{:02x}{:02x}{:02x}".format(*(max(0, min(255, int(value))) for value in rgb))


@dataclass
class LayerTransform:
    """Transformación afín de una capa respecto al lienzo (en píxeles)."""

    x: float = 0.0
    y: float = 0.0
    rotation: float = 0.0
    scale_x: float = 1.0
    scale_y: float = 1.0
    #: Sesgado en grados (Fase 9).
    skew_x: float = 0.0
    skew_y: float = 0.0


class Layer:
    """Capa independiente con píxeles RGBA, visibilidad, opacidad y transformación."""

    #: "raster" o "vector"; las capas vectoriales lo sobrescriben.
    kind = "raster"

    def __init__(
        self,
        name: str,
        image: Image.Image | np.ndarray,
        transform: LayerTransform | None = None,
    ) -> None:
        self.name = name
        if isinstance(image, Image.Image):
            array = np.array(image.convert("RGBA"), dtype=np.uint8, copy=True)
        else:
            array = np.array(image, dtype=np.uint8, copy=True)
        if array.ndim != 3 or array.shape[2] != 4:
            raise ValueError("La capa necesita un array RGBA (alto, ancho, 4)")
        self._pixels = np.ascontiguousarray(array)
        self.transform = transform or LayerTransform()
        self.visible = True
        self.opacity = 1.0
        self.blend_mode = "normal"
        self.effects = LayerEffects()
        self.text: TextContent | None = None
        # Máscara de capa no destructiva: 255 revela y 0 oculta (alto × ancho).
        self.mask: np.ndarray | None = None
        self.editing_mask = False
        # Máscara de recorte: la capa se limita al alfa de la capa base inferior.
        self.clipped = False

    @property
    def has_mask(self) -> bool:
        return self.mask is not None

    @property
    def pixels(self) -> np.ndarray:
        """Array RGBA mutable (canal alfa incluido)."""
        return self._pixels

    @property
    def image(self) -> Image.Image:
        return Image.fromarray(self._pixels)

    @property
    def width(self) -> int:
        return int(self._pixels.shape[1])

    @property
    def height(self) -> int:
        return int(self._pixels.shape[0])

    def set_pixels(self, array: np.ndarray) -> None:
        self._pixels = np.ascontiguousarray(np.array(array, dtype=np.uint8, copy=True))

    def alpha_array(self) -> np.ndarray:
        return self._pixels[..., 3]

    def display_pixels(self) -> np.ndarray:
        """Píxeles listos para mostrar: aplica la máscara sin tocar los datos."""
        if self.mask is None:
            return self._pixels
        array = np.array(self._pixels, dtype=np.uint8, copy=True)
        array[..., 3] = (
            array[..., 3].astype(np.uint16) * self.mask.astype(np.uint16) // 255
        ).astype(np.uint8)
        return array

    def display_image(self) -> Image.Image:
        return Image.fromarray(self.display_pixels())

    def add_mask(self) -> np.ndarray:
        """Crea una máscara blanca (todo visible) del tamaño de la capa."""
        self.mask = np.full((self.height, self.width), 255, dtype=np.uint8)
        return self.mask

    def __repr__(self) -> str:  # pragma: no cover - ayuda de depuración
        return f"<Layer {self.name!r} {self.width}x{self.height}>"


@dataclass
class LayerState:
    layer: Layer
    x: float
    y: float
    rotation: float
    scale_x: float
    scale_y: float
    visible: bool
    opacity: float
    name: str
    blend_mode: str = "normal"
    effects: LayerEffects = LayerEffects()
    text: TextContent | None = None
    mask: np.ndarray | None = None
    editing_mask: bool = False
    vector: list | None = None
    clipped: bool = False
    skew_x: float = 0.0
    skew_y: float = 0.0
    quad: tuple | None = None
    adjustment: str | None = None
    params: dict | None = None


@dataclass
class DocumentState:
    width: int
    height: int
    layers: list[LayerState]
    active: Layer | None


class Document(QObject):
    """Lienzo con una pila de capas ordenada de abajo (0) hacia arriba."""

    canvas_changed = pyqtSignal()
    layers_changed = pyqtSignal()
    active_layer_changed = pyqtSignal(object)
    layer_changed = pyqtSignal(object)
    layer_pixels_changed = pyqtSignal(object)
    mask_changed = pyqtSignal(object)
    selection_changed = pyqtSignal()
    guides_changed = pyqtSignal()
    artboards_changed = pyqtSignal()
    layer_selection_changed = pyqtSignal()

    def __init__(self, width: int = 1280, height: int = 720, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.width = int(width)
        self.height = int(height)
        self.layers: list[Layer] = []
        self._active: Layer | None = None
        self.selection: Selection | None = None
        self.clipboard: tuple[np.ndarray, float, float] | None = None
        self.history = UndoStack(self)
        self._pending_meta: DocumentState | None = None

        # Fase 7: guías, cuadrícula, ajuste, mesas de trabajo y multiselección.
        self.guides = GuideSet()
        self.show_grid = False
        self.grid_size = 50
        self.snap_enabled = True
        self.snap_pixels = 6.0
        self.artboards: list[Artboard] = [
            Artboard("Mesa de trabajo 1", 0, 0, self.width, self.height)
        ]
        self.active_artboard_index = 0
        self.layer_selection: list[Layer] = []

    # ------------------------------------------------------------------ estado
    @property
    def size(self) -> tuple[int, int]:
        return self.width, self.height

    @property
    def active_layer(self) -> Layer | None:
        return self._active

    def layer_index(self, layer: Layer | None) -> int:
        if layer is None:
            return -1
        try:
            return self.layers.index(layer)
        except ValueError:
            return -1

    def capture_state(self) -> DocumentState:
        states = []
        for layer in self.layers:
            transform = layer.transform
            states.append(
                LayerState(
                    layer=layer,
                    x=transform.x,
                    y=transform.y,
                    rotation=transform.rotation,
                    scale_x=transform.scale_x,
                    scale_y=transform.scale_y,
                    visible=layer.visible,
                    opacity=layer.opacity,
                    name=layer.name,
                    blend_mode=layer.blend_mode,
                    effects=layer.effects,
                    text=layer.text,
                    mask=None if layer.mask is None else layer.mask.copy(),
                    editing_mask=layer.editing_mask,
                    vector=(
                        [component.copy() for component in layer.components]
                        if getattr(layer, "kind", "raster") == "vector"
                        else None
                    ),
                    clipped=bool(getattr(layer, "clipped", False)),
                    skew_x=float(getattr(transform, "skew_x", 0.0)),
                    skew_y=float(getattr(transform, "skew_y", 0.0)),
                    quad=None
                    if getattr(layer, "quad", None) is None
                    else tuple(tuple(point) for point in layer.quad),
                    adjustment=getattr(layer, "adjustment", None),
                    params=(
                        layer.params_copy()
                        if hasattr(layer, "params_copy")
                        else None
                    ),
                )
            )
        return DocumentState(self.width, self.height, states, self._active)

    def apply_state(self, state: DocumentState) -> None:
        self.width = state.width
        self.height = state.height
        for stored in state.layers:
            layer = stored.layer
            if getattr(layer, "kind", "raster") == "adjustment":
                layer._document = self
            layer.transform.x = stored.x
            layer.transform.y = stored.y
            layer.transform.rotation = stored.rotation
            layer.transform.scale_x = stored.scale_x
            layer.transform.scale_y = stored.scale_y
            layer.transform.skew_x = stored.skew_x
            layer.transform.skew_y = stored.skew_y
            layer.quad = (
                None if stored.quad is None else tuple(tuple(point) for point in stored.quad)
            )
            if stored.adjustment is not None and hasattr(layer, "params"):
                layer.adjustment = stored.adjustment
                layer.params = copy.deepcopy(stored.params or {})
                layer._cache_key = None
            layer.visible = stored.visible
            layer.opacity = stored.opacity
            layer.name = stored.name
            layer.blend_mode = stored.blend_mode
            layer.effects = stored.effects
            layer.text = stored.text
            layer.mask = None if stored.mask is None else stored.mask.copy()
            layer.editing_mask = bool(stored.editing_mask) and layer.mask is not None
            if stored.vector is not None and hasattr(layer, "components"):
                layer.components = [component.copy() for component in stored.vector]
                layer.touch()
            layer.clipped = bool(stored.clipped)
        self.layers = [stored.layer for stored in state.layers]
        self._active = state.active if state.active in self.layers else None
        self.layer_selection = [layer for layer in self.layer_selection if layer in self.layers]
        self.layer_selection_changed.emit()
        self.canvas_changed.emit()
        self.layers_changed.emit()
        self.active_layer_changed.emit(self._active)

    def begin_meta(self) -> None:
        """Inicia una operación continua (arrastre, deslizador) para el historial."""
        if self._pending_meta is None:
            self._pending_meta = self.capture_state()

    def commit_meta(self, label: str) -> bool:
        if self._pending_meta is None:
            return False
        before, self._pending_meta = self._pending_meta, None
        after = self.capture_state()
        if before == after:
            return False
        self.history.push(MetaCommand(self, before, after, label))
        return True

    def cancel_meta(self) -> None:
        self._pending_meta = None

    # ------------------------------------------------------------------ lienzo
    def new_canvas(self, width: int, height: int) -> None:
        """Reinicia el documento con un lienzo vacío."""
        before = self.capture_state()
        self.width = max(1, int(width))
        self.height = max(1, int(height))
        self.layers.clear()
        self._active = None
        self.selection = None
        self.layer_selection = []
        self.guides.clear()
        self.artboards = [Artboard("Mesa de trabajo 1", 0, 0, self.width, self.height)]
        self.active_artboard_index = 0
        self.history.push(MetaCommand(self, before, self.capture_state(), "Nuevo lienzo"))
        self.canvas_changed.emit()
        self.layers_changed.emit()
        self.active_layer_changed.emit(None)
        self.selection_changed.emit()
        self.guides_changed.emit()
        self.artboards_changed.emit()
        self.layer_selection_changed.emit()

    def crop_canvas(self, x: float, y: float, width: float, height: float) -> None:
        """Recorta el área del lienzo conservando la posición relativa de las capas."""
        width = int(round(width))
        height = int(round(height))
        if width < 1 or height < 1:
            return
        before = self.capture_state()
        for layer in self.layers:
            layer.transform.x -= x
            layer.transform.y -= y
        self.width = width
        self.height = height
        self.selection = None
        self.history.push(MetaCommand(self, before, self.capture_state(), "Recortar lienzo"))
        self.canvas_changed.emit()
        self.layers_changed.emit()
        self.selection_changed.emit()

    # ---------------------------------------- precisión geométrica (Fase 7)
    def layer_bounds(self, layer: Layer) -> tuple[float, float, float, float]:
        """Caja visible de la capa en coordenadas del documento."""
        return layer_bounds(layer)

    # -------------------------------------------------------- multiselección
    def selected_layers(self) -> list[Layer]:
        """Capas seleccionadas; si no hay multiselección, la capa activa."""
        selected = [layer for layer in self.layer_selection if self.layer_index(layer) >= 0]
        if selected:
            return selected
        return [self._active] if self._active is not None else []

    def is_multi_selected(self) -> bool:
        return len([layer for layer in self.layer_selection if self.layer_index(layer) >= 0]) > 1

    def toggle_layer_selection(self, layer: Layer | None) -> bool:
        """Añade o quita una capa de la multiselección (Shift + clic)."""
        if layer is None or self.layer_index(layer) < 0:
            return False
        if layer in self.layer_selection:
            self.layer_selection.remove(layer)
            state = False
        else:
            self.layer_selection.append(layer)
            state = True
        self.set_active_layer(layer)
        self.layer_selection_changed.emit()
        self.layers_changed.emit()
        return state

    def set_layer_selection(self, layers: list[Layer]) -> None:
        self.layer_selection = [
            layer for layer in layers if self.layer_index(layer) >= 0
        ]
        self.layer_selection_changed.emit()
        self.layers_changed.emit()

    def clear_layer_selection(self) -> None:
        if not self.layer_selection:
            return
        self.layer_selection.clear()
        self.layer_selection_changed.emit()
        self.layers_changed.emit()

    # -------------------------------------------------- alinear / distribuir
    def align_selection(self, mode: str) -> int:
        """Alinea capas o los trazados de una capa vectorial (deshacible)."""
        layers = self.selected_layers()
        if not layers:
            return 0
        before = self.capture_state()
        moved = 0
        single = layers[0] if len(layers) == 1 else None
        if (
            single is not None
            and self.is_vector_layer(single)
            and len(single.components) >= 2
        ):
            moved = align_components(single, mode)
            if moved:
                self.layer_changed.emit(single)
            label = "Alinear trazados"
        else:
            moved = align_layers(self, layers, mode)
            for layer in layers:
                self.layer_changed.emit(layer)
            label = "Alinear capas"
        if not moved:
            self.cancel_meta()
            return 0
        self.push_state_command(before, label)
        self.layers_changed.emit()
        return moved

    def distribute_selection(self, axis: str) -> int:
        """Distribuye uniformemente capas o trazados (deshacible)."""
        layers = self.selected_layers()
        if not layers:
            return 0
        before = self.capture_state()
        single = layers[0] if len(layers) == 1 else None
        if (
            single is not None
            and self.is_vector_layer(single)
            and len(single.components) >= 3
        ):
            moved = distribute_components(single, axis)
            if moved:
                self.layer_changed.emit(single)
        else:
            moved = distribute_layers(self, layers, axis)
            for layer in layers:
                self.layer_changed.emit(layer)
        if not moved:
            self.cancel_meta()
            return 0
        self.push_state_command(before, "Distribuir")
        self.layers_changed.emit()
        return moved

    # ------------------------------------------------------ máscaras de recorte
    def clip_base_layer(self, layer: Layer | None) -> Layer | None:
        """Capa base no recortada que sirve de silueta a `layer`."""
        index = self.layer_index(layer)
        if index <= 0:
            return None
        for candidate in reversed(self.layers[:index]):
            if not getattr(candidate, "clipped", False):
                return candidate
        return None

    def can_clip(self, layer: Layer | None = None) -> bool:
        target = layer if layer is not None else self._active
        return self.layer_index(target) > 0

    def set_layer_clipped(self, layer: Layer | None, clipped: bool = True) -> bool:
        """Activa o suelta la máscara de recorte (deshacible)."""
        target = layer if layer is not None else self._active
        if target is None or self.layer_index(target) <= 0:
            return False
        if bool(getattr(target, "clipped", False)) == bool(clipped):
            return False
        before = self.capture_state()
        target.clipped = bool(clipped)
        self.history.push(
            MetaCommand(
                self,
                before,
                self.capture_state(),
                "Crear máscara de recorte" if clipped else "Soltar máscara de recorte",
            )
        )
        self.layer_changed.emit(target)
        self.layers_changed.emit()
        return True

    def create_clipping_mask(self, layer: Layer | None = None) -> bool:
        return self.set_layer_clipped(layer, True)

    def release_clipping_mask(self, layer: Layer | None = None) -> bool:
        return self.set_layer_clipped(layer, False)

    def toggle_clipping_mask(self, layer: Layer | None = None) -> bool:
        target = layer if layer is not None else self._active
        if target is None:
            return False
        return self.set_layer_clipped(target, not bool(getattr(target, "clipped", False)))

    def clip_base_alpha(self, layer: Layer | None) -> np.ndarray | None:
        """Alfa efectivo (tamaño del lienzo) de la base de recorte."""
        if layer is None or not getattr(layer, "clipped", False):
            return None
        base = self.clip_base_layer(layer)
        if base is None or not base.visible:
            return None
        raster = np.asarray(self._transformed_image(base))
        return np.ascontiguousarray(raster[..., 3])

    def clip_alpha_local(self, layer: Layer | None) -> np.ndarray | None:
        """Alfa de recorte expresado en píxeles locales de la capa recortada."""
        alpha = self.clip_base_alpha(layer)
        if alpha is None:
            return None
        source = Image.fromarray(alpha, "L")
        local = source.transform(
            (layer.width, layer.height),
            Image.Transform.AFFINE,
            self._doc_to_local_coefficients(layer),
            resample=Image.Resampling.BILINEAR,
        )
        return np.asarray(local, dtype=np.uint8)

    # ---------------------------------------------------------------- guías
    def add_guide(self, orientation: str, position: float):
        guide = self.guides.add(orientation, position)
        self.guides_changed.emit()
        return guide

    def remove_guide(self, guide) -> bool:
        if not self.guides.remove(guide):
            return False
        self.guides_changed.emit()
        return True

    def move_guide(self, guide, position: float) -> bool:
        if abs(guide.position - float(position)) < 1e-6:
            return False
        guide.position = float(position)
        self.guides_changed.emit()
        return True

    def clear_guides(self) -> None:
        if not len(self.guides):
            return
        self.guides.clear()
        self.guides_changed.emit()

    def set_guides_visible(self, visible: bool) -> None:
        self.guides.visible = bool(visible)
        self.guides_changed.emit()

    def set_guides_locked(self, locked: bool) -> None:
        self.guides.locked = bool(locked)
        self.guides_changed.emit()

    def set_snap_enabled(self, enabled: bool) -> None:
        self.snap_enabled = bool(enabled)
        self.guides_changed.emit()

    def set_grid_visible(self, visible: bool) -> None:
        self.show_grid = bool(visible)
        self.guides_changed.emit()

    def set_grid_size(self, size: int) -> None:
        self.grid_size = max(4, int(size))
        self.guides_changed.emit()

    def guide_from_layer(self, layer: Layer | None = None, orientation: str = "h"):
        """Crea una guía en el borde de la capa o forma indicada."""
        target = layer if layer is not None else self._active
        if target is None:
            return None
        left, top, width, height = self.layer_bounds(target)
        position = top if orientation == "h" else left
        return self.add_guide(orientation, position)

    # ------------------------------------------------------- objetivo de snap
    def snap_targets(self, exclude: list | None = None) -> tuple[list[float], list[float]]:
        if not self.snap_enabled:
            return [], []
        return collect_targets(self, exclude)

    def snap_rect(
        self, rect: tuple[float, float, float, float], threshold: float, exclude: list | None = None
    ):
        xs, ys = self.snap_targets(exclude)
        return snap_rect(rect, xs, ys, threshold)

    def snap_document_point(
        self, x: float, y: float, threshold: float, exclude: list | None = None
    ):
        xs, ys = self.snap_targets(exclude)
        return snap_point(x, y, xs, ys, threshold)

    # ------------------------------------------------------ mesas de trabajo
    def active_artboard(self) -> Artboard | None:
        if not self.artboards:
            return None
        index = max(0, min(int(self.active_artboard_index), len(self.artboards) - 1))
        return self.artboards[index]

    def set_active_artboard(self, index: int) -> bool:
        if not 0 <= int(index) < len(self.artboards):
            return False
        if int(index) == self.active_artboard_index:
            return False
        self.active_artboard_index = int(index)
        self.artboards_changed.emit()
        return True

    def add_artboard(self, name: str | None = None, duplicate: bool = False) -> Artboard:
        """Añade una mesa de trabajo a la derecha (o copia la activa)."""
        gap = 40.0
        current = self.active_artboard()
        if duplicate and current is not None:
            artboard = current.copy(
                name or f"{current.name} copia",
                dx=current.width + gap,
                dy=0.0,
            )
        else:
            right = max((board.right for board in self.artboards), default=0.0)
            artboard = Artboard(
                name or f"Mesa de trabajo {len(self.artboards) + 1}",
                right + gap if self.artboards else 0.0,
                0.0,
                float(self.width),
                float(self.height),
            )
        self.artboards.append(artboard)
        self.active_artboard_index = len(self.artboards) - 1
        self._grow_to_artboards()
        self.artboards_changed.emit()
        self.canvas_changed.emit()
        return artboard

    def remove_artboard(self, index: int | None = None) -> bool:
        if len(self.artboards) <= 1:
            return False
        target = self.active_artboard_index if index is None else int(index)
        if not 0 <= target < len(self.artboards):
            return False
        del self.artboards[target]
        self.active_artboard_index = max(0, min(target, len(self.artboards) - 1))
        self.artboards_changed.emit()
        return True

    def _grow_to_artboards(self) -> None:
        """Amplía el lienzo para que quepan todas las mesas de trabajo."""
        if not self.artboards:
            return
        right = max(board.right for board in self.artboards)
        bottom = max(board.bottom for board in self.artboards)
        self.width = max(1, int(np.ceil(right)))
        self.height = max(1, int(np.ceil(bottom)))

    def set_artboards(self, artboards: list[Artboard], active: int = 0) -> None:
        self.artboards = list(artboards) or [
            Artboard("Mesa de trabajo 1", 0, 0, self.width, self.height)
        ]
        self.active_artboard_index = max(0, min(int(active), len(self.artboards) - 1))
        self._grow_to_artboards()
        self.artboards_changed.emit()

    def artboard_crop(self, index: int | None = None) -> tuple[int, int, int, int] | None:
        """Área de recorte (x, y, ancho, alto) de una mesa de trabajo."""
        if not self.artboards:
            return None
        target = self.active_artboard_index if index is None else int(index)
        if not 0 <= target < len(self.artboards):
            return None
        board = self.artboards[target]
        x = max(0, int(round(board.x)))
        y = max(0, int(round(board.y)))
        width = max(1, int(round(board.width)))
        height = max(1, int(round(board.height)))
        width = min(width, self.width - x) if x < self.width else 1
        height = min(height, self.height - y) if y < self.height else 1
        return x, y, max(1, width), max(1, height)

    # ------------------------------------------------------------------- capas
    def add_layer(
        self,
        layer: Layer,
        fit: bool = True,
        center: bool = True,
        record: bool = True,
        label: str = "Añadir capa",
    ) -> Layer:
        """Añade una capa encima de la pila y la deja activa."""
        before = self.capture_state() if record else None
        if fit:
            max_w, max_h = self.width * 0.9, self.height * 0.9
            scale = min(1.0, max_w / layer.width, max_h / layer.height)
            layer.transform.scale_x = layer.transform.scale_y = max(scale, MIN_SCALE)
        if center:
            layer.transform.x = self.width / 2
            layer.transform.y = self.height / 2
        if getattr(layer, "kind", "raster") == "adjustment":
            layer._document = self
        self.layers.append(layer)
        self._active = layer
        if record and before is not None:
            self.history.push(MetaCommand(self, before, self.capture_state(), label))
        self.layers_changed.emit()
        self.active_layer_changed.emit(layer)
        return layer

    def _next_blank_name(self) -> str:
        """Nombre libre del estilo "Capa 3" para una nueva capa vacía."""
        used = {layer.name for layer in self.layers}
        index = len(self.layers) + 1
        while f"Capa {index}" in used:
            index += 1
        return f"Capa {index}"

    def add_blank_layer(self, name: str | None = None, record: bool = True) -> Layer:
        """Añade una capa ráster transparente del tamaño exacto del lienzo."""
        pixels = np.zeros((max(1, self.height), max(1, self.width), 4), dtype=np.uint8)
        layer = Layer(name or self._next_blank_name(), pixels)
        layer.transform.scale_x = layer.transform.scale_y = 1.0
        return self.add_layer(
            layer, fit=False, center=True, record=record, label="Nueva capa vacía"
        )

    def add_adjustment_layer(
        self, adjustment: str = "brightness", params: dict | None = None, name: str | None = None
    ):
        """Capa de ajuste no destructiva del tamaño del lienzo (Fase 9)."""
        from core.adjustment_layer import ADJUSTMENT_LABELS, AdjustmentLayer

        layer = AdjustmentLayer(
            name or ADJUSTMENT_LABELS.get(adjustment, "Ajuste"),
            adjustment,
            params,
            self.width,
            self.height,
        )
        layer.transform.scale_x = layer.transform.scale_y = 1.0
        layer._document = self
        self.add_layer(layer, fit=False, center=True, label="Capa de ajuste")
        return layer

    def set_adjustment(self, layer, adjustment: str, params: dict | None = None) -> bool:
        """Cambia el tipo de ajuste de una capa no destructiva (deshacible)."""
        if layer is None or getattr(layer, "kind", "raster") != "adjustment":
            return False
        before = self.capture_state()
        if not layer.set_adjustment(adjustment, params):
            return False
        self.history.push(
            MetaCommand(self, before, self.capture_state(), "Cambiar ajuste")
        )
        self.layer_changed.emit(layer)
        self.layers_changed.emit()
        return True

    def set_vector_style(
        self,
        layer,
        fill: str | None = None,
        stroke: str | None = None,
        width: int | None = None,
        record: bool = True,
    ) -> bool:
        """Edita relleno/contorno de un trazado vectorial en vivo (Fase 9)."""
        if layer is None or getattr(layer, "kind", "raster") != "vector":
            return False
        components = getattr(layer, "components", None) or []
        if not components:
            return False
        before = self.capture_state() if record else None
        for component in components:
            if fill is not None and component.fill is not None:
                component.fill = fill
            if stroke is not None and component.stroke is not None:
                component.stroke = stroke
            if width is not None and component.stroke_width:
                component.stroke_width = float(width)
        layer._array_cache = None
        if record and before is not None:
            self.history.push(
                MetaCommand(self, before, self.capture_state(), "Estilo vectorial")
            )
        self.notify_layer_pixels(layer)
        self.layer_changed.emit(layer)
        self.layers_changed.emit()
        return True

    def set_adjustment_params(self, layer, params: dict, record: bool = False) -> bool:
        """Edita parámetros del ajuste en vivo (opcionalmente deshacible)."""
        if layer is None or getattr(layer, "kind", "raster") != "adjustment":
            return False
        before = self.capture_state() if record else None
        if not layer.set_params(params):
            return False
        if record and before is not None:
            self.history.push(
                MetaCommand(self, before, self.capture_state(), "Ajuste de capa")
            )
        self.layer_changed.emit(layer)
        self.layers_changed.emit()
        return True

    def ensure_paint_layer(self) -> Layer | None:
        """Capa donde pintar: la activa o una nueva si el lienzo está vacío.

        Devuelve ``None`` solo cuando la capa activa es vectorial (habría que
        rasterizarla). Con el documento sin capas crea "Capa 1" completa para
        que el primer trazo no se pierda.
        """
        layer = self._active
        if layer is not None:
            if getattr(layer, "kind", "raster") == "vector":
                return None
            if not layer.visible:
                return None
            return layer
        for candidate in reversed(self.layers):
            if candidate.visible and getattr(candidate, "kind", "raster") != "vector":
                self.set_active_layer(candidate)
                return candidate
        if any(getattr(item, "kind", "raster") == "vector" for item in self.layers):
            return None
        return self.add_blank_layer("Capa 1")

    def fill_selection_with(self, color: tuple[int, int, int]) -> bool:
        """Rellena toda la selección activa con un color (crea capa si hace falta)."""
        if self.selection is None:
            return False
        layer = self.ensure_paint_layer()
        if layer is None:
            return False
        return self.bucket_fill(0.0, 0.0, color, 0, True)

    def crop_to_selection(self) -> bool:
        """Recorta el lienzo al rectángulo de la selección activa."""
        if self.selection is None:
            return False
        bounds = self.selection.bounds
        if not bounds:
            return False
        x, y, width, height = bounds
        self.crop_canvas(x, y, width, height)
        self.clear_selection()
        return True

    def import_image(self, path: str | Path) -> Layer:
        """Carga un archivo de imagen como capa conservando su canal alfa."""
        file_path = Path(path)
        if file_path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            raise ValueError(f"Formato no soportado: {file_path.suffix}")

        with Image.open(file_path) as raw:
            image = ImageOps.exif_transpose(raw)
            image = image.convert("RGBA")
            image.load()

        return self.add_layer(Layer(file_path.stem or "Imagen", image), label="Importar capa")

    # ------------------------------------------------------------ texto y formas
    def add_text_layer(self, content: TextContent, x: float, y: float) -> Layer:
        """Crea una capa de texto colocando su esquina superior izquierda en (x, y)."""
        pixels = render_text(content)
        layer = Layer(content.label(), pixels)
        layer.text = content
        layer.transform.scale_x = layer.transform.scale_y = 1.0
        layer.transform.x = x + layer.width / 2.0
        layer.transform.y = y + layer.height / 2.0
        self.add_layer(layer, fit=False, center=False, label="Texto")
        self.layers_changed.emit()
        return layer

    def set_text(self, layer: Layer, content: TextContent, label: str = "Editar texto") -> bool:
        """Reescribe el texto de una capa conservando su centro y transformación."""
        if layer.text == content:
            return False
        before_text = layer.text
        before_pixels = layer.pixels.copy()
        pixels = render_text(content)
        layer.set_pixels(pixels)
        layer.text = content
        layer.name = content.label()
        self.history.push(
            LayerContentCommand(
                self, layer, before_text, before_pixels, content, pixels, label
            )
        )
        self.notify_layer_pixels(layer)
        self.layer_changed.emit(layer)
        self.layers_changed.emit()
        return True

    def add_shape(
        self,
        kind: str,
        start: tuple[float, float],
        end: tuple[float, float],
        fill: tuple[int, int, int] | None,
        stroke: tuple[int, int, int],
        width: int = 4,
        constrain: bool = False,
    ) -> Layer | None:
        """Dibuja una forma vectorial como capa nueva en coordenadas de documento."""
        pixels, offset_x, offset_y = render_shape(kind, start, end, fill, stroke, width, constrain)
        if pixels.shape[0] < 1 or pixels.shape[1] < 1:
            return None
        layer = Layer(SHAPE_LABELS.get(kind, "Forma"), pixels)
        layer.transform.scale_x = layer.transform.scale_y = 1.0
        layer.transform.x = offset_x + layer.width / 2.0
        layer.transform.y = offset_y + layer.height / 2.0
        self.add_layer(layer, fit=False, center=False, label=SHAPE_LABELS.get(kind, "Forma"))
        return layer

    # ------------------------------------------------------------ vectorial
    def is_vector_layer(self, layer: Layer | None) -> bool:
        return layer is not None and getattr(layer, "kind", "raster") == "vector"

    def add_vector_layer(
        self,
        name: str = "Trazado",
        components: list | None = None,
        record: bool = True,
    ):
        """Crea una capa vectorial del tamaño del lienzo y la deja activa."""
        from core.vector import VectorLayer

        layer = VectorLayer(name, self.width, self.height, components)
        layer.transform.scale_x = layer.transform.scale_y = 1.0
        layer.transform.x = self.width / 2.0
        layer.transform.y = self.height / 2.0
        self.add_layer(layer, fit=False, center=False, record=record, label="Capa vectorial")
        return layer

    def add_vector_component(
        self,
        layer: Layer | None,
        component,
        label: str | None = None,
    ):
        """Añade un trazado a una capa vectorial (la crea si hace falta)."""
        from core.vector import VectorLayer

        if not self.is_vector_layer(layer):
            layer = None
        before = self.capture_state()
        if layer is None:
            layer = self.add_vector_layer(
                label or getattr(component, "name", "Trazado"),
                record=False,
            )
        layer.add_component(component)
        self.history.push(MetaCommand(self, before, self.capture_state(), label or "Añadir trazado"))
        self.layer_changed.emit(layer)
        self.layers_changed.emit()
        return layer

    def add_vector_shape(
        self,
        kind: str,
        start: tuple[float, float],
        end: tuple[float, float],
        fill: tuple[int, int, int] | None = None,
        stroke: tuple[int, int, int] | None = None,
        width: int = 4,
        constrain: bool = False,
        radius: float = 0.0,
        sides: int = 6,
        star_ratio: float = 0.5,
        boolean: str = "combine",
    ):
        """Crea o amplía una capa vectorial con una forma editable."""
        from core.vector import VECTOR_SHAPE_LABELS, shape_component

        if constrain:
            end = constrain_points(kind, start, end)
        component = shape_component(
            kind,
            start,
            end,
            fill=_hex_color(fill),
            stroke=_hex_color(stroke),
            stroke_width=float(width),
            radius=float(radius),
            sides=int(sides),
            star_ratio=float(star_ratio),
            boolean=boolean,
            name=VECTOR_SHAPE_LABELS.get(kind, "Forma"),
        )
        layer = self.active_layer if self.is_vector_layer(self.active_layer) else None
        layer = self.add_vector_component(
            layer, component, label=VECTOR_SHAPE_LABELS.get(kind, "Forma")
        )
        return layer, component

    def set_vector_components(self, layer, components: list, label: str = "Editar trazado") -> bool:
        """Sustituye los trazados de una capa vectorial (deshacible)."""
        if not self.is_vector_layer(layer):
            return False
        before = self.capture_state()
        layer.components = [component.copy() for component in components]
        layer.touch()
        if not self.push_state_command(before, label):
            self.layer_changed.emit(layer)
            return False
        self.layer_changed.emit(layer)
        return True

    def combine_vector_components(self, layer) -> int:
        """Fusiona los trazados de la capa en el resultado booleano definitivo."""
        if not self.is_vector_layer(layer) or not layer.components:
            return 0
        before = self.capture_state()
        count = layer.combine_components()
        self.history.push(MetaCommand(self, before, self.capture_state(), "Combinar componentes"))
        self.layer_changed.emit(layer)
        self.layers_changed.emit()
        return count

    def rasterize_vector_layer(self, layer: Layer | None = None, record: bool = True) -> Layer | None:
        """Convierte una capa vectorial en capa de píxeles conservando su aspecto."""
        source = layer if layer is not None else self._active
        if not self.is_vector_layer(source):
            return None
        index = self.layer_index(source)
        if index < 0:
            return None
        before = self.capture_state() if record else None
        transform = source.transform
        pixels = np.array(source.render_array(), dtype=np.uint8, copy=True)
        flattened = Layer(
            source.name,
            pixels,
            LayerTransform(
                x=transform.x,
                y=transform.y,
                rotation=transform.rotation,
                scale_x=transform.scale_x,
                scale_y=transform.scale_y,
            ),
        )
        flattened.visible = source.visible
        flattened.opacity = source.opacity
        flattened.blend_mode = source.blend_mode
        flattened.effects = source.effects
        flattened.mask = None if source.mask is None else source.mask.copy()
        flattened.editing_mask = source.editing_mask
        self.layers[index] = flattened
        self._active = flattened
        if record and before is not None:
            self.history.push(MetaCommand(self, before, self.capture_state(), "Rasterizar capa"))
        self.layers_changed.emit()
        self.active_layer_changed.emit(flattened)
        return flattened

    def remove_layer(self, layer: Layer, record: bool = True) -> None:
        index = self.layer_index(layer)
        if index < 0:
            return
        before = self.capture_state() if record else None
        del self.layers[index]
        if self._active is layer:
            self._active = self.layers[min(index, len(self.layers) - 1)] if self.layers else None
            self.active_layer_changed.emit(self._active)
        if record and before is not None:
            self.history.push(MetaCommand(self, before, self.capture_state(), "Eliminar capa"))
        self.layers_changed.emit()

    def move_layer(self, layer: Layer, delta: int, record: bool = True) -> bool:
        """Mueve la capa `delta` posiciones (+1 = hacia arriba)."""
        index = self.layer_index(layer)
        if index < 0:
            return False
        target = index + delta
        if not 0 <= target < len(self.layers):
            return False
        before = self.capture_state() if record else None
        self.layers.insert(target, self.layers.pop(index))
        if record and before is not None:
            self.history.push(MetaCommand(self, before, self.capture_state(), "Reordenar capas"))
        self.layers_changed.emit()
        return True

    def set_active_layer(self, layer: Layer | None) -> None:
        if layer is not None and self.layer_index(layer) < 0:
            layer = None
        if layer is self._active:
            return
        self._active = layer
        self.active_layer_changed.emit(layer)

    def set_layer_visible(self, layer: Layer, visible: bool, record: bool = True) -> None:
        if layer.visible == bool(visible):
            return
        before = self.capture_state() if record else None
        layer.visible = bool(visible)
        if record and before is not None:
            self.history.push(MetaCommand(self, before, self.capture_state(), "Visibilidad"))
        self.layer_changed.emit(layer)

    def set_layer_opacity(self, layer: Layer, opacity: float, record: bool = True) -> None:
        before = self.capture_state() if record else None
        layer.opacity = min(1.0, max(0.0, float(opacity)))
        if record and before is not None:
            self.history.push(MetaCommand(self, before, self.capture_state(), "Opacidad"))
        self.layer_changed.emit(layer)

    def set_blend_mode(self, layer: Layer, mode: str, record: bool = True) -> bool:
        """Cambia el modo de fusión de una capa (deshacible)."""
        from core.blending import BLEND_LABELS

        if mode not in BLEND_LABELS or layer.blend_mode == mode:
            return False
        before = self.capture_state() if record else None
        layer.blend_mode = mode
        if record and before is not None:
            self.history.push(MetaCommand(self, before, self.capture_state(), "Modo de fusión"))
        self.layer_changed.emit(layer)
        return True

    def set_layer_effects(self, layer: Layer, effects: LayerEffects, record: bool = True) -> bool:
        """Aplica estilos de capa no destructivos (contorno, sombra, resplandor)."""
        if layer.effects == effects:
            return False
        before = self.capture_state() if record else None
        layer.effects = effects
        if record and before is not None:
            self.history.push(MetaCommand(self, before, self.capture_state(), "Estilos de capa"))
        self.layer_changed.emit(layer)
        return True

    def push_state_command(self, before: DocumentState, label: str) -> bool:
        """Registra un estado previo como comando deshacible."""
        if before == self.capture_state():
            return False
        self.history.push(MetaCommand(self, before, self.capture_state(), label))
        return True

    def update_transform(self, layer: Layer, **changes: float) -> None:
        transform = layer.transform
        for key, value in changes.items():
            if not hasattr(transform, key):
                raise AttributeError(f"Transformación sin campo: {key}")
            setattr(transform, key, float(value))
        self.layer_changed.emit(layer)

    # -------------------------------------------------------------- selección
    def set_selection(self, selection: Selection | None) -> None:
        if selection is not None and selection.is_empty:
            selection = None
        if selection is not None:
            height, width = self.height, self.width
            if selection.height != height or selection.width != width:
                mask = np.zeros((height, width), dtype=bool)
                share_h = min(height, selection.height)
                share_w = min(width, selection.width)
                mask[:share_h, :share_w] = selection.mask[:share_h, :share_w]
                selection = Selection(mask, selection.outline)
        self.selection = selection
        self.selection_changed.emit()

    def clear_selection(self) -> None:
        if self.selection is not None:
            self.selection = None
            self.selection_changed.emit()

    def invert_selection(self) -> None:
        if self.selection is None:
            self.set_selection(Selection.all(self.width, self.height))
        else:
            self.set_selection(self.selection.inverted())

    def select_all(self) -> None:
        self.set_selection(Selection.all(self.width, self.height))

    def selection_local_mask(self, layer: Layer) -> np.ndarray | None:
        """Máscara de selección expresada en píxeles locales de la capa."""
        if self.selection is None or layer is None:
            return None
        mask_image = Image.fromarray((self.selection.mask * 255).astype(np.uint8))
        local = mask_image.transform(
            (layer.width, layer.height),
            Image.Transform.AFFINE,
            self._doc_to_local_coefficients(layer),
            resample=Image.Resampling.NEAREST,
        )
        return np.asarray(local) > 127

    def _doc_to_local_coefficients(self, layer: Layer) -> tuple[float, float, float, float, float, float]:
        transform = layer.transform
        angle = radians(transform.rotation)
        cos_a, sin_a = cos(angle), sin(angle)
        scale_x = transform.scale_x or MIN_SCALE
        scale_y = transform.scale_y or MIN_SCALE
        half_w, half_h = layer.width / 2.0, layer.height / 2.0
        a = cos_a * scale_x
        b = -sin_a * scale_y
        c = transform.x - cos_a * scale_x * half_w + sin_a * scale_y * half_h
        d = sin_a * scale_x
        e = cos_a * scale_y
        f = transform.y - sin_a * scale_x * half_w - cos_a * scale_y * half_h
        return a, b, c, d, e, f

    def doc_to_layer(self, layer: Layer, x: float, y: float) -> tuple[float, float]:
        transform = layer.transform
        dx, dy = x - transform.x, y - transform.y
        angle = radians(transform.rotation)
        cos_a, sin_a = cos(angle), sin(angle)
        scale_x = transform.scale_x or MIN_SCALE
        scale_y = transform.scale_y or MIN_SCALE
        local_x = (cos_a * dx + sin_a * dy) / scale_x
        local_y = (-sin_a * dx + cos_a * dy) / scale_y
        return local_x + layer.width / 2.0, local_y + layer.height / 2.0

    def layer_scale(self, layer: Layer) -> float:
        transform = layer.transform
        return max((abs(transform.scale_x) + abs(transform.scale_y)) / 2.0, 1e-6)

    # ----------------------------------------------------------- edición píxeles
    def notify_layer_pixels(self, layer: Layer) -> None:
        self.layer_pixels_changed.emit(layer)

    def commit_pixel_edit(
        self,
        layer: Layer,
        rect: tuple[int, int, int, int],
        before: np.ndarray,
        after: np.ndarray,
        label: str,
    ) -> bool:
        if np.array_equal(before, after):
            return False
        self.history.push(PixelPatchCommand(self, layer, rect, before, after, label))
        self.notify_layer_pixels(layer)
        return True

    def commit_layer_pixels(
        self, layer: Layer, before: np.ndarray, label: str = "Ajuste"
    ) -> bool:
        """Registra el estado actual de los píxeles frente a una copia previa."""
        after = np.array(layer.pixels, dtype=np.uint8, copy=True)
        rect = (0, 0, layer.width, layer.height)
        return self.commit_pixel_edit(layer, rect, before, after, label)

    def heal_layer(self, layer: Layer, mask: np.ndarray, label: str = "Corrector") -> bool:
        """Corrige las imperfecciones marcadas por `mask` (coords. de la capa)."""
        if layer is None or mask is None or not np.asarray(mask).any():
            return False
        before = layer.pixels.copy()
        layer.set_pixels(heal_pixels(layer.pixels, mask))
        return self.commit_layer_pixels(layer, before, label)

    def remove_layer_background(
        self, layer: Layer, tolerance: int = 32, feather: float = 1.4
    ) -> bool:
        """Hace transparente el fondo conectado a los bordes de la capa."""
        if layer is None:
            return False
        before = layer.pixels.copy()
        result, mask = remove_background(layer.pixels, tolerance, feather)
        if not mask.any():
            return False
        layer.set_pixels(result)
        return self.commit_layer_pixels(layer, before, "Quitar fondo")

    # ---------------------------------------------------------------- máscaras
    def notify_mask_changed(self, layer: Layer) -> None:
        """Refresca lienzo y panel tras cambiar una máscara de capa."""
        self.mask_changed.emit(layer)
        self.layer_changed.emit(layer)

    def add_layer_mask(self, layer: Layer, record: bool = True) -> bool:
        """Añade una máscara blanca no destructiva (todo visible)."""
        if layer is None or layer.mask is not None:
            return False
        before = self.capture_state() if record else None
        layer.mask = None
        mask = layer.add_mask()
        layer.editing_mask = True
        if record and before is not None:
            self.history.push(
                MaskPresenceCommand(self, layer, None, mask, "Añadir máscara")
            )
        self.notify_mask_changed(layer)
        self.layers_changed.emit()
        return True

    def remove_layer_mask(self, layer: Layer, record: bool = True) -> bool:
        """Elimina la máscara y devuelve la capa a su estado original."""
        if layer is None or layer.mask is None:
            return False
        before_mask = layer.mask.copy()
        layer.mask = None
        layer.editing_mask = False
        if record:
            self.history.push(
                MaskPresenceCommand(
                    self, layer, before_mask, None, "Quitar máscara"
                )
            )
        self.notify_mask_changed(layer)
        self.layers_changed.emit()
        return True

    def invert_layer_mask(self, layer: Layer, record: bool = True) -> bool:
        """Invierte la máscara (oculta lo revelado y viceversa)."""
        if layer is None or layer.mask is None:
            return False
        before = layer.mask.copy()
        layer.mask = 255 - layer.mask
        if record:
            self.history.push(
                MaskPatchCommand(
                    self,
                    layer,
                    (0, 0, layer.width, layer.height),
                    before,
                    layer.mask.copy(),
                    "Invertir máscara",
                )
            )
        self.notify_mask_changed(layer)
        return True

    def toggle_mask_edit(self, layer: Layer | None = None) -> bool:
        """Alterna entre editar la imagen o la máscara de la capa."""
        target = layer if layer is not None else self._active
        if target is None or target.mask is None:
            return False
        target.editing_mask = not target.editing_mask
        self.layer_changed.emit(target)
        self.active_layer_changed.emit(self._active)
        return target.editing_mask

    def commit_mask_edit(
        self,
        layer: Layer,
        rect: tuple[int, int, int, int],
        before: np.ndarray,
        after: np.ndarray,
        label: str = "Máscara",
    ) -> bool:
        """Registra en el historial un cambio parcial de la máscara."""
        if np.array_equal(before, after):
            return False
        self.history.push(MaskPatchCommand(self, layer, rect, before, after, label))
        self.notify_mask_changed(layer)
        return True

    def flip_layer(self, layer: Layer, horizontal: bool = True, record: bool = True) -> bool:
        """Voltea el contenido de la capa sobre su propio centro."""
        if layer is None:
            return False
        if self.is_vector_layer(layer):
            # Los trazados se reflejan sin perder sus anclas ni curvas.
            before = self.capture_state() if record else None
            for component in layer.components:
                for anchor in component.anchors:
                    if horizontal:
                        anchor.x = layer.width - anchor.x
                        anchor.in_x, anchor.out_x = -anchor.in_x, -anchor.out_x
                    else:
                        anchor.y = layer.height - anchor.y
                        anchor.in_y, anchor.out_y = -anchor.in_y, -anchor.out_y
            layer.touch()
            if record and before is not None:
                self.history.push(
                    MetaCommand(
                        self,
                        before,
                        self.capture_state(),
                        "Voltear horizontal" if horizontal else "Voltear vertical",
                    )
                )
            self.layer_changed.emit(layer)
            self.layers_changed.emit()
            return True
        before = layer.pixels.copy() if record else None
        flipped = np.fliplr(layer.pixels) if horizontal else np.flipud(layer.pixels)
        layer.set_pixels(np.ascontiguousarray(flipped))
        if layer.mask is not None:
            mask_before = layer.mask.copy()
            flipped_mask = np.fliplr(layer.mask) if horizontal else np.flipud(layer.mask)
            layer.mask = np.ascontiguousarray(flipped_mask)
            if record:
                self.history.push(
                    MaskPatchCommand(
                        self,
                        layer,
                        (0, 0, layer.width, layer.height),
                        mask_before,
                        layer.mask.copy(),
                        "Voltear máscara",
                    )
                )
            self.notify_mask_changed(layer)
        if record and before is not None and self.commit_layer_pixels(
            layer, before, "Voltear horizontal" if horizontal else "Voltear vertical"
        ):
            self.layer_changed.emit(layer)
            return True
        self.notify_layer_pixels(layer)
        return True

    def duplicate_layer(self, layer: Layer | None = None, record: bool = True) -> Layer | None:
        """Duplica una capa (píxeles, transformación, texto, fusión y fx)."""
        source = layer if layer is not None else self._active
        if source is None:
            return None
        before = self.capture_state() if record else None
        index = self.layer_index(source)
        if index < 0:
            return None
        transform = source.transform
        if self.is_vector_layer(source):
            from core.vector import VectorLayer

            copy = VectorLayer(
                f"{source.name} copia",
                source.width,
                source.height,
                [component.copy() for component in source.components],
            )
            copy.transform = LayerTransform(
                x=transform.x,
                y=transform.y,
                rotation=transform.rotation,
                scale_x=transform.scale_x,
                scale_y=transform.scale_y,
            )
        else:
            copy = Layer(
                f"{source.name} copia",
                source.pixels,
                LayerTransform(
                    x=transform.x,
                    y=transform.y,
                    rotation=transform.rotation,
                    scale_x=transform.scale_x,
                    scale_y=transform.scale_y,
                ),
            )
        copy.visible = source.visible
        copy.opacity = source.opacity
        copy.blend_mode = source.blend_mode
        copy.effects = source.effects
        copy.text = source.text
        copy.mask = None if source.mask is None else source.mask.copy()
        copy.editing_mask = False
        self.layers.insert(index + 1, copy)
        self._active = copy
        if record and before is not None:
            self.history.push(MetaCommand(self, before, self.capture_state(), "Duplicar capa"))
        self.layers_changed.emit()
        self.active_layer_changed.emit(copy)
        return copy

    def replace_content(
        self,
        width: int,
        height: int,
        layers: list[Layer],
        active_index: int | None = None,
        guides: GuideSet | None = None,
        artboards: list[Artboard] | None = None,
        active_artboard: int = 0,
    ) -> None:
        """Sustituye todo el documento (abrir proyecto) y limpia el historial."""
        self.width = max(1, int(width))
        self.height = max(1, int(height))
        self.layers = list(layers)
        for layer in self.layers:
            if getattr(layer, "kind", "raster") == "adjustment":
                layer._document = self
        if active_index is not None and 0 <= active_index < len(self.layers):
            self._active = self.layers[active_index]
        else:
            self._active = self.layers[-1] if self.layers else None
        self.selection = None
        self.layer_selection = []
        if guides is not None:
            self.guides = guides
        if artboards is not None:
            self.set_artboards(artboards, active_artboard)
        self.history.clear()
        self.canvas_changed.emit()
        self.layers_changed.emit()
        self.active_layer_changed.emit(self._active)
        self.selection_changed.emit()
        self.guides_changed.emit()
        self.layer_selection_changed.emit()

    def bucket_fill(
        self,
        x: float,
        y: float,
        color: tuple[int, int, int],
        tolerance: int,
        fill_selection: bool = False,
    ) -> bool:
        """Rellena un área contigua similar o toda la selección activa."""
        layer = self.active_layer
        if layer is None or not layer.visible:
            return False
        local_x, local_y = self.doc_to_layer(layer, x, y)
        local_selection = self.selection_local_mask(layer)

        if fill_selection and local_selection is not None:
            mask = local_selection.copy()
        else:
            if not (0 <= local_x < layer.width and 0 <= local_y < layer.height):
                return False
            mask = flood_mask(layer.pixels, local_x, local_y, tolerance)
            if local_selection is not None:
                mask &= local_selection
        if not mask.any():
            return False

        rows = np.flatnonzero(mask.any(axis=1))
        cols = np.flatnonzero(mask.any(axis=0))
        y0, y1 = int(rows[0]), int(rows[-1]) + 1
        x0, x1 = int(cols[0]), int(cols[-1]) + 1
        before = layer.pixels[y0:y1, x0:x1].copy()
        fill_mask(layer.pixels, mask, color)
        after = layer.pixels[y0:y1, x0:x1].copy()
        return self.commit_pixel_edit(
            layer, (x0, y0, x1 - x0, y1 - y0), before, after, "Relleno"
        )

    def apply_gradient(
        self,
        start: tuple[float, float],
        end: tuple[float, float],
        color_a: tuple[int, int, int],
        color_b: tuple[int, int, int],
        opacity: int = 100,
        kind: str = "linear",
    ) -> bool:
        layer = self.active_layer
        if layer is None or not layer.visible:
            return False
        local_start = self.doc_to_layer(layer, start[0], start[1])
        local_end = self.doc_to_layer(layer, end[0], end[1])
        local_selection = self.selection_local_mask(layer)
        before_pixels = layer.pixels.copy()
        if kind == "radial":
            from core.painting import apply_radial_gradient

            rect = apply_radial_gradient(
                layer, local_start, local_end, color_a, color_b, opacity, local_selection
            )
        else:
            rect = apply_linear_gradient(
                layer, local_start, local_end, color_a, color_b, opacity, local_selection
            )
        if rect is None:
            return False
        x0, y0, width, height = rect
        before = before_pixels[y0 : y0 + height, x0 : x0 + width]
        after = layer.pixels[y0 : y0 + height, x0 : x0 + width]
        return self.commit_pixel_edit(
            layer, (x0, y0, width, height), before, after, "Degradado"
        )

    def delete_selection(self) -> bool:
        """Borra el contenido seleccionado dejando transparencia real."""
        layer = self.active_layer
        if layer is None or self.selection is None:
            return False
        local = self.selection_local_mask(layer)
        if local is None or not local.any():
            return False
        rows = np.flatnonzero(local.any(axis=1))
        cols = np.flatnonzero(local.any(axis=0))
        y0, y1 = int(rows[0]), int(rows[-1]) + 1
        x0, x1 = int(cols[0]), int(cols[-1]) + 1
        before = layer.pixels[y0:y1, x0:x1].copy()
        region = layer.pixels[y0:y1, x0:x1]
        area = local[y0:y1, x0:x1]
        region[..., 3][area] = 0
        after = region.copy()
        return self.commit_pixel_edit(
            layer, (x0, y0, x1 - x0, y1 - y0), before, after, "Borrar selección"
        )

    def magic_wand(self, x: float, y: float, tolerance: int) -> bool:
        """Selecciona píxeles conectados de color similar bajo el cursor."""
        if not (0 <= x < self.width and 0 <= y < self.height):
            return False
        layer = self.active_layer
        raster = self.layer_raster(layer) if layer is not None else self.composite()
        mask = flood_mask(np.asarray(raster), int(round(x)), int(round(y)), tolerance)
        if not mask.any():
            return False
        self.set_selection(Selection(mask))
        return True

    # --------------------------------------------------------------- portapapeles
    def copy_selection(self) -> bool:
        layer = self.active_layer
        if layer is None:
            return False
        raster = np.array(self.layer_raster(layer))
        if self.selection is not None and self.selection.bounds is not None:
            x, y, width, height = self.selection.bounds
            crop = raster[y : y + height, x : x + width].copy()
            clip = self.selection.mask[y : y + height, x : x + width]
            crop[..., 3] = (crop[..., 3].astype(np.uint16) * clip).astype(np.uint8)
            self.clipboard = (crop, float(x), float(y))
        else:
            self.clipboard = (raster, 0.0, 0.0)
        return True

    def paste(self) -> Layer | None:
        if self.clipboard is None:
            return None
        pixels, x, y = self.clipboard
        layer = Layer("Pegado", pixels)
        layer.transform.x = x + layer.width / 2.0
        layer.transform.y = y + layer.height / 2.0
        layer.transform.scale_x = 1.0
        layer.transform.scale_y = 1.0
        return self.add_layer(layer, fit=False, center=False, label="Pegar capa")

    # -------------------------------------------------------------- composición
    def _transformed_image(self, layer: Layer) -> Image.Image:
        """Rasteriza la capa sobre el tamaño del lienzo aplicando su transformación."""
        transform = layer.transform
        width, height = layer.width, layer.height
        if (
            getattr(layer, "quad", None)
            or abs(getattr(transform, "skew_x", 0.0)) > 1e-6
            or abs(getattr(transform, "skew_y", 0.0)) > 1e-6
        ):
            return self._render_free_transform(layer)
        angle = radians(transform.rotation)
        cos_a, sin_a = cos(angle), sin(angle)
        scale_x = transform.scale_x or MIN_SCALE
        scale_y = transform.scale_y or MIN_SCALE

        a = cos_a / scale_x
        b = sin_a / scale_x
        c = (-transform.x * cos_a - transform.y * sin_a) / scale_x + width / 2
        d = -sin_a / scale_y
        e = cos_a / scale_y
        f = (transform.x * sin_a - transform.y * cos_a) / scale_y + height / 2

        return layer.display_image().transform(
            (self.width, self.height),
            Image.Transform.AFFINE,
            (a, b, c, d, e, f),
            resample=Image.Resampling.BICUBIC,
        )

    def _render_free_transform(self, layer: Layer) -> Image.Image:
        """Render de sesgar/distorsionar/perspectiva con QTransform (proyectiva)."""
        from PyQt6.QtGui import QImage, QPainter

        from core.transform import layer_qtransform

        source = np.ascontiguousarray(layer.display_pixels(), dtype=np.uint8)
        height, width = source.shape[:2]
        image = QImage(
            source.data,
            width,
            height,
            int(source.strides[0]),
            QImage.Format.Format_RGBA8888,
        ).copy()
        target = QImage(self.width, self.height, QImage.Format.Format_RGBA8888)
        target.fill(0)
        painter = QPainter(target)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setTransform(layer_qtransform(layer))
        painter.drawImage(0, 0, image)
        painter.end()
        converted = target.convertToFormat(QImage.Format.Format_RGBA8888)
        pointer = converted.bits()
        pointer.setsize(converted.sizeInBytes())
        buffer = np.frombuffer(pointer, dtype=np.uint8, count=converted.sizeInBytes())
        stride = converted.bytesPerLine() // 4
        array = buffer.reshape(self.height, stride, 4)[:, : self.width].copy()
        return Image.fromarray(np.ascontiguousarray(array), "RGBA")

    def layer_raster(self, layer: Layer) -> Image.Image:
        """Imagen de la capa rasterizada al tamaño del lienzo (coordenadas de documento)."""
        return self._transformed_image(layer)

    def _composite_layers(self, layers) -> np.ndarray:
        """Compuesto RGBA de una subpila (respeta ajustes no destructivos)."""
        canvas = np.zeros((self.height, self.width, 4), dtype=np.uint8)
        base_alpha: np.ndarray | None = None
        for layer in layers:
            if not layer.visible or layer.opacity <= 0.001:
                continue
            if getattr(layer, "kind", "raster") == "adjustment":
                # Evalúa el compuesto inferior y lo sustituye ajustado.
                if hasattr(layer, "render"):
                    canvas = layer.render(canvas)
                base_alpha = None
                continue
            if abs(layer.transform.scale_x) <= MIN_SCALE or abs(layer.transform.scale_y) <= MIN_SCALE:
                continue
            raster = np.asarray(self._transformed_image(layer))
            if layer.effects is not None and not layer.effects.is_empty:
                raster = render_layer_effects(raster, layer.effects, padding=0)
            if getattr(layer, "clipped", False) and base_alpha is not None:
                # Máscara de recorte: el alfa se multiplica por la silueta base.
                raster = np.array(raster, dtype=np.uint8, copy=True)
                raster[..., 3] = (
                    raster[..., 3].astype(np.uint16) * base_alpha.astype(np.uint16) // 255
                ).astype(np.uint8)
            else:
                base_alpha = np.ascontiguousarray(raster[..., 3])
            composite_rgba(canvas, raster, layer.blend_mode, layer.opacity)
        return canvas

    def composite(self) -> Image.Image:
        """Compone todas las capas visibles con su modo de fusión, opacidad y efectos."""
        return Image.fromarray(self._composite_layers(self.layers), "RGBA")

    def composite_below(self, layer) -> Image.Image:
        """Compuesto de las capas estrictamente inferiores a `layer`."""
        index = self.layer_index(layer)
        if index <= 0:
            return Image.fromarray(
                np.zeros((self.height, self.width, 4), dtype=np.uint8), "RGBA"
            )
        return Image.fromarray(self._composite_layers(self.layers[:index]), "RGBA")

    # ------------------------------------------------- Fase 9: retoque asistido
    def snap_to_edge(
        self,
        x: float,
        y: float,
        radius: int = 7,
        pixels: np.ndarray | None = None,
    ) -> tuple[int, int]:
        """Punto de mayor contraste cerca de (x, y): imán del lazo magnético."""
        image = np.asarray(pixels if pixels is not None else self.composite())
        height, width = image.shape[:2]
        gray = (
            image[..., 0].astype(np.float32) * 0.299
            + image[..., 1].astype(np.float32) * 0.587
            + image[..., 2].astype(np.float32) * 0.114
        )
        gradient_x = np.gradient(gray, axis=1)
        gradient_y = np.gradient(gray, axis=0)
        magnitude = np.hypot(gradient_x, gradient_y)
        cx = int(min(max(int(round(x)), 0), width - 1))
        cy = int(min(max(int(round(y)), 0), height - 1))
        radius = max(1, int(radius))
        x0, x1 = max(0, cx - radius), min(width, cx + radius + 1)
        y0, y1 = max(0, cy - radius), min(height, cy + radius + 1)
        window = magnitude[y0:y1, x0:x1]
        if window.size == 0 or float(window.max()) <= 1e-6:
            return cx, cy
        index = int(np.argmax(window))
        row, col = divmod(index, window.shape[1])
        return x0 + col, y0 + row

    def patch_selection(
        self,
        layer: Layer | None = None,
        source: tuple[float, float] | None = None,
        feather: int = 6,
    ) -> bool:
        """Parche: clona textura del origen mezclando la iluminación del destino."""
        layer = layer or self.active_layer
        if layer is None or self.selection is None or self.selection.is_empty:
            return False
        if getattr(layer, "kind", "raster") != "raster":
            return False
        bounds = self.selection.bounds
        if bounds is None:
            return False
        x0, y0, width, height = bounds
        if source is None:
            source = (x0 - width / 2.0, y0)
        source_x = int(round(source[0] - x0))
        source_y = int(round(source[1] - y0))

        pixels = layer.pixels
        canvas_height, canvas_width = pixels.shape[:2]
        destination = pixels[y0 : y0 + height, x0 : x0 + width].astype(np.float32)
        source_patch = np.zeros_like(destination)
        src_x0, src_y0 = x0 + source_x, y0 + source_y
        if src_x0 < 0:
            source_x -= src_x0
            src_x0 = 0
        if src_y0 < 0:
            source_y -= src_y0
            src_y0 = 0
        copy_width = min(width, canvas_width - src_x0)
        copy_height = min(height, canvas_height - src_y0)
        if copy_width <= 0 or copy_height <= 0:
            return False
        source_patch[:copy_height, :copy_width] = pixels[
            src_y0 : src_y0 + copy_height, src_x0 : src_x0 + copy_width
        ]

        alpha = self.selection.mask[y0 : y0 + height, x0 : x0 + width].astype(np.float32)
        feather = max(0, int(feather))
        if feather:
            from PIL import Image as PILImage, ImageFilter

            alpha_image = PILImage.fromarray((alpha * 255).astype(np.uint8), "L")
            alpha = np.asarray(alpha_image.filter(ImageFilter.GaussianBlur(feather))).astype(
                np.float32
            ) / 255.0

        def luminance(array: np.ndarray) -> np.ndarray:
            return (
                array[..., 0] * 0.299 + array[..., 1] * 0.587 + array[..., 2] * 0.114
            )

        overlap = alpha > 0.05
        delta = 0.0
        if overlap.any():
            delta = float(
                luminance(destination)[overlap].mean() - luminance(source_patch)[overlap].mean()
            )
        adjusted = np.clip(source_patch[..., :3] + delta, 0, 255)
        blended = destination.copy()
        blended[..., :3] = (
            destination[..., :3] * (1.0 - alpha[..., None])
            + adjusted * alpha[..., None]
        )
        after = np.clip(blended, 0, 255).astype(np.uint8)
        layer.pixels[y0 : y0 + height, x0 : x0 + width] = after
        self.commit_pixel_edit(
            layer, (x0, y0, width, height), destination.astype(np.uint8), after, "Parche"
        )
        return True
