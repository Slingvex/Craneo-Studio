"""Alineación y distribución exacta de capas y componentes vectoriales."""

from __future__ import annotations

from core.guides import layer_bounds

ALIGN_MODES: tuple[tuple[str, str], ...] = (
    ("left", "Izquierda"),
    ("center_h", "Centro horizontal"),
    ("right", "Derecha"),
    ("top", "Arriba"),
    ("center_v", "Centro vertical"),
    ("bottom", "Abajo"),
)

ALIGN_LABELS: dict[str, str] = dict(ALIGN_MODES)

DISTRIBUTE_MODES: tuple[tuple[str, str], ...] = (
    ("horizontal", "Distribuir horizontalmente"),
    ("vertical", "Distribuir verticalmente"),
)


def union_bounds(
    boxes: list[tuple[float, float, float, float]],
) -> tuple[float, float, float, float]:
    left = min(box[0] for box in boxes)
    top = min(box[1] for box in boxes)
    right = max(box[0] + box[2] for box in boxes)
    bottom = max(box[1] + box[3] for box in boxes)
    return left, top, right - left, bottom - top


def align_offset(
    box: tuple[float, float, float, float],
    reference: tuple[float, float, float, float],
    mode: str,
) -> tuple[float, float]:
    """Desplazamiento (dx, dy) para alinear la caja con la referencia."""
    x, y, width, height = box
    rx, ry, rw, rh = reference
    if mode == "left":
        return rx - x, 0.0
    if mode == "center_h":
        return rx + rw / 2.0 - (x + width / 2.0), 0.0
    if mode == "right":
        return rx + rw - (x + width), 0.0
    if mode == "top":
        return 0.0, ry - y
    if mode == "center_v":
        return 0.0, ry + rh / 2.0 - (y + height / 2.0)
    if mode == "bottom":
        return 0.0, ry + rh - (y + height)
    return 0.0, 0.0


def distribution_offsets(
    boxes: list[tuple[float, float, float, float]], axis: str
) -> list[tuple[float, float]]:
    """Reparte los centros de las cajas dejando fijos el primero y el último."""
    count = len(boxes)
    offsets = [(0.0, 0.0) for _ in range(count)]
    if count < 3:
        return offsets
    if axis == "horizontal":
        ordered = sorted(range(count), key=lambda index: boxes[index][0] + boxes[index][2] / 2.0)
        first = ordered[0]
        last = ordered[-1]
        start = boxes[first][0] + boxes[first][2] / 2.0
        end = boxes[last][0] + boxes[last][2] / 2.0
        step = (end - start) / (count - 1)
        for position, index in enumerate(ordered[1:-1], start=1):
            box = boxes[index]
            target = start + step * position
            offsets[index] = (target - (box[0] + box[2] / 2.0), 0.0)
        return offsets

    ordered = sorted(range(count), key=lambda index: boxes[index][1] + boxes[index][3] / 2.0)
    first = ordered[0]
    last = ordered[-1]
    start = boxes[first][1] + boxes[first][3] / 2.0
    end = boxes[last][1] + boxes[last][3] / 2.0
    step = (end - start) / (count - 1)
    for position, index in enumerate(ordered[1:-1], start=1):
        box = boxes[index]
        target = start + step * position
        offsets[index] = (0.0, target - (box[1] + box[3] / 2.0))
    return offsets


def align_layers(document, layers: list, mode: str) -> int:
    """Alinea capas contra el lienzo (una) o contra su caja común (varias)."""
    layers = [layer for layer in layers if document.layer_index(layer) >= 0]
    if not layers or mode not in ALIGN_LABELS:
        return 0
    boxes = [layer_bounds(layer) for layer in layers]
    if len(layers) == 1:
        reference = (0.0, 0.0, float(document.width), float(document.height))
    else:
        reference = union_bounds(boxes)
    moved = 0
    for layer, box in zip(layers, boxes):
        dx, dy = align_offset(box, reference, mode)
        if abs(dx) > 1e-6 or abs(dy) > 1e-6:
            layer.transform.x += dx
            layer.transform.y += dy
            moved += 1
    return moved


def distribute_layers(document, layers: list, axis: str) -> int:
    """Distribuye uniformemente los centros de tres o más capas."""
    layers = [layer for layer in layers if document.layer_index(layer) >= 0]
    if len(layers) < 3:
        return 0
    boxes = [layer_bounds(layer) for layer in layers]
    offsets = distribution_offsets(boxes, axis)
    moved = 0
    for layer, (dx, dy) in zip(layers, offsets):
        if abs(dx) > 1e-6 or abs(dy) > 1e-6:
            layer.transform.x += dx
            layer.transform.y += dy
            moved += 1
    return moved


def component_bounds(component) -> tuple[float, float, float, float]:
    box = component.bounds()
    return box.left(), box.top(), box.width(), box.height()


def align_components(layer, mode: str) -> int:
    """Alinea los trazados de una capa vectorial entre sí (o con su caja)."""
    components = getattr(layer, "components", [])
    if len(components) < 2 or mode not in ALIGN_LABELS:
        return 0
    boxes = [component_bounds(component) for component in components]
    reference = union_bounds(boxes)
    moved = 0
    for component, box in zip(components, boxes):
        dx, dy = align_offset(box, reference, mode)
        if abs(dx) > 1e-6 or abs(dy) > 1e-6:
            for anchor in component.anchors:
                anchor.x += dx
                anchor.y += dy
            moved += 1
    layer.touch()
    return moved


def distribute_components(layer, axis: str) -> int:
    """Distribuye uniformemente los centros de los trazados de una capa."""
    components = getattr(layer, "components", [])
    if len(components) < 3:
        return 0
    boxes = [component_bounds(component) for component in components]
    offsets = distribution_offsets(boxes, axis)
    moved = 0
    for component, (dx, dy) in zip(components, offsets):
        if abs(dx) > 1e-6 or abs(dy) > 1e-6:
            for anchor in component.anchors:
                anchor.x += dx
                anchor.y += dy
            moved += 1
    layer.touch()
    return moved
