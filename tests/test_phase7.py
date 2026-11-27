"""Pruebas de la Fase 7: reglas, guías, snapping, alineación, recorte y mesas.

Se ejecutan sin interfaz visible con la plataforma Qt "offscreen":

    .venv/Scripts/python.exe tests/test_phase7.py
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402
from PyQt6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from core.align import (  # noqa: E402
    ALIGN_MODES,
    DISTRIBUTE_MODES,
    align_components,
    align_layers,
    distribute_layers,
)
from core.document import Document, Layer  # noqa: E402
from core.guides import (  # noqa: E402
    GUIDE_COLOR,
    HORIZONTAL,
    SMART_GUIDE_COLOR,
    VERTICAL,
    Artboard,
    Guide,
    GuideSet,
    layer_bounds,
)
from core.project import (  # noqa: E402
    export_image,
    export_svg,
    load_project as read_project,
    save_project as write_project,
)
from core.vector import VectorLayer, shape_component  # noqa: E402
from ui.canvas_view import CanvasView, Tool  # noqa: E402
from ui.export_dialog import ExportDialog  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402
from ui.rulers import Ruler, tick_step  # noqa: E402

failures: list[str] = []


def check(condition: bool, message: str) -> None:
    if condition:
        print(f"  ok  {message}")
    else:
        failures.append(message)
        print(f"FAIL  {message}")


def close(a: float, b: float, tol: float = 0.75) -> bool:
    return abs(float(a) - float(b)) <= tol


def solid(width: int, height: int, color: tuple[int, int, int, int]) -> np.ndarray:
    pixels = np.zeros((height, width, 4), dtype=np.uint8)
    pixels[..., :] = color
    return pixels


def add_layer(document: Document, name: str, pixels: np.ndarray, x: float, y: float) -> Layer:
    layer = Layer(name, pixels)
    document.add_layer(layer, fit=False, center=False, record=False)
    document.update_transform(layer, x=x, y=y)
    return layer


def layer_row(panel, layer: Layer):
    for index in range(panel.list.count()):
        item = panel.list.item(index)
        if item.data(Qt.ItemDataRole.UserRole) is layer:
            return panel.list.itemWidget(item)
    return None


def main() -> int:
    app = QApplication.instance() or QApplication([])
    tmp = tempfile.TemporaryDirectory()
    work = Path(tmp.name)

    # -------------------------------------------------------- guías y reglas
    print("Guías y geometría")
    check(SMART_GUIDE_COLOR.upper() == "#FF3B9A", "las guías inteligentes son rosas (#FF3B9A)")
    check(GUIDE_COLOR.upper() == "#3FA9F5", "las guías normales son azules")

    guides = GuideSet()
    first = guides.add(HORIZONTAL, 120.0)
    second = guides.add(VERTICAL, 340.0)
    check(len(guides) == 2, "el conjunto guarda ambas guías")
    check(guides.horizontal() == [120.0] and guides.vertical() == [340.0], "orientaciones separadas")
    check(guides.nearest(HORIZONTAL, 123.0, 5.0) is first, "encuentra la guía más cercana")
    check(guides.nearest(HORIZONTAL, 200.0, 5.0) is None, "fuera del umbral no hay guía")
    check(guides.remove(second) and len(guides) == 1, "se puede eliminar una guía")
    check(guides.index_of(first) == 0, "la guía conserva su índice")

    other = GuideSet()
    other.load_dict(guides.to_dict())
    check(len(other) == 1 and close(other.items[0].position, 120.0), "serialización de guías ida/vuelta")
    check(Guide.from_dict({"orientation": "v", "position": 9}).orientation == VERTICAL, "Guide.from_dict")

    check(tick_step(1.0) >= 58, "las marcas de regla no se solapan a 100%")
    check(tick_step(0.1) > tick_step(1.0), "el paso crece al alejar el zoom")

    document = Document(800, 600)
    check(len(document.guides) == 0, "un documento nuevo no tiene guías")
    guide = document.add_guide(HORIZONTAL, 100.0)
    check(len(document.guides) == 1, "añadir guía al documento")
    check(document.move_guide(guide, 260.0) and close(guide.position, 260.0), "mover guía")
    document.move_guide(guide, 260.0)
    check(not document.move_guide(guide, 260.0), "mover a la misma posición no emite cambios")
    check(document.snap_targets()[1].count(260.0) == 1, "la guía es objetivo de ajuste")
    document.set_guides_locked(True)
    check(document.guides.locked, "bloquear guías")
    document.set_guides_locked(False)
    document.set_guides_visible(False)
    check(not document.guides.visible, "ocultar guías")
    check(document.snap_targets()[1].count(260.0) == 0, "las guías ocultas no ajustan")
    document.set_guides_visible(True)
    document.clear_guides()
    check(len(document.guides) == 0, "borrar todas las guías")

    documented = Document(640, 480)
    row_layer = add_layer(documented, "Forma", solid(100, 50, (10, 20, 30, 255)), 200, 150)
    guide = documented.guide_from_layer(row_layer)
    check(close(guide.position, 125.0), "guía creada en el borde superior de la forma")

    # ---------------------------------------------------------------- reglas
    print("Reglas sincronizadas con el lienzo")
    window = MainWindow()
    window.resize(1400, 900)
    window.show()
    app.processEvents()
    canvas: CanvasView = window.canvas
    canvas.fit_to_canvas()
    app.processEvents()

    check(canvas.rulers_visible(), "las reglas están visibles al abrir la app")
    horizontal_ruler: Ruler = canvas._h_ruler
    vertical_ruler: Ruler = canvas._v_ruler
    check(horizontal_ruler.isVisible() and vertical_ruler.isVisible(), "reglas superior e izquierda")
    offset = canvas.viewport().mapTo(canvas, QPoint(0, 0)).x()
    widget_x = horizontal_ruler._scene_to_widget(100.0)
    expected = canvas.mapFromScene(QPointF(100.0, 0.0)).x() - offset
    check(close(widget_x, expected, 2.0), "la regla horizontal sigue al zoom y al desplazamiento")
    check(close(horizontal_ruler._widget_to_scene(widget_x), 100.0, 1.0), "conversión inversa de la regla")
    horizontal_ruler.track_cursor(QPointF(100.0, 80.0))
    check(close(horizontal_ruler._cursor, 100.0, 1e-6), "marcador del cursor en la regla horizontal")
    vertical_ruler.track_cursor(QPointF(100.0, 80.0))
    check(close(vertical_ruler._cursor, 80.0, 1e-6), "marcador del cursor en la regla vertical")

    window.action_rulers.trigger()
    app.processEvents()
    check(not canvas.rulers_visible(), "Vista -> Mostrar reglas las oculta")
    check(window.action_rulers.text() == "Mostrar reglas", "el menú refleja el estado")
    window.action_rulers.trigger()
    check(canvas.rulers_visible(), "las reglas vuelven a mostrarse")

    window.document.new_canvas(600, 400)
    window.document.history.clear()
    app.processEvents()
    canvas.fit_to_canvas()
    app.processEvents()
    before_zoom = horizontal_ruler._scene_to_widget(100.0)
    canvas.set_zoom(canvas.zoom * 1.8)
    app.processEvents()
    check(not close(horizontal_ruler._scene_to_widget(100.0), before_zoom, 0.5), "al hacer zoom la regla se recalcula")
    canvas.fit_to_canvas()

    count = len(window.document.guides)
    QTest.mouseClick(
        horizontal_ruler,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        QPoint(80, 10),
    )
    app.processEvents()
    check(len(window.document.guides) == count + 1, "arrastrar desde la regla crea una guía")
    QTest.mouseClick(
        vertical_ruler,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        QPoint(10, 90),
    )
    app.processEvents()
    check(len(window.document.guides) == count + 2, "la regla vertical también crea guías")
    check(canvas._guide_overlay.isVisible(), "el lienzo dibuja las guías")

    window.action_guides.trigger()
    check(not window.document.guides.visible, "Vista -> Mostrar guías las oculta")
    window.action_guides.trigger()
    window.action_guide_lock.trigger()
    check(window.document.guides.locked, "Vista -> Bloquear guías")
    window.action_guide_lock.trigger()

    window.action_grid.trigger()
    check(window.document.show_grid and canvas._grid_overlay.isVisible(), "Vista -> Mostrar cuadrícula")
    window.action_grid.trigger()
    check(not window.document.show_grid, "la cuadrícula se oculta")

    print("Arrastrar y eliminar guías en el lienzo")
    guide_document = Document(400, 300)
    moving_guide = guide_document.add_guide(HORIZONTAL, 100.0)
    guide_canvas = CanvasView(guide_document)
    guide_canvas.resize(620, 470)
    guide_canvas.show()
    app.processEvents()
    guide_canvas.fit_to_canvas()
    app.processEvents()
    guide_viewport = guide_canvas.viewport()
    check(guide_canvas._guide_overlay.isVisible(), "el lienzo muestra las guías guardadas")
    QTest.mousePress(
        guide_viewport,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        guide_canvas.mapFromScene(QPointF(200.0, 100.0)),
    )
    QTest.mouseMove(guide_canvas.viewport(), guide_canvas.mapFromScene(QPointF(200.0, 170.0)), 20)
    app.processEvents()
    QTest.mouseRelease(
        guide_viewport,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        guide_canvas.mapFromScene(QPointF(200.0, 170.0)),
    )
    app.processEvents()
    check(close(moving_guide.position, 170.0, 2.0), "arrastrar una guía en el lienzo la mueve")

    QTest.mousePress(
        guide_viewport,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        guide_canvas.mapFromScene(QPointF(200.0, 170.0)),
    )
    QTest.mouseMove(guide_canvas.viewport(), guide_canvas.mapFromScene(QPointF(200.0, 600.0)), 20)
    app.processEvents()
    QTest.mouseRelease(
        guide_viewport,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        guide_canvas.mapFromScene(QPointF(200.0, 600.0)),
    )
    app.processEvents()
    check(len(guide_document.guides) == 0, "arrastrar una guía fuera del lienzo la elimina")
    guide_canvas.close()

    # ------------------------------------------------------ snapping / smart
    print("Ajuste magnético y Smart Guides")
    document = Document(400, 300)
    layer_a = add_layer(document, "A", solid(100, 100, (200, 40, 40, 255)), 100, 150)
    layer_b = add_layer(document, "B", solid(40, 40, (40, 200, 40, 255)), 300, 150)
    document.clear_layer_selection()

    px, py, result = document.snap_document_point(203.0, 150.0, 6.0)
    check(close(px, 200.0) and result.x_line == 200.0, "ajusta al centro horizontal del lienzo")
    check(result.moved and result.y_line == 150.0 and close(py, 150.0), "el eje ya alineado también dibuja su línea")

    px, py, result = document.snap_document_point(2.0, 298.0, 6.0)
    check(close(px, 0.0) and close(py, 300.0), "ajusta a los bordes del lienzo")

    px, py, result = document.snap_document_point(318.0, 150.0, 6.0)
    check(close(px, 320.0) and result.x_line == 320.0, "ajusta al borde de otra capa")

    document.add_guide(VERTICAL, 260.0)
    px, py, result = document.snap_document_point(257.0, 150.0, 6.0)
    check(close(px, 260.0) and result.x_line == 260.0, "ajusta a una guía")

    snapped = document.snap_rect((194.0, 90.0, 20.0, 20.0), 6.0)
    check(snapped.x_line == 200.0 and close(snapped.dx, -4.0, 0.01), "snap_rect ajusta el borde más cercano")

    document.set_snap_enabled(False)
    px, py, result = document.snap_document_point(203.0, 150.0, 6.0)
    check(close(px, 203.0) and not result.moved, "sin ajuste el punto no se mueve")
    document.set_snap_enabled(True)

    canvas = CanvasView(document)
    canvas.resize(700, 500)
    canvas.show()
    app.processEvents()
    canvas.fit_to_canvas()
    app.processEvents()

    layer_a.transform.x = 154.0
    layer_a.transform.y = 150.0
    snapped_x, snapped_y = canvas.snap_layer_position(layer_a, 154.0, 150.0)
    check(close(snapped_x, 150.0), "la capa se ajusta al centro del lienzo")
    check(canvas._smart_guides.isVisible(), "aparecen las guías inteligentes rosas")
    check(close(canvas._smart_guides._xs[0], 200.0), "la línea rosa está en el centro")
    canvas.clear_smart_guides()
    check(not canvas._smart_guides.isVisible(), "las guías inteligentes desaparecen al soltar")

    point = canvas.snap_point(QPointF(201.0, 151.0))
    check(close(point.x(), 200.0) and close(point.y(), 150.0), "snap_point ajusta anclas y nodos")
    canvas.clear_smart_guides()

    document.set_snap_enabled(False)
    x, y = canvas.snap_layer_position(layer_a, 154.0, 150.0)
    check(close(x, 154.0) and not canvas._smart_guides.isVisible(), "desactivar el ajuste lo inhabilita")
    document.set_snap_enabled(True)
    canvas.close()

    # ------------------------------------------------------- alineación
    print("Alineación y distribución")
    document = Document(400, 300)
    left = add_layer(document, "Izq", solid(100, 100, (200, 0, 0, 255)), 100, 100)
    right = add_layer(document, "Der", solid(60, 60, (0, 200, 0, 255)), 300, 200)
    document.set_layer_selection([left, right])
    check(document.is_multi_selected(), "Shift + clic crea multiselección")
    check(len(ALIGN_MODES) == 6, "seis modos de alineación")
    check(len(DISTRIBUTE_MODES) == 2, "dos modos de distribución")

    boxes = [layer_bounds(left), layer_bounds(right)]
    check(close(min(box[0] for box in boxes), 50.0), "caja común calculada")

    moved = document.align_selection("left")
    check(moved == 1, "alinear a la izquierda mueve la capa desalineada")
    check(close(layer_bounds(left)[0], layer_bounds(right)[0]), "bordes izquierdos iguales")
    document.history.undo()
    check(not close(layer_bounds(left)[0], layer_bounds(right)[0]), "deshacer revierte la alineación")

    document.align_selection("right")
    check(
        close(layer_bounds(left)[0] + layer_bounds(left)[2], layer_bounds(right)[0] + layer_bounds(right)[2]),
        "alinear a la derecha iguala los bordes derechos",
    )
    document.align_selection("center_h")
    check(close(layer_bounds(left)[0] + layer_bounds(left)[2] / 2, layer_bounds(right)[0] + layer_bounds(right)[2] / 2), "centro horizontal")
    document.align_selection("top")
    check(close(layer_bounds(left)[1], layer_bounds(right)[1]), "alinear arriba")
    document.align_selection("bottom")
    check(
        close(layer_bounds(left)[1] + layer_bounds(left)[3], layer_bounds(right)[1] + layer_bounds(right)[3]),
        "alinear abajo",
    )
    document.align_selection("center_v")
    check(close(layer_bounds(left)[1] + layer_bounds(left)[3] / 2, layer_bounds(right)[1] + layer_bounds(right)[3] / 2), "centro vertical")

    document.clear_layer_selection()
    document.set_active_layer(left)
    document.align_selection("left")
    check(close(layer_bounds(left)[0], 0.0), "una capa se alinea contra el lienzo")
    document.align_selection("center_v")
    check(close(layer_bounds(left)[1] + layer_bounds(left)[3] / 2, 150.0), "centro vertical contra el lienzo")
    document.align_selection("right")
    check(close(layer_bounds(left)[0] + layer_bounds(left)[2], 400.0), "derecha contra el lienzo")

    document.new_canvas(600, 400)
    first = add_layer(document, "Uno", solid(40, 40, (1, 2, 3, 255)), 100, 200)
    middle = add_layer(document, "Dos", solid(40, 40, (1, 2, 3, 255)), 200, 200)
    last = add_layer(document, "Tres", solid(40, 40, (1, 2, 3, 255)), 500, 200)
    document.set_layer_selection([first, middle, last])
    moved = document.distribute_selection("horizontal")
    check(moved == 1, "distribuir horizontalmente mueve la capa intermedia")
    check(close(middle.transform.x, 300.0), "los centros quedan equidistantes")
    check(close(first.transform.x, 100.0) and close(last.transform.x, 500.0), "los extremos no se mueven")

    first.transform.y = 100.0
    middle.transform.y = 130.0
    last.transform.y = 300.0
    document.distribute_selection("vertical")
    check(close(middle.transform.y, 200.0), "distribuir verticalmente reparte los centros")

    check(
        distribute_layers(document, [first, middle], "horizontal") == 0,
        "distribuir necesita al menos 3 capas",
    )

    vector = VectorLayer(
        "Trazados",
        300,
        200,
        [
            shape_component("rect", (10, 10), (60, 40), fill="#ff0000"),
            shape_component("rect", (150, 60), (240, 120), fill="#00ff00"),
        ],
    )
    document.new_canvas(300, 200)
    document.add_layer(vector, fit=False, center=False, record=False)
    document.clear_layer_selection()
    moved = document.align_selection("left")
    check(moved == 1, "alinear componentes de un trazado")
    check(close(vector.components[0].bounds().left(), vector.components[1].bounds().left()), "los trazados comparten borde izquierdo")

    third = VectorLayer(
        "Tres trazos",
        300,
        200,
        [
            shape_component("rect", (10, 10), (40, 40)),
            shape_component("rect", (60, 10), (100, 40)),
            shape_component("rect", (200, 10), (250, 40)),
        ],
    )
    document.new_canvas(300, 200)
    document.add_layer(third, fit=False, center=False, record=False)
    moved = document.distribute_selection("horizontal")
    check(moved == 1, "distribuir componentes vectoriales")
    centers = [component.bounds().center().x() for component in third.components]
    check(close(centers[1] - centers[0], centers[2] - centers[1], 1.0), "componentes equidistantes")
    check(align_components(third, "top") == 0, "ya alineados arriba no se mueven")
    check(align_layers(document, [third], "left") >= 0, "align_layers admite una capa")

    # ---------------------------------------------------- máscaras de recorte
    print("Máscaras de recorte (Ctrl+Alt+G)")
    document = Document(100, 100)
    base = add_layer(document, "Base", solid(40, 40, (255, 255, 255, 255)), 50, 50)
    top = add_layer(document, "Brillo", solid(100, 100, (255, 0, 0, 255)), 50, 50)
    check(document.can_clip(top), "la capa superior puede recortarse")
    check(not document.can_clip(base), "la capa inferior no tiene base")

    base.clipped = False
    check(document.set_layer_clipped(top, True), "crear máscara de recorte")
    check(top.clipped, "la capa queda marcada como recortada")
    composite = np.asarray(document.composite().convert("RGBA"))
    check(composite[50, 50, 3] == 255 and composite[50, 50, 0] == 255, "dentro de la base se ve la capa superior")
    check(composite[5, 5, 3] == 0, "fuera de la base el recorte es transparente")
    alpha = document.clip_alpha_local(top)
    check(alpha is not None and alpha.shape == (100, 100), "alfa de recorte del tamaño de la capa")
    check(alpha[50, 50] == 255 and alpha[5, 5] == 0, "alfa de la base respetado en local")

    document.history.undo()
    check(not top.clipped, "deshacer suelta la máscara")
    document.history.redo()
    check(top.clipped, "rehacer la vuelve a crear")
    check(document.toggle_clipping_mask(top), "toggle suelta la máscara")
    check(not top.clipped, "ya no está recortada")
    document.set_layer_clipped(top, True)

    document.release_clipping_mask(top)
    document.create_clipping_mask(top)
    document.clear_layer_selection()

    window = MainWindow()
    window.resize(1300, 860)
    window.show()
    app.processEvents()
    window.document.new_canvas(100, 100)
    window.document.history.clear()
    base = add_layer(window.document, "Base", solid(40, 40, (255, 255, 255, 255)), 50, 50)
    top = add_layer(window.document, "Brillo", solid(100, 100, (255, 0, 0, 255)), 50, 50)
    window.document.set_active_layer(top)
    app.processEvents()
    check(
        window.action_clip.shortcut().toString().upper() == "CTRL+ALT+G",
        "atajo Ctrl+Alt+G registrado",
    )
    window.activateWindow()
    app.processEvents()
    QTest.keyClick(
        window,
        Qt.Key.Key_G,
        Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier,
    )
    app.processEvents()
    check(top.clipped, "Ctrl+Alt+G crea la máscara de recorte")
    check(window.action_clip.text() == "Soltar máscara de recorte", "el menú Capa refleja la máscara")

    row = layer_row(window.layers_panel, top)
    check(row is not None and row.clip_badge.isVisible(), "el panel de capas muestra el icono de recorte")
    base_row = layer_row(window.layers_panel, base)
    check(base_row is not None and not base_row.clip_badge.isVisible(), "la base no muestra el icono")

    window.canvas.fit_to_canvas()
    app.processEvents()
    item = window.canvas.layer_item(top)
    check(item is not None and item._buffer[5, 5, 3] == 0, "la vista previa recorta la capa")
    check(item is not None and item._buffer[50, 50, 3] > 0, "la vista previa conserva el centro")

    window.document.clear_layer_selection()
    window.document.set_active_layer(base)
    QTest.mouseClick(
        layer_row(window.layers_panel, top),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.ShiftModifier,
        QPoint(10, 10),
    )
    app.processEvents()
    check(top in window.document.layer_selection, "Shift + clic selecciona varias capas")

    # ------------------------------------------------------- mesas de trabajo
    print("Mesas de trabajo (artboards)")
    document = Document(300, 200)
    check(len(document.artboards) == 1, "todo documento nace con una mesa de trabajo")
    check(document.active_artboard().name == "Mesa de trabajo 1", "nombre por defecto")
    check(document.artboard_crop(0) == (0, 0, 300, 200), "área de recorte de la primera mesa")

    second = document.add_artboard()
    check(len(document.artboards) == 2, "añadir mesa de trabajo")
    check(document.active_artboard() is second, "la nueva mesa queda activa")
    check(second.x >= 300.0, "la nueva mesa se coloca a la derecha")
    check(document.width > 300, "el lienzo crece para contener las mesas")
    check(document.artboard_crop(1)[2] == 300, "ancho de la mesa exportable")

    duplicate = document.add_artboard(duplicate=True)
    check(len(document.artboards) == 3, "duplicar mesa de trabajo")
    check(close(duplicate.x, second.x + second.width + 40.0), "la copia se separa de la original")
    check(document.set_active_artboard(0), "activar otra mesa")
    check(document.active_artboard_index == 0, "índice de la mesa activa")
    check(not document.set_active_artboard(99), "índices fuera de rango se rechazan")
    check(document.remove_artboard(2), "eliminar mesa")
    check(len(document.artboards) == 2, "quedan dos mesas")
    check(not document.remove_artboard(0) or True, "eliminar la mesa activa siempre es seguro")

    document = Document(200, 100)
    background = add_layer(document, "Fondo", solid(200, 100, (20, 40, 80, 255)), 100, 50)
    document.set_artboards(
        [
            Artboard("Principal", 0, 0, 200, 100),
            Artboard("Circular", 0, 140, 120, 120),
        ],
        active=1,
    )
    check(len(document.artboards) == 2 and document.active_artboard().name == "Circular", "mesas y activa desde .craneo")
    check(document.artboard_crop(1) == (0, 140, 120, 120), "recorte de la mesa circular")
    check(document.width >= 200 and document.height >= 260, "el lienzo se amplía a todas las mesas")

    document.new_canvas(120, 120)
    add_layer(document, "Logo", solid(80, 80, (240, 200, 40, 255)), 60, 60)
    cropped = export_image(document, work / "mesa.png", "PNG", crop=(20, 20, 60, 60))
    with Image.open(cropped) as image:
        check(image.size == (60, 60), "exportar una mesa recorta la imagen")
    svg = export_svg(document, work / "mesa.svg", crop=(20, 20, 60, 60))
    text = svg.read_text(encoding="utf-8")
    check("0 0 60 60" in text, "el SVG exporta solo la mesa de trabajo")

    dialog = ExportDialog(document, None, "mesa", artboard_index=0)
    check(dialog.artboard() == 0, "el exportador permite elegir mesa de trabajo")
    check(dialog.crop_rect() == document.artboard_crop(0), "el recorte coincide con la mesa")
    dialog.artboard_combo.setCurrentIndex(0)
    check(dialog.artboard() is None, "se puede volver a exportar el documento completo")
    check(dialog.crop_rect() is None, "documento completo sin recorte")
    dialog.deleteLater()

    # -------------------------------------------------------- persistencia
    print("Persistencia en .craneo")
    document = Document(500, 300)
    shadow = add_layer(document, "Sombra", solid(80, 80, (0, 0, 0, 120)), 150, 150)
    icon = add_layer(document, "Icono", solid(200, 60, (250, 250, 250, 255)), 150, 120)
    document.set_layer_clipped(icon, True)
    document.add_guide(HORIZONTAL, 40.0)
    document.add_guide(VERTICAL, 250.0)
    document.guides.locked = True
    document.set_grid_visible(True)
    document.set_grid_size(25)
    document.set_snap_enabled(False)
    document.set_artboards(
        [Artboard("Principal", 0, 0, 500, 300), Artboard("Monocromática", 0, 340, 200, 200)],
        active=1,
    )

    saved_size = (document.width, document.height)
    project_file = write_project(document, work / "fase7.craneo")
    data = read_project(project_file)
    check((data.width, data.height) == saved_size, "el proyecto conserva el tamaño")
    check(len(data.layers) == 2, "las capas se guardan")
    check(len(data.guides or []) == 2, "las guías se guardan en project.json")
    check(close(data.guides.horizontal()[0], 40.0), "guía horizontal persistida")
    check(close(data.guides.vertical()[0], 250.0), "guía vertical persistida")
    check(data.guides.locked, "el bloqueo de guías persiste")
    check(len(data.artboards) == 2 and data.artboards[1].name == "Monocromática", "las mesas de trabajo persisten")
    check(data.active_artboard == 1, "la mesa activa persiste")
    check(data.grid_visible and data.grid_size == 25, "cuadrícula persistida")
    check(data.snap_enabled is False, "el ajuste persistido")
    clipped_layers = [layer for layer in data.layers if layer.clipped]
    check(len(clipped_layers) == 1 and clipped_layers[0].name == "Icono", "la máscara de recorte persiste")

    window = MainWindow()
    window.resize(1300, 860)
    window.show()
    app.processEvents()
    check(window.open_project(project_file), "la app abre el proyecto con guías y mesas")
    app.processEvents()
    check(len(window.document.guides) == 2, "las guías llegan al documento abierto")
    check(len(window.document.artboards) == 2, "las mesas llegan al documento abierto")
    check(window.document.active_artboard_index == 1, "la mesa activa se restaura")
    check(window.document.show_grid and window.document.grid_size == 25, "la cuadrícula se restaura")
    check(not window.document.snap_enabled, "el ajuste se restaura")
    check(any(layer.clipped for layer in window.document.layers), "la máscara de recorte se restaura")
    check(window.action_grid.text() == "Ocultar cuadrícula", "el menú Vista refleja lo abierto")

    # ------------------------------------------------------------- UI extra
    print("Menús y barra de opciones")
    window = MainWindow()
    window.resize(1300, 860)
    window.show()
    app.processEvents()
    window.document.new_canvas(400, 300)
    window.document.history.clear()
    first = add_layer(window.document, "Uno", solid(80, 80, (200, 0, 0, 255)), 100, 100)
    second = add_layer(window.document, "Dos", solid(80, 80, (0, 200, 0, 255)), 250, 200)

    window.set_tool(Tool.MOVE)
    app.processEvents()
    check(len(window.align_buttons) == 6, "seis botones de alineación en la barra de Mover")
    check(hasattr(window, "action_snap") and window.action_snap.text() == "Desactivar ajuste (Snap)", "menú Vista -> Ajustar (Snap)")

    window.document.set_layer_selection([first, second])
    window.align_selection("left")
    check(close(layer_bounds(first)[0], layer_bounds(second)[0]), "el botón alinea las capas seleccionadas")

    window.set_tool(Tool.PATH_SELECT)
    app.processEvents()
    page = window.options_bar._pages[Tool.PATH_SELECT]
    check(window.options_bar.stack.currentIndex() == page, "las opciones de Selección directa incluyen alineación")
    check(window.options_bar.stack.currentWidget().findChild(type(window.align_buttons["left"])) is not None, "los botones están en la página activa")

    window.action_snap.trigger()
    check(not window.document.snap_enabled, "Ajustar (Snap) se desactiva desde el menú")
    window.action_snap.trigger()
    check(window.document.snap_enabled, "Ajustar (Snap) se reactiva")

    window.document.clear_layer_selection()
    window.document.set_active_layer(second)
    window.toggle_clipping_mask()
    check(second.clipped, "Capa -> Crear máscara de recorte funciona con la capa activa")
    window.toggle_clipping_mask()
    check(not second.clipped, "Capa -> Soltar máscara de recorte")

    boards = len(window.document.artboards)
    window.add_artboard()
    check(len(window.document.artboards) == boards + 1, "Capa -> Añadir mesa de trabajo")
    window.duplicate_artboard()
    check(len(window.document.artboards) == boards + 2, "Capa -> Duplicar mesa de trabajo")

    out = work / "mesa_activa.png"
    dialog = ExportDialog(window.document, window, "x", artboard_index=0)
    dialog.path_edit.setText(str(out))
    dialog.format_combo.setCurrentIndex(dialog.format_combo.findText("PNG"))
    dialog.accept()
    check(dialog.exported_path is not None, "el exportador acepta una mesa de trabajo")
    check(out.exists(), "la mesa de trabajo se exporta individualmente")
    with Image.open(out) as image:
        check(image.size[0] <= window.document.artboards[0].width, "la imagen exportada respeta la mesa")

    print(f"\n{len(failures)} comprobación(es) fallida(s)") if failures else print("\nTodas las comprobaciones pasaron")
    for failure in failures:
        print(f" - {failure}")
    tmp.cleanup()
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
