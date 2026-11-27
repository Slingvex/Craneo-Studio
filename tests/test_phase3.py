"""Pruebas de la Fase 3 de Craneo Studio (texto, formas, fusión y estilos fx).

Se ejecutan sin interfaz visible:

    .venv/Scripts/python.exe tests/test_phase3.py
"""

from __future__ import annotations

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PyQt6.QtCore import QPointF, Qt  # noqa: E402
from PyQt6.QtGui import QColor  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from core.document import Document, Layer  # noqa: E402
from core.effects import GlowEffect, LayerEffects, ShadowEffect, StrokeEffect  # noqa: E402
from core.shapes import render_shape  # noqa: E402
from core.text import TextContent, render_text  # noqa: E402
from ui.canvas_view import CanvasView, GradientPreview, Tool  # noqa: E402
from ui.effects_dialog import EffectsDialog  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402
from ui.text_dialog import TextDialog  # noqa: E402

failures: list[str] = []


def check(condition: bool, message: str) -> None:
    if condition:
        print(f"  ok  {message}")
    else:
        failures.append(message)
        print(f"FAIL  {message}")


def view_point(canvas: CanvasView, x: float, y: float):
    return canvas.mapFromScene(QPointF(x, y))


def drag(canvas: CanvasView, points: list[tuple[float, float]], modifiers=Qt.KeyboardModifier.NoModifier) -> None:
    viewport = canvas.viewport()
    QTest.mousePress(viewport, Qt.MouseButton.LeftButton, modifiers, view_point(canvas, *points[0]))
    for point in points[1:]:
        QTest.mouseMove(viewport, view_point(canvas, *point), 20)
    QTest.mouseRelease(viewport, Qt.MouseButton.LeftButton, modifiers, view_point(canvas, *points[-1]))
    QApplication.processEvents()


def fresh_document(window: MainWindow, width: int = 400, height: int = 300) -> Document:
    document = window.document
    document.new_canvas(width, height)
    document.history.clear()
    window.canvas.fit_to_canvas()
    QApplication.processEvents()
    return document


def solid(width: int, height: int, color: tuple[int, int, int, int]) -> np.ndarray:
    pixels = np.zeros((height, width, 4), dtype=np.uint8)
    pixels[..., :] = color
    return pixels


def main() -> int:
    app = QApplication.instance() or QApplication([])
    window = MainWindow()
    # Evita el diálogo modal de "cambios sin guardar" al cerrar en las pruebas.
    window.confirm_on_exit = False
    window.resize(1200, 820)
    window.show()
    app.processEvents()
    document: Document = window.document
    canvas: CanvasView = window.canvas
    settings = canvas.settings
    viewport = canvas.viewport()

    # ------------------------------------------------------------------ degradado
    print("Degradado: previsualización en vivo y ajuste a 45°")
    fresh_document(window)
    background = Layer("Fondo", solid(400, 300, (30, 30, 30, 255)))
    document.add_layer(background, fit=False, center=True)
    document.history.clear()
    window.set_tool(Tool.GRADIENT)
    settings.foreground = QColor(255, 255, 255, 255)
    settings.background = QColor(0, 0, 0, 255)

    QTest.mousePress(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, view_point(canvas, 80, 150))
    QTest.mouseMove(viewport, view_point(canvas, 200, 150), 20)
    app.processEvents()
    preview = canvas._gradient_item
    check(isinstance(preview, GradientPreview), "mientras se arrastra existe la previsualización del degradado")
    check(preview is not None and not preview.boundingRect().isEmpty(), "la previsualización cubre el lienzo")
    gradient_colors = preview is not None and preview._start != preview._end
    check(gradient_colors, "la línea de previsualización sigue al cursor")
    QTest.mouseRelease(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, view_point(canvas, 320, 150))
    app.processEvents()
    check(canvas._gradient_item is None, "al soltar se retira la previsualización")
    left = background.pixels[150, 90]
    right = background.pixels[150, 310]
    check(int(left[0]) > 200, f"el degradado se aplicó (izquierda clara: {int(left[0])})")
    check(int(right[0]) < 60, f"el degradado se aplicó (derecha oscura: {int(right[0])})")

    canvas._gradient_start = QPointF(100.0, 100.0)
    snapped = canvas.snap_gradient_end(QPointF(240.0, 118.0), True)
    angle = np.degrees(np.arctan2(snapped.y() - 100.0, snapped.x() - 100.0))
    check(
        abs((angle / 45.0) - round(angle / 45.0)) < 1e-6 and abs(snapped.y() - 100.0) < 1e-6,
        f"Shift ajusta el ángulo a múltiplos de 45° ({angle:.1f}°)",
    )
    snapped_diagonal = canvas.snap_gradient_end(QPointF(180.0, 168.0), True)
    check(
        abs((snapped_diagonal.x() - 100.0) - (snapped_diagonal.y() - 100.0)) < 1e-6,
        "Shift conserva la diagonal exacta en 45°",
    )
    free = canvas.snap_gradient_end(QPointF(240.0, 118.0), False)
    check(abs(free.y() - 118.0) < 1e-6, "sin Shift el punto final queda exactamente bajo el cursor")

    # ----------------------------------------------------------------------- texto
    print("Texto editable")
    fresh_document(window)
    content = TextContent(text="Craneo", family="Arial", size=72, bold=True, color="#ff8800")
    text_layer = document.add_text_layer(content, 60, 80)
    app.processEvents()
    check(text_layer.text == content, "la capa guarda el contenido de texto")
    check(text_layer.width > 80 and text_layer.height > 40, f"el texto se rasteriza ({text_layer.width}×{text_layer.height})")
    check(int(text_layer.pixels[..., 3].sum()) > 0, "el texto tiene píxeles visibles")
    orange = text_layer.pixels[..., 0].max() >= 250 and text_layer.pixels[..., 2].max() <= 40
    check(orange, "el texto usa el color configurado (#ff8800)")

    accented = render_text(TextContent(text="Ñandú áéí", size=48))
    check(int(accented[..., 3].sum()) > 0, "se renderizan acentos y eñes")

    before_width = text_layer.width
    changed = document.set_text(text_layer, TextContent(text="Craneo Studio", family="Arial", size=72), "Editar texto")
    app.processEvents()
    check(changed and text_layer.width > before_width, "editar el texto vuelve a rasterizar la capa")
    check(text_layer.name.startswith("Craneo Studio"), "el nombre de la capa sigue al texto")
    document.history.undo()
    app.processEvents()
    check(text_layer.text.text == "Craneo" and text_layer.width == before_width, "deshacer recupera el texto anterior")
    document.history.redo()
    app.processEvents()
    check(text_layer.text.text == "Craneo Studio", "rehacer aplica el texto nuevo")

    dialog = TextDialog(TextContent(text="Hola", size=40), window)
    dialog.editor.setPlainText("Miniatura")
    dialog.size_spin.setValue(96)
    dialog.bold_button.setChecked(True)
    dialog.align_combo.setCurrentIndex(dialog.align_combo.findData("center"))
    dialog_content = dialog.content()
    check(dialog_content.text == "Miniatura" and dialog_content.size == 96, "el diálogo devuelve el texto y tamaño editados")
    check(dialog_content.bold and dialog_content.align == "center", "el diálogo conserva negrita y alineación")
    dialog.close()

    document.update_transform(text_layer, rotation=12.0, scale_x=1.5, scale_y=1.5)
    check(text_layer.text is not None and text_layer.transform.rotation == 12.0, "la capa de texto se mueve/escala/rota como cualquier capa")

    standalone = CanvasView(Document(300, 200))
    requested: list = []
    standalone.text_requested.connect(requested.append)
    standalone.text_edit_requested.connect(requested.append)
    standalone.resize(600, 400)
    standalone.show()
    standalone.set_tool(Tool.TEXT)
    QTest.mouseClick(standalone.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, standalone.mapFromScene(QPointF(100, 80)))
    app.processEvents()
    check(len(requested) == 1 and hasattr(requested[0], "x"), "la herramienta Texto pide crear una capa en el punto del clic")

    standalone.document.add_text_layer(TextContent(text="Doble", size=40), 60, 60)
    QApplication.processEvents()
    before_signal = len(requested)
    QTest.mouseDClick(standalone.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, standalone.mapFromScene(QPointF(100, 90)))
    app.processEvents()
    check(len(requested) == before_signal + 1, "doble clic sobre una capa de texto pide volver a editarla")
    standalone.close()

    # ---------------------------------------------------------------------- formas
    print("Formas vectoriales")
    fresh_document(window)
    window.set_tool(Tool.SHAPE)
    settings.shape_fill = QColor(77, 139, 208, 255)
    settings.shape_stroke = QColor(255, 255, 255, 255)
    settings.shape_width = 6
    for kind, label in (("rect", "Rectángulo"), ("ellipse", "Elipse"), ("line", "Línea"), ("arrow", "Flecha")):
        settings.shape_kind = kind
        index = window.shape_combo.findData(kind)
        window.shape_combo.setCurrentIndex(index)
        before_layers = len(document.layers)
        drag(canvas, [(80, 70), (300, 230)])
        app.processEvents()
        check(len(document.layers) == before_layers + 1, f"arrastrar crea la forma {label}")
        created = document.active_layer
        check(created is not None and created.name == label, f"la capa se llama {label}")
        check(created is not None and int((created.pixels[..., 3] > 0).sum()) > 100, f"{label} tiene píxeles dibujados")
        document.history.undo()
        app.processEvents()
        check(len(document.layers) == before_layers, f"deshacer elimina la forma {label}")

    settings.shape_kind = "rect"
    window.set_tool(Tool.SHAPE)
    drag(canvas, [(100, 80), (260, 180)], Qt.KeyboardModifier.ShiftModifier)
    app.processEvents()
    square = document.active_layer
    inner = square.pixels[..., 3] > 10
    rows = np.flatnonzero(inner.any(axis=1))
    cols = np.flatnonzero(inner.any(axis=0))
    height = int(rows[-1] - rows[0] + 1) if rows.size else 0
    width = int(cols[-1] - cols[0] + 1) if cols.size else 0
    check(abs(width - height) <= 2, f"Shift dibuja un cuadrado perfecto ({width}×{height})")

    pixels, offset_x, offset_y = render_shape("ellipse", (0, 0), (100, 60), (255, 0, 0), (0, 0, 0), 4)
    check(pixels.shape[0] > 60 and pixels.shape[1] > 100, "render_shape devuelve una imagen ajustada")
    check(np.asarray(pixels)[..., 3].max() == 255, "la forma tiene relleno opaco")

    # ---------------------------------------------------------------- modos de fusión
    print("Modos de fusión")
    fresh_document(window)
    bottom = Layer("Fondo", solid(400, 300, (200, 200, 200, 255)))
    document.add_layer(bottom, fit=False, center=True)
    top_pixels = np.zeros((200, 200, 4), dtype=np.uint8)
    top_pixels[...] = (100, 100, 100, 255)
    top = Layer("Figura", top_pixels)
    document.add_layer(top, fit=False, center=True)
    document.history.clear()
    app.processEvents()
    check(window.layers_panel.blend_combo.count() == 5, "el panel ofrece los cinco modos de fusión")

    expected = {"multiply": 78, "screen": 222, "overlay": 188, "soft_light": 191}
    for mode, value in expected.items():
        index = window.layers_panel.blend_combo.findData(mode)
        window.layers_panel.blend_combo.setCurrentIndex(index)
        app.processEvents()
        check(top.blend_mode == mode, f"el desplegable aplica el modo {mode}")
        composite = np.asarray(document.composite())
        got = int(composite[150, 200, 0])
        check(abs(got - value) <= 2, f"{mode} compone el color esperado ({got} ~ {value})")
        check(int(composite[20, 20, 0]) == 200, f"{mode} no altera los píxeles de fuera")

    for _ in range(4):
        document.history.undo()
    app.processEvents()
    check(top.blend_mode == "normal", "deshacer revierte los modos de fusión")
    check(np.asarray(document.composite())[150, 200, 0] == 100, "al volver a normal la capa recupera su color original")

    # ------------------------------------------------------------ estilos de capa
    print("Estilos de capa no destructivos (fx)")
    fresh_document(window)
    figure_pixels = np.zeros((160, 160, 4), dtype=np.uint8)
    figure_pixels[40:120, 40:120] = (60, 150, 90, 255)
    figure = Layer("Personaje", figure_pixels)
    document.add_layer(figure, fit=False, center=True)
    document.history.clear()
    app.processEvents()
    original = figure.pixels.copy()

    strokes = LayerEffects(stroke=StrokeEffect(enabled=True, width=7, color="#ffffff"))
    document.set_layer_effects(figure, strokes)
    app.processEvents()
    check(figure.effects.stroke.enabled, "el contorno queda activo en la capa")
    composite = np.asarray(document.composite())
    check(tuple(int(v) for v in composite[150, 156][:3]) == (255, 255, 255), "el contorno dibuja blanco alrededor de la silueta")
    check(np.array_equal(figure.pixels, original), "los píxeles originales no se destruyen")

    item = canvas.layer_item(figure)
    check(item is not None and item.boundingRect().height() > figure.height, "el elemento del lienzo reserva espacio para los efectos")
    check(item is not None and item._fx_image is not None, "el lienzo cachea la imagen con efectos")

    document.history.undo()
    app.processEvents()
    check(figure.effects.is_empty, "deshacer quita los estilos de capa")
    document.history.redo()
    app.processEvents()
    check(not figure.effects.is_empty, "rehacer los vuelve a aplicar")

    shadow_layer = Layer("Sombra", figure_pixels)
    document.add_layer(shadow_layer, fit=False, center=True)
    shadow = LayerEffects(shadow=ShadowEffect(enabled=True, color="#000000", opacity=90, distance_x=16, distance_y=16, blur=4))
    document.set_layer_effects(shadow_layer, shadow)
    composite = np.asarray(document.composite())
    right = composite[200, 250]
    check(right[3] > 0 and int(right[0]) < 160, f"la sombra se desplaza en X/Y ({tuple(int(v) for v in right)})")

    glow = LayerEffects(glow=GlowEffect(enabled=True, color="#00ff00", size=12, opacity=80))
    document.set_layer_effects(shadow_layer, glow)
    composite = np.asarray(document.composite())
    neon = composite[150, 150]
    check(neon[3] > 0 and int(neon[1]) > 60, f"el resplandor colorea los bordes ({tuple(int(v) for v in neon)})")

    # --------------------------------------------------------- diálogo de efectos
    print("Diálogo fx con vista previa en vivo")
    document.set_layer_effects(shadow_layer, LayerEffects())
    document.history.clear()
    effects_dialog = EffectsDialog(document, shadow_layer, window)
    check(effects_dialog.preview.pixmap() is not None and not effects_dialog.preview.pixmap().isNull(), "el diálogo muestra una vista previa")
    effects_dialog.stroke_check.setChecked(True)
    effects_dialog.stroke_width.setValue(12)
    app.processEvents()
    check(shadow_layer.effects.stroke.enabled, "marcar el contorno actualiza la capa en vivo")
    effects_dialog.shadow_check.setChecked(True)
    app.processEvents()
    check(shadow_layer.effects.shadow.enabled, "marcar la sombra también se aplica en vivo")
    effects_dialog.accept()
    app.processEvents()
    check(document.history.undo_label == "Estilos de capa", "aceptar registra un paso de historial")
    document.history.undo()
    app.processEvents()
    check(shadow_layer.effects.is_empty, "un solo deshacer revierte todos los efectos del diálogo")

    cancel_dialog = EffectsDialog(document, shadow_layer, window)
    cancel_dialog.glow_check.setChecked(True)
    app.processEvents()
    check(shadow_layer.effects.glow.enabled, "la vista previa en vivo activa el resplandor")
    cancel_dialog.reject()
    app.processEvents()
    check(shadow_layer.effects.is_empty, "cancelar restaura los efectos anteriores")

    # ------------------------------------------------------------ panel / señales
    print("Integración del panel de capas")
    requested_layers: list = []
    window.layers_panel.effects_requested.connect(requested_layers.append)
    try:
        window.layers_panel.effects_requested.disconnect(window.open_effects_dialog)
    except TypeError:
        pass
    document.set_active_layer(shadow_layer)
    app.processEvents()
    window.layers_panel.fx_button.click()
    app.processEvents()
    check(requested_layers == [shadow_layer], "el botón fx pide abrir los estilos de la capa activa")

    row = window.layers_panel._row_for(shadow_layer)
    document.set_layer_effects(shadow_layer, strokes)
    app.processEvents()
    check(row is not None and not row.fx_badge.isHidden(), "la fila de capa muestra la insignia fx")

    window.set_tool(Tool.TEXT)
    text_index = window.options_bar._pages[Tool.TEXT]
    check(window.options_bar.stack.currentIndex() == text_index, "la barra de opciones muestra las opciones de texto")
    window.set_tool(Tool.SHAPE)
    check(window.options_bar.stack.currentIndex() == window.options_bar._pages[Tool.SHAPE], "la barra de opciones muestra las opciones de formas")
    check(Tool.TEXT in window._tool_buttons and Tool.SHAPE in window._tool_buttons, "las herramientas Texto y Formas están en la barra izquierda")

    window.activateWindow()
    QTest.qWait(120)
    app.processEvents()
    window.set_tool(Tool.MOVE)
    QTest.keyClick(window, Qt.Key.Key_T)
    app.processEvents()
    check(canvas.tool == Tool.TEXT, "el atajo T activa la herramienta Texto")
    QTest.keyClick(window, Qt.Key.Key_U)
    app.processEvents()
    check(canvas.tool == Tool.SHAPE, "el atajo U activa la herramienta Formas")

    # ------------------------------------------------------- historial encadenado
    print("Historial con texto, fusión y fx")
    fresh_document(window)
    base = Layer("Base", solid(400, 300, (180, 180, 180, 255)))
    document.add_layer(base, fit=False, center=True)
    document.history.clear()
    text = document.add_text_layer(TextContent(text="Título", size=60, color="#ffffff"), 40, 40)
    document.set_blend_mode(text, "multiply")
    document.set_layer_effects(text, LayerEffects(stroke=StrokeEffect(True, 5, "#000000")))
    document.set_text(text, TextContent(text="Título grande", size=80, color="#ffffff"))
    steps = len(document.history)
    check(steps >= 4, f"se encadenan los pasos de historial ({steps})")
    document.history.undo()
    app.processEvents()
    check(text.blend_mode == "multiply", "deshacer el texto no pierde el modo de fusión")
    check(not text.effects.is_empty, "el contorno sigue activo tras deshacer el texto")
    document.history.undo()
    app.processEvents()
    check(text.effects.is_empty, "el siguiente deshacer quita los estilos")
    document.history.undo()
    app.processEvents()
    check(text.blend_mode == "normal", "otro deshacer vuelve al modo normal")
    document.history.undo()
    app.processEvents()
    check(len(document.layers) == 1, "deshacer todo elimina la capa de texto")
    for _ in range(steps):
        document.history.redo()
    app.processEvents()
    check(len(document.layers) == 2 and text.blend_mode == "multiply", "rehacer reconstruye la capa, la fusión y el texto")

    window.close()
    print()
    if failures:
        print(f"{len(failures)} comprobación(es) fallida(s):")
        for message in failures:
            print(f" - {message}")
        return 1
    print("Todas las comprobaciones de la Fase 3 pasaron.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
