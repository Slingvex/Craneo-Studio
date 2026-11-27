"""Pruebas de la Fase 8: pintura directa, ranuras, barra contextual e historia.

Se ejecutan sin interfaz visible con la plataforma Qt "offscreen":

    .venv/Scripts/python.exe tests/test_phase8.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PyQt6.QtCore import QPointF, Qt  # noqa: E402
from PyQt6.QtGui import QColor  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from core.document import Document  # noqa: E402
from core.selection import Selection  # noqa: E402
from core.vector import VectorLayer, shape_component  # noqa: E402
from ui.canvas_view import CanvasView, Tool  # noqa: E402
from ui.contextual_bar import ContextualBar  # noqa: E402
from ui.history_panel import HistoryPanel  # noqa: E402
from ui.main_window import TOOL_GROUPS, MainWindow  # noqa: E402
from ui.tool_slots import ToolSlotButton, slot_for  # noqa: E402

failures: list[str] = []


def check(condition: bool, message: str) -> None:
    if condition:
        print(f"  ok  {message}")
    else:
        failures.append(message)
        print(f"FAIL  {message}")


def view_point(canvas: CanvasView, x: float, y: float):
    return canvas.mapFromScene(QPointF(x, y))


def click(canvas: CanvasView, x: float, y: float) -> None:
    QTest.mouseClick(
        canvas.viewport(),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        view_point(canvas, x, y),
    )


def drag(canvas: CanvasView, start: tuple[float, float], end: tuple[float, float]) -> None:
    viewport = canvas.viewport()
    QTest.mousePress(
        viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, view_point(canvas, *start)
    )
    QTest.mouseMove(viewport, view_point(canvas, *end), 20)
    QTest.mouseRelease(
        viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, view_point(canvas, *end)
    )


def slot_button(window: MainWindow, tool: Tool) -> ToolSlotButton | None:
    for button in window._slot_buttons:
        if tool in button.tools:
            return button
    return None


def main() -> int:
    app = QApplication.instance() or QApplication([])

    window = MainWindow()
    window.confirm_on_exit = False
    window.resize(1400, 900)
    window.show()
    app.processEvents()
    canvas = window.canvas
    document = window.document

    # ------------------------------------------- pintura directa en lienzo
    print("Pintura directa en un lienzo vacío")
    document.new_canvas(300, 200)
    document.history.clear()
    canvas.fit_to_canvas()
    app.processEvents()
    check(len(document.layers) == 0, "el lienzo nuevo no tiene capas")

    window.set_tool(Tool.BRUSH)
    click(canvas, 150, 100)
    app.processEvents()
    check(len(document.layers) == 1, "el pincel crea una capa automáticamente")
    layer = document.layers[0]
    check(layer.name == "Capa 1", "la capa automática se llama \"Capa 1\"")
    check(layer.width == 300 and layer.height == 200, "la capa ocupa todo el lienzo")
    check(layer.pixels[100, 150, 3] > 0, "el primer trazo se dibuja de inmediato")
    check(document.active_layer is layer, "la capa creada queda activa")

    document.history.undo()
    app.processEvents()
    check(layer.pixels[100, 150, 3] == 0, "deshacer revierte el primer trazo")
    document.history.redo()

    click(canvas, 180, 120)
    app.processEvents()
    check(len(document.layers) == 1, "el segundo trazo reutiliza la capa")

    document.set_active_layer(None)
    click(canvas, 60, 60)
    app.processEvents()
    check(len(document.layers) == 1, "sin capa activa se reutiliza la que ya existe")
    check(document.active_layer is layer, "la capa existente vuelve a quedar activa")

    print("Bote y degradado sin capas")
    document.new_canvas(200, 150)
    document.history.clear()
    canvas.fit_to_canvas()
    app.processEvents()
    window.set_tool(Tool.BUCKET)
    window.canvas.settings.foreground = QColor(10, 200, 120, 255)
    click(canvas, 100, 75)
    app.processEvents()
    check(len(document.layers) == 1, "el bote crea la capa al rellenar")
    filled = document.layers[0].pixels
    check(filled[75, 100, 3] == 255, "el relleno cubre el punto del clic")
    check(tuple(int(v) for v in filled[75, 100, :3]) == (10, 200, 120), "el relleno usa el color frontal")

    document.new_canvas(200, 150)
    document.history.clear()
    canvas.fit_to_canvas()
    app.processEvents()
    window.set_tool(Tool.GRADIENT)
    drag(canvas, (20, 75), (180, 75))
    app.processEvents()
    check(len(document.layers) == 1, "el degradado crea la capa automáticamente")
    gradient = document.layers[0].pixels
    check(gradient[75, 20, 3] == 255 and gradient[75, 180, 3] == 255, "el degradado se pinta en todo el trazo")
    check(
        not np.array_equal(gradient[75, 20, :3], gradient[75, 180, :3]),
        "el degradado varía del color frontal al de fondo",
    )

    # ------------------------------------------------- capa vacía manual
    print("Botón de nueva capa vacía")
    document.new_canvas(120, 90)
    document.history.clear()
    app.processEvents()
    blank = window.add_blank_layer()
    check(len(document.layers) == 1, "add_blank_layer añade una capa")
    check(blank.width == 120 and blank.height == 90, "la capa vacía mide el lienzo")
    check(int(blank.pixels[..., 3].max()) == 0, "la capa vacía es transparente")
    check(blank.name == "Capa 1", "nombre secuencial de la capa vacía")

    window.layers_panel.new_layer_button.click()
    app.processEvents()
    check(len(document.layers) == 2, "el botón del panel crea otra capa")
    check(document.layers[-1].name == "Capa 2", "la segunda capa se numera")
    check(document.layers[-1].width == document.width, "la nueva capa usa el ancho del documento")

    # ------------------------------------------------------- ranuras
    print("Barra de herramientas agrupada en ranuras")
    check(len(TOOL_GROUPS) == 6, "seis grupos lógicos de Photoshop")
    check(len(window._slot_buttons) == 8, "ocho ranuras en la barra")
    check(len(window._tool_buttons) == 25, "las 25 herramientas siguen disponibles")
    check(
        all(tool in window._tool_buttons for tool in Tool),
        "toda herramienta tiene su botón en la barra",
    )

    titles = [group.title for group in TOOL_GROUPS]
    check(titles[0] == "Mover y selección", "primer grupo: Mover y selección")
    check(any("Pintura" in title for title in titles), "existe el grupo Pintura")
    check(any("Vector" in title for title in titles), "existe el grupo Vector y texto")

    selection_slot = slot_for(Tool.SELECT_WAND)
    check(selection_slot is not None and len(selection_slot.tools) == 6, "la ranura de selección tiene 6 variantes")
    paint_slot = slot_for(Tool.BRUSH)
    check(paint_slot is not None and paint_slot.tools == (Tool.BRUSH, Tool.ERASER, Tool.GRADIENT, Tool.BUCKET), "Pincel, Borrador, Degradado y Bote comparten ranura")
    retouch_slot = slot_for(Tool.HEAL)
    check(
        retouch_slot is not None
        and retouch_slot.tools
        == (Tool.HEAL, Tool.PATCH, Tool.CLONE, Tool.BLUR, Tool.DODGE, Tool.SPONGE),
        "Corrector, Parche, Clonar, Enfoque, Tonos y Esponja comparten ranura",
    )
    menu_entries = slot_button(window, Tool.BRUSH)
    check(menu_entries is not None and len(menu_entries.entries) == 4, "la ranura ofrece sus 4 subherramientas")

    window.set_tool(Tool.BRUSH)
    check(slot_button(window, Tool.BRUSH).property("checked") is True, "la ranura de pintura queda marcada")
    check(slot_button(window, Tool.MOVE).property("checked") is False, "las demás ranuras no")

    window.cycle_tool_shortcut("B")
    check(canvas.tool is Tool.ERASER, "Shift+B pasa de Pincel a Borrador")
    window.cycle_tool_shortcut("B")
    check(canvas.tool is Tool.GRADIENT, "Shift+B sigue con Degradado")
    window.cycle_tool_shortcut("G")
    check(canvas.tool is Tool.BUCKET, "Shift+G dentro de la ranura continúa el ciclo")

    window.set_tool(Tool.MOVE)
    window.cycle_tool_shortcut("L")
    check(canvas.tool is Tool.SELECT_POLYGON, "Shift+L desde otra familia va al lazo poligonal")
    window.set_tool(Tool.SELECT_ELLIPSE)
    window.cycle_tool_shortcut("L")
    check(canvas.tool is Tool.SELECT_LASSO, "Shift+L dentro de la familia pasa al lazo libre")
    window.set_tool(Tool.SELECT_RECT)
    window.cycle_tool_shortcut("L")
    check(canvas.tool is Tool.SELECT_LASSO, "Shift+L con una selección activa alterna el lazo")

    button = slot_button(window, Tool.BRUSH)
    button._choose(Tool.BUCKET)
    app.processEvents()
    check(canvas.tool is Tool.BUCKET, "elegir del menú flotante activa la variante")
    check(button.current_tool is Tool.BUCKET, "la ranura recuerda la variante elegida")
    check(button.key_label.text() == "G", "la ranura muestra el atajo de la variante")

    window.activateWindow()
    window.set_tool(Tool.BRUSH)
    QTest.keyClick(window, Qt.Key.Key_B, Qt.KeyboardModifier.ShiftModifier)
    app.processEvents()
    check(canvas.tool in (Tool.ERASER, Tool.GRADIENT), "Shift+B por teclado alterna la ranura")
    check(
        any("Shift+B" in shortcut.key().toString().replace(" ", "") for shortcut in window._shortcuts),
        "el atajo Shift+B está registrado",
    )

    # ------------------------------------------------- colores D / X
    print("Colores frontal y de fondo")
    settings = canvas.settings
    settings.foreground = QColor(200, 20, 20, 255)
    settings.background = QColor(20, 20, 200, 255)
    window.activateWindow()
    QTest.keyClick(window, Qt.Key.Key_D)
    app.processEvents()
    check(
        settings.foreground.getRgb()[:3] == (20, 20, 20)
        and settings.background.getRgb()[:3] == (255, 255, 255),
        "D restaura negro / blanco",
    )
    QTest.keyClick(window, Qt.Key.Key_X)
    app.processEvents()
    check(
        settings.foreground.getRgb()[:3] == (255, 255, 255)
        and settings.background.getRgb()[:3] == (20, 20, 20),
        "X intercambia frontal y fondo",
    )
    window.reset_colors()
    check(settings.foreground.getRgb()[:3] == (20, 20, 20), "reset_colors vuelve al negro")

    # ----------------------------------------------- barra contextual
    print("Barra de tareas contextual")
    document.new_canvas(220, 160)
    document.history.clear()
    canvas.fit_to_canvas()
    window.set_tool(Tool.MOVE)
    app.processEvents()
    bar: ContextualBar = window.contextual_bar
    check(bar is not None and bar.isVisible(), "la barra contextual flota sobre el lienzo")
    check(isinstance(bar.parentWidget(), CanvasView), "la barra vive dentro del lienzo")

    blank = window.add_blank_layer()
    app.processEvents()
    labels = bar.action_labels()
    check(labels == ["Quitar fondo", "Duplicar", "Añadir máscara", "fx"], f"acciones de capa: {labels}")

    before = len(document.layers)
    bar.trigger("Duplicar")
    app.processEvents()
    check(len(document.layers) == before + 1, "Duplicar de la barra crea la copia")
    check(document.active_layer is not blank, "la copia queda activa")

    window.action_contextual.trigger()
    check(not bar.isVisible(), "Vista -> Barra contextual la oculta")
    window.action_contextual.trigger()
    check(bar.isVisible(), "la barra vuelve a mostrarse")

    document.select_all()
    window.update_contextual_bar()
    labels = bar.action_labels()
    check(labels == ["Invertir selección", "Rellenar", "Recortar a selección", "Deseleccionar"], f"acciones de selección: {labels}")
    check(bar.isVisible(), "con selección activa la barra es visible")

    settings.foreground = QColor(240, 120, 30, 255)
    bar.trigger("Rellenar")
    app.processEvents()
    active = document.active_layer
    check(active is not None and int(active.pixels[..., 3].max()) == 255, "Rellenar cubre la capa activa")
    check(
        tuple(int(v) for v in active.pixels[80, 110, :3]) == (240, 120, 30),
        "el relleno usa el color frontal",
    )

    mask = np.zeros((160, 220), dtype=bool)
    mask[40:100, 50:120] = True
    document.set_selection(Selection(mask))
    window.update_contextual_bar()
    check(window.crop_to_selection(), "Recortar a selección devuelve True")
    check(document.width == 70 and document.height == 60, "el lienzo se recorta al área seleccionada")
    check(document.selection is None, "tras recortar se deselecciona")

    text_layer = document.add_text_layer(settings.text_content("Craneo"), 5, 5)
    document.set_active_layer(text_layer)
    window.update_contextual_bar()
    labels = bar.action_labels()
    check("Editar texto" in labels and "Exportar SVG…" in labels, f"acciones de texto: {labels}")
    check("Alinear al centro" in labels, "el texto ofrece alineación")

    vector = VectorLayer(
        "Isotipo",
        80,
        80,
        [shape_component("rect", (5, 5), (45, 45)), shape_component("ellipse", (10, 10), (40, 40))],
    )
    document.add_layer(vector, fit=False, center=False, record=False)
    document.set_active_layer(vector)
    window.update_contextual_bar()
    labels = bar.action_labels()
    check("Combinar formas" in labels and "Exportar SVG…" in labels, f"acciones vectoriales: {labels}")
    check("Estilos fx…" in labels, "el vector ofrece estilos")

    # ------------------------------------------------------ panel Historia
    print("Panel de Historia visual")
    document.new_canvas(120, 90)
    document.history.clear()
    app.processEvents()
    history_panel: HistoryPanel = window.history_panel
    check(window.side_tabs.count() == 4, "el panel lateral tiene cuatro pestañas")
    check(window.side_tabs.tabText(3) == "Historia", "la pestaña Historia existe")
    check(history_panel.list.count() == 1, "el historial empieza en el estado inicial")

    window.add_blank_layer()
    window.add_blank_layer()
    app.processEvents()
    check(history_panel.list.count() == 3, "cada acción añade un estado a la lista")
    check(history_panel.list.currentRow() == 2, "el estado actual queda resaltado")
    check(len(document.layers) == 2, "hay dos capas tras las acciones")

    history_panel.list.setCurrentRow(0)
    app.processEvents()
    check(len(document.layers) == 0, "saltar al estado inicial deshace las capas")
    check(document.history.position == 0, "la pila queda en la posición 0")

    history_panel.list.setCurrentRow(2)
    app.processEvents()
    check(len(document.layers) == 2, "saltar al final rehace los pasos")
    check(document.history.position == 2, "la pila vuelve a la posición 2")

    history_panel.undo_button.click()
    app.processEvents()
    check(len(document.layers) == 1, "el botón Deshacer del panel funciona")
    history_panel.redo_button.click()
    app.processEvents()
    check(len(document.layers) == 2, "el botón Rehacer del panel funciona")

    # --------------------------------------------- pistas de herramienta
    print("Pistas de herramienta en vivo")
    window.set_tool(Tool.BRUSH)
    brush_hint = window.tool_hint_label.text()
    check("Pincel" in brush_hint, "la barra de estado explica el Pincel")
    check("Shift" in brush_hint and "Alt" in brush_hint, "la pista menciona Shift y Alt")
    window.set_tool(Tool.MOVE)
    move_hint = window.tool_hint_label.text()
    check(move_hint != brush_hint and "Mover" in move_hint, "la pista cambia con la herramienta")
    check("Esc" in move_hint, "la pista incluye Esc")

    # ------------------------------------------------- espacios de trabajo
    print("Espacios de trabajo")
    check(window.workspace_combo.count() == 3, "tres espacios de trabajo disponibles")
    check(
        [window.workspace_combo.itemText(i) for i in range(3)]
        == ["Completo", "Diseño de Logos", "Edición y Miniaturas"],
        "nombres de los espacios",
    )

    window.workspace_combo.setCurrentText("Diseño de Logos")
    app.processEvents()
    check(window.side_tabs.tabText(0) == "Trazados", "Diseño de Logos pone Trazados primero")
    check(window.side_tabs.currentWidget() is window.paths_panel, "Diseño de Logos enfoca Trazados")
    check(window.side_tabs.tabText(3) == "Historia", "Historia sigue accesible")

    window.workspace_combo.setCurrentText("Edición y Miniaturas")
    app.processEvents()
    check(window.side_tabs.count() == 3, "Edición y Miniaturas oculta Trazados")
    check(window.side_tabs.indexOf(window.paths_panel) == -1, "Trazados no está en este espacio")
    check(window.side_tabs.tabText(0) == "Capas", "Capas queda primero")

    window.workspace_combo.setCurrentText("Completo")
    app.processEvents()
    check(window.side_tabs.count() == 4, "Completo restaura las cuatro pestañas")
    check(window.side_tabs.tabText(3) == "Historia", "Capas, Propiedades, Trazados e Historia en orden")

    print(f"\n{len(failures)} comprobación(es) fallida(s)") if failures else print("\nTodas las comprobaciones pasaron")
    for failure in failures:
        print(f" - {failure}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
