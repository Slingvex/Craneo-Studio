"""Pruebas básicas de humo de Craneo Studio (Fase 1).

Se ejecutan sin interfaz visible con la plataforma Qt "offscreen":

    .venv/Scripts/python.exe tests/test_smoke.py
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

from core.document import Document  # noqa: E402
from ui.canvas_view import CanvasView, Tool  # noqa: E402
from ui.layers_panel import LayersPanel  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402

failures: list[str] = []


def check(condition: bool, message: str) -> None:
    if condition:
        print(f"  ok  {message}")
    else:
        failures.append(message)
        print(f"FAIL  {message}")


def make_image(path: Path, size: tuple[int, int], color: tuple[int, int, int, int]) -> None:
    width, height = size
    image = Image.new("RGBA", size, color)
    alpha = np.linspace(255, 40, width, dtype=np.uint8)
    alpha_layer = np.tile(alpha, (height, 1))
    image.putalpha(Image.fromarray(alpha_layer))
    image.save(path)


def main() -> int:
    app = QApplication.instance() or QApplication([])

    print("Ventana principal y lienzo")
    window = MainWindow()
    # Evita el diálogo modal de "cambios sin guardar" al cerrar en las pruebas.
    window.confirm_on_exit = False
    window.show()
    app.processEvents()
    document: Document = window.document
    canvas: CanvasView = window.canvas
    check(document.size == (1280, 720), "lienzo inicial de 1280 x 720")
    check(canvas.zoom > 0.0, f"zoom inicial válido ({canvas.zoom:.3f})")
    check(canvas.scene() is not None and canvas.layer_item(None) is None, "escena creada")

    print("Importación de imágenes como capas")
    tmp = tempfile.TemporaryDirectory()
    first = Path(tmp.name) / "capa_alfa.png"
    second = Path(tmp.name) / "capa_solida.png"
    make_image(first, (400, 300), (220, 60, 60, 255))
    make_image(second, (200, 200), (40, 120, 220, 255))

    layer = document.import_image(first)
    app.processEvents()
    check(len(document.layers) == 1, "la imagen se añadió como capa")
    check(layer.image.mode == "RGBA", "se conserva el canal alfa (RGBA)")
    check(int(layer.alpha_array().min()) < 255, "el degradado alfa se conserva")
    check(document.active_layer is layer, "la capa importada queda activa")
    check(canvas.layer_item(layer) is not None, "el lienzo crea el elemento de la capa")
    check(window.layers_panel.list.count() == 1, "el panel de capas muestra la capa")
    check(window.layers_panel.opacity_slider.isEnabled(), "la opacidad se habilita")

    print("Transformación (mover, rotar, escalar)")
    check(window.canvas._overlay.isVisible(), "aparecen los manejadores de la capa activa")
    document.update_transform(layer, x=640, y=360, rotation=0.0, scale_x=1.0, scale_y=1.0)
    app.processEvents()
    composite = np.asarray(document.composite())
    check(composite.shape[:2] == (720, 1280), "composición del tamaño del lienzo")
    check(int(composite[360, 640, 3]) > 0, "la capa activa se compone en el centro")
    document.update_transform(layer, rotation=30.0, scale_x=0.5, scale_y=0.5)
    app.processEvents()
    check(canvas._overlay.isVisible(), "los manejadores siguen visibles tras rotar")
    document.update_transform(layer, rotation=0.0, scale_x=1.0, scale_y=1.0)

    print("Manejadores con arrastre real del ratón")
    canvas.fit_to_canvas()
    app.processEvents()
    item = canvas.layer_item(layer)
    corner = item.mapToScene(QPointF(400, 300))
    viewport = canvas.viewport()
    press = canvas.mapFromScene(corner)
    release = canvas.mapFromScene(QPointF(corner.x() + 120, corner.y() + 90))
    QTest.mousePress(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, press)
    QTest.mouseMove(viewport, release, 10)
    QTest.mouseRelease(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, release)
    app.processEvents()
    transform = layer.transform
    check(
        abs(transform.scale_x - 1.3) < 0.02 and abs(transform.scale_y - 1.3) < 0.02,
        f"escalado arrastrando la esquina ({transform.scale_x:.3f}, {transform.scale_y:.3f})",
    )
    anchor = canvas.layer_item(layer).mapToScene(QPointF(0, 0))
    check(
        abs(anchor.x() - 440) < 1.5 and abs(anchor.y() - 210) < 1.5,
        "la esquina opuesta queda anclada",
    )

    rotate_handle = canvas._overlay._rotate_point
    check(rotate_handle is not None, "hay manejador de rotación")
    center = QPointF(transform.x, transform.y)
    rotate_press = canvas.mapFromScene(rotate_handle)
    rotate_release = canvas.mapFromScene(QPointF(center.x() + 200, center.y()))
    QTest.mousePress(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, rotate_press)
    QTest.mouseMove(viewport, rotate_release, 10)
    QTest.mouseRelease(
        viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, rotate_release
    )
    app.processEvents()
    delta = ((transform.rotation - 90.0 + 180.0) % 360.0) - 180.0
    check(abs(delta) < 4.0, f"rotación arrastrando el manejador ({transform.rotation:.1f}°)")
    document.update_transform(layer, x=640, y=360, rotation=0.0, scale_x=1.0, scale_y=1.0)

    print("Orden, visibilidad y opacidad")
    top_layer = document.import_image(second)
    app.processEvents()
    check(len(document.layers) == 2, "segunda capa importada")
    check(document.layers[-1] is top_layer, "la nueva capa va arriba")
    check(document.move_layer(top_layer, -1), "se puede bajar una capa")
    check(document.layers[0] is top_layer, "orden actualizado al bajar")
    check(not document.move_layer(top_layer, -1), "no se puede bajar más allá del fondo")
    document.set_layer_visible(top_layer, False)
    app.processEvents()
    check(not top_layer.visible, "visibilidad alternada")
    document.set_layer_visible(top_layer, True)
    document.set_active_layer(layer)
    document.update_transform(layer, scale_x=1.0, scale_y=1.0, x=200, y=150, rotation=0.0)
    document.set_layer_opacity(layer, 0.5)
    app.processEvents()
    alpha_center = int(np.asarray(document.composite())[150, 200, 3])
    # La capa tiene un degradado alfa: la opacidad se aplica sobre su propio alfa.
    expected = int(layer.alpha_array()[150, 200] * 0.5)
    check(
        abs(alpha_center - expected) <= 4,
        f"opacidad 50% aplicada al compuesto ({alpha_center} vs {expected})",
    )
    document.set_layer_opacity(layer, 1.0)

    print("Herramientas de vista")
    canvas.fit_to_canvas()
    base_zoom = canvas.zoom
    canvas.set_zoom(base_zoom * 2.0)
    check(abs(canvas.zoom - base_zoom * 2.0) < 1e-6, "zoom programático")
    canvas.set_zoom(base_zoom)
    canvas.begin_space_pan()
    check(canvas.dragMode() == CanvasView.DragMode.ScrollHandDrag, "paneo con Espacio activo")
    canvas.end_space_pan()
    check(canvas.dragMode() == CanvasView.DragMode.NoDrag, "paneo desactivado al soltar Espacio")
    for tool in (Tool.HAND, Tool.ZOOM, Tool.CROP, Tool.MOVE):
        window.set_tool(tool)
        app.processEvents()
    check(canvas.tool == Tool.MOVE, "cambio de herramientas sin errores")

    print("Recorte de lienzo")
    window.set_tool(Tool.CROP)
    app.processEvents()
    canvas._start_crop(QPointF(40, 40))
    canvas._update_crop(QPointF(640, 400))
    check(canvas.apply_crop(), "recorte aplicado")
    app.processEvents()
    check(document.size == (600, 360), f"lienzo recortado a {document.size}")

    print("Eliminación de capas")
    document.set_active_layer(top_layer)
    document.remove_layer(top_layer)
    app.processEvents()
    check(len(document.layers) == 1, "capa eliminada")
    check(window.layers_panel.list.count() == 1, "panel sincronizado tras eliminar")

    print("Captura de eventos reales del ratón (recorte con arrastre)")
    window.set_tool(Tool.CROP)
    app.processEvents()
    viewport = canvas.viewport()
    QTest.mousePress(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(60, 60))
    QTest.mouseMove(viewport, QPoint(200, 180), 20)
    QTest.mouseRelease(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(200, 180))
    check(canvas.has_pending_crop(), "el arrastre crea un área de recorte pendiente")
    QTest.keyClick(canvas, Qt.Key.Key_Escape)
    check(not canvas.has_pending_crop(), "Escape cancela el recorte")

    window.close()
    tmp.cleanup()

    print()
    if failures:
        print(f"{len(failures)} comprobación(es) fallida(s):")
        for message in failures:
            print(f" - {message}")
        return 1
    print("Todas las comprobaciones pasaron.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
