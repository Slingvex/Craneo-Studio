"""Pruebas básicas de la Fase 2 de Craneo Studio (pintura, selección e historial).

Se ejecutan sin interfaz visible:

    .venv/Scripts/python.exe tests/test_phase2.py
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
from core.selection import Selection  # noqa: E402
from ui.canvas_view import CanvasView, Tool  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402

failures: list[str] = []


def check(condition: bool, message: str) -> None:
    if condition:
        print(f"  ok  {message}")
    else:
        failures.append(message)
        print(f"FAIL  {message}")


def view_point(canvas: CanvasView, x: float, y: float):
    return canvas.mapFromScene(QPointF(x, y))


def drag(canvas: CanvasView, points: list[tuple[float, float]]) -> None:
    viewport = canvas.viewport()
    QTest.mousePress(
        viewport,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        view_point(canvas, *points[0]),
    )
    for point in points[1:]:
        QTest.mouseMove(viewport, view_point(canvas, *point), 20)
    QTest.mouseRelease(
        viewport,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        view_point(canvas, *points[-1]),
    )
    QApplication.processEvents()


def fresh_document(window: MainWindow, image: np.ndarray) -> Layer:
    document = window.document
    document.new_canvas(300, 200)
    layer = Layer("Prueba", image)
    document.add_layer(layer, fit=False, center=True)
    document.history.clear()
    window.canvas.fit_to_canvas()
    QApplication.processEvents()
    return layer


def solid(width: int, height: int, color: tuple[int, int, int, int]) -> np.ndarray:
    pixels = np.zeros((height, width, 4), dtype=np.uint8)
    pixels[..., :] = color
    return pixels


def two_color_layer() -> np.ndarray:
    pixels = np.zeros((200, 300, 4), dtype=np.uint8)
    pixels[:, :150] = (220, 40, 40, 255)
    pixels[:, 150:] = (40, 90, 220, 255)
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

    print("Regresión de containsPoint con clic real en capa rotada")
    layer = fresh_document(window, solid(300, 200, (200, 90, 50, 255)))
    document.update_transform(layer, x=150, y=100, rotation=25.0, scale_x=1.2, scale_y=1.2)
    window.set_tool(Tool.MOVE)
    app.processEvents()
    check(canvas._overlay.isVisible(), "el marco de transformación está visible")
    QTest.mouseClick(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, view_point(canvas, 150, 100))
    app.processEvents()
    check(document.active_layer is layer, "clic en el centro de la capa rotada la selecciona")
    QTest.mouseClick(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, view_point(canvas, 190, 115))
    app.processEvents()
    check(document.active_layer is layer, "clic dentro del polígono rotado no cierra la app")
    document.update_transform(layer, rotation=0.0, scale_x=0.4, scale_y=0.4)
    app.processEvents()
    QTest.mouseClick(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, view_point(canvas, 20, 20))
    app.processEvents()
    check(document.active_layer is None, "clic fuera de la capa deselecciona")

    print("Pincel con interpolación de puntos")
    layer = fresh_document(window, np.zeros((200, 300, 4), dtype=np.uint8))
    settings.brush_size = 40
    settings.brush_hardness = 100
    settings.brush_opacity = 100
    settings.foreground = QColor(230, 30, 30, 255)
    window.set_tool(Tool.BRUSH)
    history_before = len(document.history)
    drag(canvas, [(60, 60), (240, 60)])
    painted = layer.pixels[60, 150]
    check(painted[3] == 255 and painted[0] > 200, f"el trazo pinta en la capa {tuple(int(v) for v in painted)}")
    check(len(document.history) == history_before + 1, "el trazo se registra en el historial")
    check(layer.pixels[60, 90, 3] > 0, "los puntos intermedios se interpolan (sin huecos)")
    check(layer.pixels[60, 235, 3] > 0, "el trazo llega al final del arrastre")

    print("Deshacer / rehacer")
    document.history.undo()
    check(layer.pixels[60, 150, 3] == 0, "deshacer elimina la pincelada")
    document.history.redo()
    check(layer.pixels[60, 150, 3] == 255, "rehacer la recupera")
    window.activateWindow()
    QTest.keyClick(window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    app.processEvents()
    check(layer.pixels[60, 150, 3] == 0, "Ctrl+Z deshace desde el atajo")

    print("Pintura sobre capa rotada")
    rotated_layer = fresh_document(window, np.zeros((200, 300, 4), dtype=np.uint8))
    document.update_transform(rotated_layer, rotation=35.0, scale_x=1.0, scale_y=1.0)
    settings.brush_size = 16
    settings.brush_hardness = 100
    settings.brush_opacity = 100
    window.set_tool(Tool.BRUSH)
    QTest.mouseClick(
        viewport,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        view_point(canvas, 170, 110),
    )
    app.processEvents()
    check(rotated_layer.pixels[97, 172, 3] > 0, "el pincel acierta en la capa rotada")
    check(rotated_layer.pixels[100, 120, 3] == 0, "no pinta en coordenadas locales equivocadas")
    document.history.undo()
    check(rotated_layer.pixels[97, 172, 3] == 0, "deshacer revierte el trazo rotado")

    print("Pincel limitado a la selección")
    layer = fresh_document(window, np.zeros((200, 300, 4), dtype=np.uint8))
    document.set_selection(Selection.from_rect(300, 200, 140, 80, 260, 140))
    settings.brush_size = 30
    settings.foreground = QColor(30, 160, 60, 255)
    window.set_tool(Tool.BRUSH)
    drag(canvas, [(60, 100), (240, 100)])
    check(layer.pixels[100, 60, 3] == 0, "fuera de la selección no se pinta")
    check(layer.pixels[100, 200, 3] > 0, "dentro de la selección sí se pinta")
    check(canvas._selection_overlay.isVisible(), "las hormigas marchando están visibles")

    print("Varita mágica")
    layer = fresh_document(window, two_color_layer())
    document.clear_selection()
    window.set_tool(Tool.SELECT_WAND)
    settings.tolerance = 16
    QTest.mouseClick(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, view_point(canvas, 60, 100))
    app.processEvents()
    selection = document.selection
    check(selection is not None, "la varita crea una selección")
    if selection is not None:
        check(bool(selection.mask[100, 60]) and not bool(selection.mask[100, 240]), "selecciona el área roja conectada")
        check(28000 <= selection.count <= 32000, f"la selección cubre media capa ({selection.count} px)")
    document.invert_selection()
    check(document.selection is not None and not bool(document.selection.mask[100, 60]), "invertir deja fuera el área original")
    check(bool(document.selection.mask[100, 240]), "la inversión incluye la otra mitad")

    print("Bote de pintura")
    document.clear_selection()
    window.set_tool(Tool.BUCKET)
    settings.foreground = QColor(0, 200, 0, 255)
    settings.tolerance = 24
    QTest.mouseClick(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, view_point(canvas, 60, 100))
    app.processEvents()
    check(tuple(int(v) for v in layer.pixels[100, 60, :3]) == (0, 200, 0), "rellena la zona contigua con el color frontal")
    check(tuple(int(v) for v in layer.pixels[100, 250, :3]) == (40, 90, 220), "no invade la zona de otro color")
    document.history.undo()
    check(tuple(int(v) for v in layer.pixels[100, 60, :3]) == (220, 40, 40), "deshacer revierte el relleno")

    print("Degradado lineal")
    layer = fresh_document(window, np.zeros((200, 300, 4), dtype=np.uint8))
    document.clear_selection()
    window.set_tool(Tool.GRADIENT)
    settings.foreground = QColor(255, 255, 255, 255)
    settings.background = QColor(0, 0, 0, 255)
    drag(canvas, [(40, 100), (260, 100)])
    left = layer.pixels[100, 45]
    right = layer.pixels[100, 255]
    check(int(left[0]) > 210 and int(left[3]) == 255, f"extremo frontal claro ({tuple(int(v) for v in left)})")
    check(int(right[0]) < 60 and int(right[3]) == 255, f"extremo de fondo oscuro ({tuple(int(v) for v in right)})")
    check(int(left[0]) > int(layer.pixels[100, 150, 0]), "el degradado es progresivo")

    print("Borrador y Supr")
    layer = fresh_document(window, solid(300, 200, (120, 120, 200, 255)))
    settings.eraser_size = 40
    settings.eraser_hardness = 100
    settings.eraser_opacity = 100
    window.set_tool(Tool.ERASER)
    drag(canvas, [(100, 100), (180, 100)])
    check(layer.pixels[100, 140, 3] == 0, "el borrador deja transparencia real")
    document.history.undo()
    check(layer.pixels[100, 140, 3] == 255, "deshacer restaura lo borrado")

    document.set_selection(Selection.from_rect(300, 200, 120, 60, 200, 140))
    check(window.delete_selection() is None and layer.pixels[100, 160, 3] == 0, "Supr borra el contenido seleccionado")
    document.history.undo()
    check(layer.pixels[100, 160, 3] == 255, "deshacer recupera lo borrado con Supr")
    window.deselect()

    print("Copiar y pegar como capa")
    layer = fresh_document(window, two_color_layer())
    document.set_selection(Selection.from_rect(300, 200, 120, 60, 200, 140))
    window.copy_selection()
    window.paste_selection()
    app.processEvents()
    check(len(document.layers) == 2, "pegar crea una capa nueva")
    pasted = document.active_layer
    check(pasted is not None and pasted.width == 80 and pasted.height == 80, "la capa pegada tiene el tamaño de la selección")
    check(pasted is not None and int(pasted.pixels[10, 10, 3]) > 0, "el contenido copiado conserva píxeles")
    document.history.undo()
    app.processEvents()
    check(len(document.layers) == 1, "deshacer elimina la capa pegada")

    print("Cuentagotas y selector de color")
    layer = fresh_document(window, two_color_layer())
    window.set_tool(Tool.BRUSH)
    settings.foreground = QColor(0, 0, 0, 255)
    QTest.mouseClick(
        viewport,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.AltModifier,
        view_point(canvas, 50, 100),
    )
    app.processEvents()
    sampled = settings.foreground
    check((sampled.red(), sampled.green(), sampled.blue()) == (220, 40, 40), "Alt captura el color bajo el cursor")
    before_swap = (settings.foreground.getRgb(), settings.background.getRgb())
    window.swap_colors()
    check(
        settings.foreground.getRgb() == before_swap[1] and settings.background.getRgb() == before_swap[0],
        "X intercambia color frontal y de fondo",
    )

    print("Barra de opciones dinámica")
    window.set_tool(Tool.BRUSH)
    brush_index = window.options_bar._pages[Tool.BRUSH]
    check(window.options_bar.stack.currentIndex() == brush_index, "la barra de opciones cambia con la herramienta")
    check(window._tool_buttons[Tool.BRUSH].property("checked") is True, "el botón de la herramienta queda marcado")

    print("Historial ilimitado en acciones encadenadas")
    layer = fresh_document(window, np.zeros((200, 300, 4), dtype=np.uint8))
    window.set_tool(Tool.BRUSH)
    settings.brush_size = 10
    for index in range(12):
        drag(canvas, [(40 + index * 15, 40), (40 + index * 15, 160)])
    check(len(document.history) == 12, f"se acumulan 12 pinceladas ({len(document.history)})")
    for _ in range(12):
        document.history.undo()
    check(int(layer.pixels[..., 3].sum()) == 0, "12 deshaceres dejan la capa transparente")
    for _ in range(12):
        document.history.redo()
    check(int(layer.pixels[..., 3].sum()) > 0, "12 rehaceres recuperan los trazos")

    window.close()
    print()
    if failures:
        print(f"{len(failures)} comprobación(es) fallida(s):")
        for message in failures:
            print(f" - {message}")
        return 1
    print("Todas las comprobaciones de la Fase 2 pasaron.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
