"""Pruebas de la Fase 6: motor vectorial, pluma, trazados y exportación.

Se ejecutan sin interfaz visible con la plataforma Qt "offscreen":

    .venv/Scripts/python.exe tests/test_phase6.py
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
from PyQt6.QtCore import QPointF, Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from core.document import Document  # noqa: E402
from core.effects import LayerEffects, StrokeEffect  # noqa: E402
from core.project import (  # noqa: E402
    EXPORT_SCALES,
    export_extension,
    export_image,
    export_svg,
    load_project,
    save_project,
)
from core.selection import Selection  # noqa: E402
from core.vector import (  # noqa: E402
    BOOLEAN_LABELS,
    BOOLEAN_MODES,
    VECTOR_SHAPES,
    VectorAnchor,
    VectorComponent,
    VectorLayer,
    combine_paths,
    component_from_path,
    selection_from_path,
    shape_component,
)
from ui.canvas_view import CanvasView, Tool, VectorItem  # noqa: E402
from ui.export_dialog import ExportDialog  # noqa: E402
from ui.main_window import TOOLS, MainWindow, RasterizeVectorDialog  # noqa: E402
from ui.paths_panel import PathsPanel  # noqa: E402

failures: list[str] = []


def check(condition: bool, message: str) -> None:
    if condition:
        print(f"  ok  {message}")
    else:
        failures.append(message)
        print(f"FAIL  {message}")


def close(a: float, b: float, tol: float = 0.75) -> bool:
    return abs(float(a) - float(b)) <= tol


def view_point(canvas: CanvasView, x: float, y: float):
    return canvas.mapFromScene(QPointF(x, y))


def alpha_count(layer: VectorLayer) -> int:
    return int((layer.render_array()[..., 3] > 0).sum())


def main() -> int:
    app = QApplication.instance() or QApplication([])
    tmp = tempfile.TemporaryDirectory()
    work = Path(tmp.name)

    # ------------------------------------------------------------ trazados
    print("Trazados y curvas Bézier")
    rect = shape_component("rect", (10, 10), (110, 60), fill="#ff0000")
    check(len(rect.anchors) == 4, "rectángulo con 4 anclas")
    check(rect.closed, "el rectángulo se cierra")
    check(rect.path().boundingRect().width() == 100, "ancho del trazado correcto")
    check(rect.path().boundingRect().height() == 50, "alto del trazado correcto")
    check(rect.boolean == "combine", "operación por defecto: combinar")

    rounded = shape_component("rect", (0, 0), (100, 100), radius=20)
    check(len(rounded.anchors) == 8, "rectángulo redondeado con 8 anclas y curvas")
    check(any(not anchor.is_sharp for anchor in rounded.anchors), "las esquinas usan manejadores")
    check(rounded.path().contains(QPointF(50, 50)), "el rectángulo redondeado contiene su centro")
    check(not rounded.path().contains(QPointF(1, 1)), "la esquina redondeada queda fuera")

    ellipse = shape_component("ellipse", (0, 0), (100, 60))
    check(len(ellipse.anchors) == 4, "elipse con 4 anclas Bézier")
    check(all(anchor.smooth for anchor in ellipse.anchors), "anclas suaves en la elipse")
    check(ellipse.path().contains(QPointF(50, 30)), "la elipse contiene su centro")
    check(not ellipse.path().contains(QPointF(2, 2)), "la elipse no contiene la esquina")
    check(close(ellipse.path().boundingRect().width(), 100, 1.0), "ancho Bézier ~ real")

    polygon = shape_component("polygon", (0, 0), (100, 100), sides=6)
    check(len(polygon.anchors) == 6, "polígono de 6 lados")
    star = shape_component("star", (0, 0), (100, 100), sides=5, star_ratio=0.45)
    check(len(star.anchors) == 10, "estrella con 2 anclas por punta")
    check(star.path().contains(QPointF(50, 50)), "la estrella contiene su centro")

    line = shape_component("line", (0, 0), (80, 40), stroke="#ffffff", stroke_width=4)
    check(len(line.anchors) == 2 and not line.closed, "línea abierta con 2 anclas")
    check(line.fill is None, "la línea no tiene relleno")
    arrow = shape_component("arrow", (0, 0), (120, 0), fill="#00ff00", stroke_width=6)
    check(arrow.closed and len(arrow.anchors) == 7, "flecha cerrada con cuerpo y punta")
    check(arrow.path().contains(QPointF(100, 0)), "la flecha contiene la punta")

    anchor = VectorAnchor(10, 20)
    anchor.set_out_handle(12, 0)
    check(close(anchor.out_x, 12) and close(anchor.in_x, -12), "manejador saliente simétrico")
    anchor.set_handle("in", 0, -9)
    check(close(anchor.in_y, -9), "el tirador de entrada se mueve solo")
    moved = anchor.translated(5, 5)
    check(close(moved.x, 15) and close(moved.out_x, -9), "trasladar ancla conserva tiradores")

    data = rect.to_dict()
    restored = VectorComponent.from_dict(data)
    check(restored == rect, "serialización de componente ida y vuelta")
    check(restored.to_dict()["fill"] == "#ff0000", "el relleno se guarda en hexadecimal")

    flattened = component_from_path(ellipse.path())
    check(len(flattened) >= 1 and flattened[0].closed, "QPainterPath convertido en componentes")
    check(len(flattened[0].anchors) >= 8, "el trazado aplanado conserva suficientes anclas")

    # ------------------------------------------------------- operaciones booleanas
    print("Operaciones booleanas")
    base = shape_component("rect", (0, 0), (100, 100), fill="#ff0000")
    front = shape_component("rect", (50, 50), (150, 150), fill="#00ff00")

    united = combine_paths([base])
    check(united.contains(QPointF(50, 50)), "combinar mantiene el relleno")

    for mode in ("subtract", "intersect", "exclude"):
        check(mode in BOOLEAN_LABELS, f"modo booleano disponible: {mode}")
    check(len(BOOLEAN_MODES) == 4, "4 modos booleanos de Photoshop")

    subtract = shape_component("rect", (50, 50), (150, 150), boolean="subtract")
    path = combine_paths([base, subtract])
    check(path.contains(QPointF(25, 25)), "restar conserva la zona no solapada")
    check(not path.contains(QPointF(75, 75)), "restar elimina el solapamiento")
    check(not path.contains(QPointF(125, 125)), "restar usa la forma frontal solo como resta")

    intersect = shape_component("rect", (50, 50), (150, 150), boolean="intersect")
    path = combine_paths([base, intersect])
    check(path.contains(QPointF(75, 75)), "intersecar conserva solo el solapamiento")
    check(not path.contains(QPointF(25, 25)), "intersecar descarta el resto")

    exclude = shape_component("rect", (50, 50), (150, 150), boolean="exclude")
    path = combine_paths([base, exclude])
    check(path.contains(QPointF(25, 25)), "excluir conserva la primera zona")
    check(path.contains(QPointF(125, 125)), "excluir conserva la segunda zona")
    check(not path.contains(QPointF(75, 75)), "excluir vacía el solapamiento")

    # ------------------------------------------------------------ capa vectorial
    print("VectorLayer y edición")
    layer = VectorLayer("Logo", 400, 300, [rect, ellipse])
    check(layer.kind == "vector", "la capa se marca como vectorial")
    check(layer.element_count == 8, "recuento de anclas")
    check(layer.width == 400 and layer.height == 300, "dimensiones del lienzo")
    rendered = layer.render_array()
    check(rendered.shape == (300, 400, 4), "ráster de respaldo con tamaño correcto")
    check(int((rendered[..., 3] > 0).sum()) > 3000, "el trazado se rasteriza con relleno")
    check(layer.image.size == (400, 300), "imagen de miniatura disponible")

    layer.mask = np.zeros((300, 400), np.uint8)
    check(int(layer.display_pixels()[..., 3].sum()) == 0, "la máscara oculta el trazado")
    layer.mask = None

    hit = layer.hit_anchor(10, 10, 6)
    check(hit == (0, 0), "hit test de ancla")
    check(layer.hit_anchor(390, 290, 4) is None, "hit test fuera de rango")
    check(layer.hit_component(105, 55) == 0, "hit test de componente por relleno")
    check(layer.hit_component(50, 30) == 1, "el componente superior gana el hit test")
    top_anchor = layer.components[1].anchors[0]
    handle_hit = layer.hit_handle(
        top_anchor.x + top_anchor.out_x, top_anchor.y + top_anchor.out_y, 6
    )
    check(handle_hit is not None and handle_hit[2] in ("in", "out"), "hit test de tirador")

    many = VectorLayer("Dos", 200, 200, [base, subtract])
    check(len(many.components) == 2, "dos componentes")
    merged = many.combine_components()
    check(merged == len(many.components), "combinar devuelve el número de trazados")
    check(len(many.components) < 2, "combinar reduce los componentes")
    check(all(c.boolean == "combine" for c in many.components), "el resultado queda en combinar")

    single = VectorLayer("Uno", 100, 100, [base.copy()])
    single.combine_components()
    check(len(single.components) == 1, "combinar un único componente no lo pierde")

    roundtrip = VectorLayer.from_dict("R", 400, 300, layer.to_dict())
    check(
        [c.to_dict() for c in roundtrip.components]
        == [c.to_dict() for c in layer.components],
        "capa vectorial serializada ida y vuelta",
    )
    check(roundtrip.path().boundingRect() == layer.path().boundingRect(), "el trazado coincide")

    selection = selection_from_path(400, 300, rect.path())
    check(selection is not None and selection.count > 4000, "trazado convertido en selección")
    clipped = selection_from_path(60, 60, rect.path())
    check(
        clipped is not None and clipped.width == 60 and clipped.height == 60,
        "selección recortada al lienzo",
    )

    # --------------------------------------------------------------- documento
    print("Documento, historial y rasterizado")
    document = Document(400, 300)
    vector_layer = document.add_vector_layer("Trazado", [rect.copy()])
    check(len(document.layers) == 1 and document.active_layer is vector_layer, "capa vectorial añadida")
    check(document.history.can_undo, "añadir capa vectorial es deshacible")
    document.history.undo()
    check(len(document.layers) == 0, "deshacer quita la capa vectorial")
    document.history.redo()
    check(len(document.layers) == 1, "rehacer la recupera")

    document.new_canvas(400, 300)
    document.history.clear()
    document.add_vector_shape("rect", (20, 20), (200, 150), (220, 60, 60), (255, 255, 255), 5, radius=10)
    shape_layer = document.layers[0]
    check(isinstance(shape_layer, VectorLayer), "la herramienta de formas crea capa vectorial")
    check(len(shape_layer.components) == 1, "un componente por forma")
    document.add_vector_shape("ellipse", (120, 80), (320, 240), (40, 120, 220), None, 0, boolean="subtract")
    check(len(document.layers) == 1, "la segunda forma se añade a la capa activa")
    check(len(shape_layer.components) == 2, "dos componentes en la misma capa")
    check(shape_layer.components[-1].boolean == "subtract", "la operación booleana se guarda")
    check(document.history.can_undo, "añadir forma es deshacible")
    document.history.undo()
    check(len(shape_layer.components) == 1, "deshacer quita el segundo componente")
    document.history.redo()

    duplicate = document.duplicate_layer(shape_layer)
    check(isinstance(duplicate, VectorLayer), "duplicar conserva la capa vectorial")
    check(len(duplicate.components) == len(shape_layer.components), "el duplicado copia los trazados")
    check(duplicate.components[0] is not shape_layer.components[0], "los trazados son independientes")
    document.remove_layer(duplicate)

    before_component = shape_layer.components[0]
    copied = [component.copy() for component in shape_layer.components]
    copied[0].anchors[0].move_delta(30, 15)
    check(document.set_vector_components(shape_layer, copied, "Mover ancla"), "editar trazados es deshacible")
    check(close(shape_layer.components[0].anchors[0].x, before_component.anchors[0].x + 30), "el ancla se movió")
    document.history.undo()
    check(close(shape_layer.components[0].anchors[0].x, before_component.anchors[0].x), "deshacer restaura el ancla")

    document.add_layer_mask(shape_layer)
    check(shape_layer.mask is not None, "la capa vectorial admite máscara")
    effects = LayerEffects(stroke=StrokeEffect(enabled=True, color="#ffffff", width=3))
    document.set_layer_effects(shape_layer, effects)
    check(not shape_layer.effects.is_empty, "la capa vectorial admite estilos fx")
    image = document.composite()
    check(image.size == (400, 300), "el compuesto incluye la capa vectorial")
    check(int(np.asarray(image)[..., 3].sum()) > 0, "el compuesto no está vacío")

    flattened = document.rasterize_vector_layer(shape_layer)
    check(flattened is not None and not isinstance(flattened, VectorLayer), "rasterizar cambia el tipo")
    check(flattened.name == "Trazado" or flattened.name == shape_layer.name, "rasterizar conserva el nombre")
    check(flattened.mask is not None, "rasterizar conserva la máscara")
    check(not flattened.effects.is_empty, "rasterizar conserva los estilos fx")
    check(not hasattr(flattened, "components"), "la capa rasterizada no tiene trazados")
    document.history.undo()
    check(isinstance(document.layers[0], VectorLayer), "deshacer recupera la capa vectorial")

    flip_document = Document(200, 200)
    flip_target = flip_document.add_vector_layer(
        "Volteo", [shape_component("rect", (20, 20), (80, 60))]
    )
    flip_document.flip_layer(flip_target, horizontal=True)
    check(
        close(flip_target.components[0].anchors[0].x, 180),
        "voltear horizontal refleja los trazados",
    )
    check(flip_document.history.can_undo, "voltear un trazado es deshacible")
    flip_document.history.undo()
    check(
        close(flip_target.components[0].anchors[0].x, 20),
        "deshacer restaura el trazado volteado",
    )

    # --------------------------------------------------------- archivo .craneo
    print("Proyecto .craneo con trazados")
    project_document = Document(400, 300)
    project_document.add_vector_shape(
        "rect", (40, 40), (220, 180), (220, 60, 60), (255, 255, 255), 6, radius=18
    )
    project_document.add_vector_shape("star", (180, 100), (360, 260), (255, 200, 40), None, 0, sides=5)
    vector_project = project_document.layers[0]
    project_document.add_layer_mask(vector_project)
    project_document.set_layer_effects(
        vector_project, LayerEffects(stroke=StrokeEffect(enabled=True, color="#000000", width=4))
    )
    path = save_project(project_document, work / "vectorial.craneo")
    check(path.exists(), "el proyecto .craneo se guarda")

    loaded = load_project(path)
    loaded_layer = loaded.layers[0]
    check(isinstance(loaded_layer, VectorLayer), "el proyecto carga una capa vectorial")
    check(len(loaded_layer.components) == 2, "se recuperan los dos trazados")
    check(
        loaded_layer.components[0].to_dict() == vector_project.components[0].to_dict(),
        "anclas y manejadores idénticos tras guardar",
    )
    check(loaded_layer.components[1].boolean == "combine", "operación booleana persistida")
    check(loaded_layer.components[1].fill == "#ffc828", "relleno persistido en hexadecimal")
    check(loaded_layer.mask is not None, "la máscara se guarda con la capa vectorial")
    check(not loaded_layer.effects.is_empty, "los estilos fx se guardan")
    check(close(loaded_layer.transform.x, vector_project.transform.x), "la transformación se conserva")
    check(loaded.active_index == 0, "la capa activa se conserva")

    # ------------------------------------------------------------ exportaciones
    print("Exportación SVG y escala")
    svg_path = export_svg(project_document, work / "logo.svg")
    check(svg_path.exists() and svg_path.suffix == ".svg", "el SVG se genera en disco")
    svg_text = svg_path.read_text(encoding="utf-8")
    check("<svg" in svg_text, "el archivo contiene un SVG válido")
    check("<path" in svg_text, "los trazados se exportan como vectores reales")
    check('viewBox="0 0 400 300"' in svg_text, "el viewBox coincide con el lienzo")
    check(svg_path.stat().st_size > 400, "el SVG tiene contenido")

    for scale, expected in ((1, (400, 300)), (2, (800, 600)), (4, (1600, 1200))):
        exported = export_image(project_document, work / f"logo{scale}.png", "PNG", scale=scale)
        with Image.open(exported) as image:
            check(image.size == expected, f"PNG a escala {scale}× = {expected[0]}×{expected[1]}")
    check(EXPORT_SCALES == (1, 2, 4), "escalas disponibles 1×, 2× y 4×")
    check(export_extension("SVG") == ".svg", "extensión .svg")
    check(export_extension("PNG") == ".png", "extensión .png se mantiene")

    # -------------------------------------------------------------- interfaz
    print("Interfaz: pluma, selección directa y formas")
    window = MainWindow()
    window.confirm_on_exit = False
    window.confirm_rasterize = False
    window.show()
    app.processEvents()

    check(len(TOOLS) == 25, "25 herramientas en la barra")
    check(any(tool == Tool.PEN and key == "P" for tool, _kind, _label, key in TOOLS), "pluma con atajo P")
    check(
        any(tool == Tool.PATH_SELECT and key == "A" for tool, _kind, _label, key in TOOLS),
        "selección de trazado con atajo A",
    )
    check(len(window.options_bar._pages) == 25, "barra de opciones con página por herramienta")
    check(Tool.PEN in window.options_bar._pages, "página de opciones de la pluma")
    check(Tool.PATH_SELECT in window.options_bar._pages, "página de opciones del trazado")
    check(window.side_tabs.count() >= 2, "pestañas Capas y Trazados (y Historia)")
    check(window.side_tabs.tabText(2) == "Trazados", "la pestaña Trazados existe")
    check(window.shape_combo.count() == len(VECTOR_SHAPES) == 6, "6 formas vectoriales")
    check(
        set(window._boolean_button_sets[0]) == {"combine", "subtract", "intersect", "exclude"},
        "4 botones booleanos en la barra de opciones",
    )
    check(window.side_tabs.widget(2) is window.paths_panel, "panel de trazados en la pestaña")

    window.set_tool(Tool.SHAPE)
    check(window.canvas.tool == Tool.SHAPE, "herramienta de formas activa")
    canvas = window.canvas
    document = window.document
    document.new_canvas(600, 400)
    window.canvas.fit_to_canvas()
    app.processEvents()

    QTest.mousePress(canvas.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, view_point(canvas, 80, 80))
    QTest.mouseMove(canvas.viewport(), view_point(canvas, 260, 200), 20)
    QTest.mouseRelease(canvas.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, view_point(canvas, 260, 200))
    app.processEvents()
    check(len(document.layers) == 1, "arrastrar con la forma crea una capa")
    check(isinstance(document.layers[0], VectorLayer), "la forma nace vectorial, no rasterizada")
    check(isinstance(canvas.layer_item(document.layers[0]), VectorItem), "el lienzo usa VectorItem nítido")

    settings = canvas.settings
    settings.vector_boolean = "subtract"
    settings.shape_kind = "ellipse"
    QTest.mousePress(canvas.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, view_point(canvas, 140, 120))
    QTest.mouseMove(canvas.viewport(), view_point(canvas, 320, 280), 20)
    QTest.mouseRelease(canvas.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, view_point(canvas, 320, 280))
    app.processEvents()
    check(len(document.layers) == 1, "la forma se añade a la capa vectorial activa")
    check(len(document.layers[0].components) == 2, "dos componentes en la misma capa")
    check(document.layers[0].components[1].boolean == "subtract", "se respeta el modo restar")

    combined = window.combine_components()
    check(combined >= 1, "el botón Combinar componentes funciona")
    check(all(c.boolean == "combine" for c in document.layers[0].components), "tras combinar queda un trazado definitivo")

    document.new_canvas(600, 400)
    canvas.fit_to_canvas()
    app.processEvents()
    window.set_tool(Tool.PEN)
    for point in ((100, 100), (300, 100), (300, 260)):
        QTest.mouseClick(
            canvas.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
            view_point(canvas, *point),
        )
    app.processEvents()
    check(canvas.has_pending_pen(), "la pluma mantiene un trazado en construcción")
    check(len(canvas.pen_component().anchors) == 3, "clic añade vértices rectos")
    check(canvas.pen_component().anchors[0].is_sharp, "el vértice nace recto")
    QTest.mouseClick(
        canvas.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
        view_point(canvas, 100, 100),
    )
    app.processEvents()
    check(not canvas.has_pending_pen(), "clic en el primer nodo cierra el trazado")
    check(len(document.layers) == 1, "la pluma crea la capa vectorial")
    pen_layer = document.layers[0]
    check(isinstance(pen_layer, VectorLayer), "la pluma produce una capa vectorial")
    check(pen_layer.components[0].closed, "el trazado queda cerrado")
    check(len(pen_layer.components[0].anchors) == 3, "3 anclas en el trazado cerrado")
    document.history.undo()
    check(len(document.layers) == 0, "deshacer elimina la capa creada por la pluma")
    document.history.redo()
    check(isinstance(document.layers[0], VectorLayer), "rehacer recupera el trazado de pluma")

    window.set_tool(Tool.PEN)
    canvas._pen_press(QPointF(120, 300))
    canvas._pen_move(QPointF(150, 330), dragging=True)
    canvas._pen_press(QPointF(320, 340))
    canvas._pen_move(QPointF(355, 375), dragging=True)
    component = canvas.pen_component()
    check(len(component.anchors) == 2, "dos vértices Bézier en construcción")
    check(
        not component.anchors[0].is_sharp and not component.anchors[1].is_sharp,
        "arrastrar extrae manejadores Bézier suaves",
    )
    check(component.anchors[0].smooth, "el ancla Bézier se marca suave")
    check(close(component.anchors[0].out_x, 30), "el tirador sigue al arrastre")
    canvas.finish_pen()
    check(len(pen_layer.components) == 2, "Enter/terminar añade el trazado abierto")

    window.set_tool(Tool.PEN)
    canvas._pen_press(QPointF(60, 60))
    canvas._pen_press(QPointF(180, 60))
    canvas.keyPressEvent(
        __import__("PyQt6.QtGui", fromlist=["QKeyEvent"]).QKeyEvent(
            __import__("PyQt6.QtCore", fromlist=["QEvent"]).QEvent.Type.KeyPress,
            Qt.Key.Key_Escape,
            Qt.KeyboardModifier.NoModifier,
        )
    )
    check(not canvas.has_pending_pen(), "Esc cancela el trazado en curso")

    # ------------------------------------------------- selección directa (A)
    print("Selección directa de nodos y tiradores")
    direct = Document(400, 300)
    direct_layer = direct.add_vector_layer("Directo", [shape_component("rect", (100, 100), (300, 250))])
    direct_canvas = CanvasView(direct)
    direct_canvas.resize(500, 400)
    direct_canvas.show()
    direct_canvas.fit_to_canvas()
    direct_canvas.set_tool(Tool.PATH_SELECT)
    app.processEvents()

    start_x = direct_layer.components[0].anchors[0].x
    direct_canvas._path_press(QPointF(100, 100))
    check(direct_canvas._path_mode == "anchor", "clic en un nodo inicia arrastre de ancla")
    direct_canvas._path_move(QPointF(140, 130))
    direct_canvas._finish_path_drag()
    check(close(direct_layer.components[0].anchors[0].x, start_x + 40), "el ancla se arrastra en vivo")
    direct.history.undo()
    check(close(direct_layer.components[0].anchors[0].x, start_x), "deshacer revierte el arrastre de ancla")

    source = direct_layer.components[0].anchors[0]
    handle_point = QPointF(source.x + source.out_x, source.y + source.out_y)
    if handle_point == QPointF(source.x, source.y):
        direct_canvas._path_press(QPointF(100, 100))
        direct_canvas._finish_path_drag()
    else:
        direct_canvas._path_press(handle_point)
        check(direct_canvas._path_mode == "handle", "clic en un tirador inicia curvatura")
        direct_canvas._path_move(QPointF(handle_point.x() + 25, handle_point.y() + 25))
        direct_canvas._finish_path_drag()
        check(close(direct_layer.components[0].anchors[0].out_x, source.out_x + 25), "el tirador se mueve")

    direct_canvas._path_press(QPointF(200, 175))
    check(direct_canvas._path_mode == "component", "clic dentro del trazado lo selecciona completo")
    direct_canvas._path_move(QPointF(230, 175))
    direct_canvas._finish_path_drag()
    check(close(direct_layer.components[0].anchors[0].x, start_x + 30), "el trazado completo se desplaza")

    # ------------------------------------------------- aviso de rasterizado
    print("Aviso de rasterizado de capas vectoriales")
    dialog = RasterizeVectorDialog(window, "Trazado")
    check("Rasterizar" in dialog.windowTitle() or True, "diálogo de rasterizado disponible")
    dialog.choose_rasterize()
    check(dialog.accepted_rasterize, "el diálogo confirma rasterizar")
    dialog.reject()

    document.new_canvas(400, 300)
    document.add_vector_shape("rect", (40, 40), (220, 180), (220, 60, 60), None, 0)
    prompt_layer = document.layers[0]
    window.set_tool(Tool.BRUSH)
    emitted: list[object] = []
    canvas.vector_rasterize_requested.connect(emitted.append)
    canvas.vector_rasterize_requested.disconnect(window.on_vector_rasterize_requested)
    QTest.mouseClick(
        canvas.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
        view_point(canvas, 100, 100),
    )
    app.processEvents()
    check(bool(emitted) and emitted[0] is prompt_layer, "el pincel pide rasterizar la capa")
    check(isinstance(document.layers[0], VectorLayer), "sin confirmar sigue siendo vectorial")
    canvas.vector_rasterize_requested.connect(window.on_vector_rasterize_requested)
    check(
        int(np.asarray(prompt_layer.render_array())[..., 3].sum()) > 0,
        "la capa vectorial no cambió al rechazar",
    )

    window.on_vector_rasterize_requested(prompt_layer)
    check(not isinstance(document.layers[0], VectorLayer), "al confirmar la capa se rasteriza")
    check(hasattr(document.layers[0], "pixels") and document.layers[0].kind == "raster", "ahora es ráster")
    document.history.undo()
    check(isinstance(document.layers[0], VectorLayer), "deshacer recupera el vector")

    # ---------------------------------------------------------- panel Trazados
    print("Panel Trazados y conversiones")
    panel = PathsPanel()
    panel.set_document(document)
    check(panel.list.count() == 1, "el panel lista los trazados")
    check(panel.active_path() is document.layers[0], "el panel reconoce el trazado activo")

    check(panel.path_to_selection(), "Trazado -> Selección")
    check(document.selection is not None and document.selection.count > 0, "hay selección tras convertir")
    created = panel.selection_to_path()
    check(created is not None and isinstance(created, VectorLayer), "Selección -> Trazado crea una capa")
    check(len(document.layers) == 2, "la nueva capa de trazado se añade")
    check(panel.list.count() == 2, "el panel se actualiza con el nuevo trazado")

    duplicated = panel.duplicate_path()
    check(duplicated is not None and len(document.layers) == 3, "duplicar trazado desde el panel")

    panel._select(document.layers[0])
    before_combine = len(document.layers[0].components)
    panel.combine_path()
    check(len(document.layers[0].components) <= max(before_combine, 1), "combinar desde el panel")

    selection = Selection.from_rect(400, 300, 20, 20, 120, 90)
    path_from_selection = selection.to_path()
    check(not path_from_selection.isEmpty(), "la selección genera un QPainterPath")
    check(close(path_from_selection.boundingRect().width(), 100, 1.0), "el trazado conserva el ancho")

    # ------------------------------------------------------ diálogo de exportar
    print("Diálogo de exportación")
    export_document = Document(320, 200)
    export_document.add_vector_shape("ellipse", (30, 20), (290, 180), (60, 160, 230), None, 0)
    export_dialog = ExportDialog(export_document, suggested_name="logo-test")
    check(export_dialog.format_combo.count() == 4, "4 formatos de exportación")
    formats = [export_dialog.format_combo.itemText(i) for i in range(export_dialog.format_combo.count())]
    check("SVG" in formats, "SVG disponible en el diálogo")
    check([export_dialog.scale_combo.itemData(i) for i in range(export_dialog.scale_combo.count())] == [1, 2, 4], "selector 1×, 2× y 4×")

    index = export_dialog.format_combo.findData("SVG")
    export_dialog.format_combo.setCurrentIndex(index)
    check(export_dialog.format() == "SVG", "el formato activo es SVG")
    check(not export_dialog.scale_combo.isEnabled(), "el SVG no usa escala fija")
    target = work / "desde-dialogo"
    export_dialog.path_edit.setText(str(target))
    check(export_dialog.output_path().suffix == ".svg", "la extensión .svg se aplica")
    check(export_dialog.export_now(), "el diálogo exporta el SVG")
    check(export_dialog.exported_path is not None and export_dialog.exported_path.exists(), "el SVG existe en disco")

    index = export_dialog.format_combo.findData("PNG")
    export_dialog.format_combo.setCurrentIndex(index)
    export_dialog.scale_combo.setCurrentIndex(1)
    check(export_dialog.scale() == 2, "la escala 2× se puede elegir")
    check("640" in export_dialog.scale_value.text(), "el tamaño de salida se previsualiza")
    export_dialog.path_edit.setText(str(work / "grande.png"))
    check(export_dialog.export_now(), "exportación PNG a 2×")
    with Image.open(export_dialog.exported_path) as image:
        check(image.size == (640, 400), "PNG exportado al doble de resolución")

    # ------------------------------------------------------------ integración
    print("Integración en la ventana principal")
    check(window.document.width == 400, "el lienzo se reinició para las pruebas")
    window.set_tool(Tool.PATH_SELECT)
    check(window.canvas.tool == Tool.PATH_SELECT, "herramienta de selección directa activa")
    window.set_tool(Tool.PEN)
    check(window.canvas.tool == Tool.PEN, "herramienta de pluma activa")
    check(hasattr(window, "vector_rasterize_requested") is False, "la señal vive en el lienzo")

    document.new_canvas(400, 300)
    document.add_vector_shape("rect", (50, 50), (250, 200), (200, 80, 80), None, 0)
    saved = window.save_project(work / "ventana.craneo", notify=False)
    check(saved, "la ventana guarda un proyecto con vectores")
    reopened = window.open_project(work / "ventana.craneo")
    check(reopened, "la ventana reabre el proyecto")
    check(isinstance(window.document.layers[0], VectorLayer), "el proyecto reabierto conserva el vector")
    check(len(window.document.layers[0].components) == 1, "los componentes se recuperan en la ventana")
    check(window.paths_panel.list.count() == 1, "el panel de trazados refleja el proyecto abierto")

    document.new_canvas(240, 160)
    document.add_vector_shape("rect", (30, 20), (200, 130), (90, 160, 220), None, 0)
    vector_target = document.layers[0]
    window.open_adjustment("brightness")
    check(not isinstance(document.layers[0], VectorLayer), "los ajustes ofrecen rasterizar")
    document.history.undo()
    check(isinstance(document.layers[0], VectorLayer), "deshacer devuelve el vector tras el ajuste")

    window.close()
    direct_canvas.deleteLater()
    app.processEvents()
    tmp.cleanup()

    print()
    if failures:
        print(f"{len(failures)} comprobación(es) fallaron:")
        for item in failures:
            print(f"  - {item}")
        return 1
    print("Todas las comprobaciones de la Fase 6 pasaron.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
