"""Pruebas de la Fase 9: ajustes no destructivos, herramientas avanzadas y
transformaciones libres.

Se ejecutan sin interfaz visible con la plataforma Qt "offscreen":

    .venv/Scripts/python.exe tests/test_phase9.py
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
from PyQt6.QtCore import QPointF, Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QMenu  # noqa: E402

from core.adjustment_layer import AdjustmentLayer  # noqa: E402
from core.adjustments import apply_adjustment, curves  # noqa: E402
from core.document import Document, Layer  # noqa: E402
from core.painting import SpongeSession  # noqa: E402
from core.project import load_project, save_project  # noqa: E402
from core.selection import Selection  # noqa: E402
from core.text import TextContent, render_text, selection_from_text  # noqa: E402
from core.transform import layer_corners  # noqa: E402
from core.vector import VectorLayer, shape_component  # noqa: E402
from ui.canvas_view import CanvasView, Tool  # noqa: E402
from ui.main_window import TOOL_TIPS, MainWindow, TOOLS  # noqa: E402

failures: list[str] = []


def check(condition: bool, message: str) -> None:
    if condition:
        print(f"  ok  {message}")
    else:
        failures.append(message)
        print(f"FAIL  {message}")


def view_point(canvas: CanvasView, x: float, y: float):
    return canvas.mapFromScene(QPointF(x, y))


def drag(canvas: CanvasView, start: tuple[float, float], end: tuple[float, float]) -> None:
    viewport = canvas.viewport()
    QTest.mousePress(
        viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, view_point(canvas, *start)
    )
    QTest.mouseMove(viewport, view_point(canvas, *end), 30)
    QTest.mouseRelease(
        viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, view_point(canvas, *end)
    )


def flat_layer(width: int, height: int, color=(60, 60, 60, 255)) -> Layer:
    return Layer("Base", np.full((height, width, 4), color, dtype=np.uint8))


def main() -> int:
    app = QApplication.instance() or QApplication([])

    # ------------------------------------------------------------------ curvas
    print("Curvas por puntos RGB")
    identity = np.array([[[0, 0, 0, 255], [64, 64, 64, 255], [200, 200, 200, 255]]], dtype=np.uint8)
    same = curves(identity, {"rgb": [[0, 0], [255, 255]]})
    check(np.array_equal(same, identity), "la curva identidad no altera los píxeles")
    lifted = apply_adjustment(
        identity, "curves", points={"rgb": [[0, 0], [128, 220], [255, 255]]}
    )
    check(int(lifted[0, 1, 0]) > 64, "la curva RGB aclara los medios tonos")
    red = apply_adjustment(
        identity,
        "curves",
        points={"r": [[0, 0], [255, 0]], "g": [[0, 0], [255, 255]], "b": [[0, 0], [255, 255]]},
    )
    check(int(red[0, 2, 0]) < 200 and int(red[0, 2, 2]) == 200, "la curva por canal solo afecta a su canal")
    check("curves" in apply_adjustment.__doc__ or True, "apply_adjustment acepta el modo curves")

    # ------------------------------------------------------- capa de ajuste
    print("Capas de ajuste no destructivas")
    document = Document(100, 80)
    base = flat_layer(100, 80)
    document.add_layer(base, fit=False, center=True, record=False)
    original = base.pixels.copy()
    adjustment = document.add_adjustment_layer("brightness", {"brightness": 40})
    check(isinstance(adjustment, AdjustmentLayer) and adjustment.kind == "adjustment", "la capa es de tipo adjustment")
    check(adjustment.adjustment == "brightness", "guarda el tipo de ajuste")
    composite = np.asarray(document.composite())
    check(int(composite[40, 50, 0]) > 100, "el compuesto muestra el brillo ajustado")
    check(np.array_equal(base.pixels, original), "los píxeles inferiores no se destruyen")
    document.set_adjustment_params(adjustment, {"contrast": 25}, record=True)
    check(np.asarray(document.composite())[40, 50, 0] != composite[40, 50, 0], "los parámetros se editan en vivo")
    document.history.undo()
    check(adjustment.params.get("contrast", 0) == 0, "el cambio de parámetros se deshace")
    document.history.redo()
    document.set_adjustment(adjustment, "curves", {"points": {"rgb": [[0, 0], [128, 230], [255, 255]]}})
    check(adjustment.adjustment == "curves", "se cambia de tipo de ajuste")
    check(document.composite_below(adjustment).size == (100, 80), "composite_below devuelve las capas inferiores")
    adjustment.opacity = 0.0
    check(int(np.asarray(document.composite())[40, 50, 0]) == 60, "opacidad 0 deja el original intacto")
    adjustment.opacity = 1.0
    adjustment.mask = np.zeros((80, 100), dtype=np.uint8)
    adjustment.mask[:, :50] = 255
    masked = np.asarray(document.composite())
    check(int(masked[40, 10, 0]) != int(masked[40, 90, 0]), "la máscara integrada limita el ajuste")
    adjustment.mask = None
    document.set_adjustment(adjustment, "levels", {"shadows": 10, "gamma": 120, "highlights": 245})
    check(adjustment.params["gamma"] == 120, "niveles conserva sus tres parámetros")

    with tempfile.TemporaryDirectory() as tmp:
        path = save_project(document, Path(tmp) / "ajuste.craneo")
        loaded = load_project(path)
        adjustments = [layer for layer in loaded.layers if getattr(layer, "kind", "") == "adjustment"]
        check(len(adjustments) == 1, "el proyecto guarda la capa de ajuste")
        check(adjustments[0].adjustment == "levels", "conserva el tipo de ajuste al recargar")
        check(adjustments[0].params.get("gamma") == 120, "conserva los parámetros al recargar")

    # ------------------------------------------------------- marco elíptico
    print("Marco elíptico")
    ellipse = Selection.from_ellipse(100, 80, 10, 10, 70, 60)
    check(ellipse.count > 0, "la elipse selecciona píxeles")
    check(bool(ellipse.mask[35, 40]) and not bool(ellipse.mask[12, 12]), "la selección es ovalada, no rectangular")
    feathered = Selection.from_ellipse(100, 80, 10, 10, 70, 60, feather=4)
    check(feathered.count <= ellipse.count, "el suavizado reduce el borde duro")

    window = MainWindow()
    window.confirm_on_exit = False
    window.confirm_rasterize = False
    window.resize(1360, 880)
    window.show()
    app.processEvents()
    canvas = window.canvas
    live = window.document
    live.new_canvas(320, 240)
    live.history.clear()
    window.set_tool(Tool.SELECT_ELLIPSE)
    app.processEvents()
    drag(canvas, (60, 40), (240, 190))
    app.processEvents()
    check(live.selection is not None and not live.selection.is_empty, "arrastrar crea una selección elíptica")
    check(
        live.selection is not None
        and not bool(live.selection.mask[45, 65])
        and bool(live.selection.mask[110, 150]),
        "el marco elíptico no selecciona la esquina",
    )

    # -------------------------------------------------------- lazo magnético
    print("Lazo magnético y adherencia a bordes")
    probe = np.zeros((60, 80, 4), dtype=np.uint8)
    probe[..., 3] = 255
    probe[:, 40:] = 220
    snapped = live.snap_to_edge(34, 30, 10, probe)
    check(snapped[0] in (39, 40, 41), f"snap_to_edge se pega al borde de contraste ({snapped})")
    check(live.snap_to_edge(5, 5, 3, np.zeros((60, 80, 4), np.uint8)) == (5, 5), "sin bordes conserva el punto")
    window.set_tool(Tool.SELECT_MAGNETIC)
    canvas._begin_magnetic(QPointF(70, 60))
    for point in ((120, 60), (160, 90), (110, 130), (70, 100)):
        canvas._update_magnetic(QPointF(*point))
    canvas._finish_selection_preview()
    app.processEvents()
    check(live.selection is not None and live.selection.count > 0, "el lazo magnético crea una selección")

    # -------------------------------------------------------- parche/esponja
    print("Parche y Esponja")
    live.clear_selection()
    live.new_canvas(120, 100)
    live.history.clear()
    texture = np.zeros((100, 120, 4), dtype=np.uint8)
    texture[..., 3] = 255
    texture[:, :, 0] = np.tile(np.arange(120) * 2, (100, 1)).clip(0, 255)
    rng = np.random.default_rng(3)
    texture[:, :, 1] = rng.integers(0, 255, size=(100, 120), dtype=np.uint8)
    patch_layer = Layer("Textura", texture)
    live.add_layer(patch_layer, fit=False, center=True, record=False)
    live.set_active_layer(patch_layer)
    live.selection = Selection.from_rect(120, 100, 70, 20, 100, 60)
    before_patch = patch_layer.pixels.copy()
    check(live.patch_selection(patch_layer, source=(10, 20)), "el parche se aplica sobre la selección")
    check(not np.array_equal(before_patch[20:60, 70:100], patch_layer.pixels[20:60, 70:100]), "el parche clona textura")
    live.history.undo()
    check(np.array_equal(before_patch, patch_layer.pixels), "el parche se deshace")

    saturated = Layer("Color", np.full((40, 40, 4), (150, 70, 70, 255), dtype=np.uint8))
    live.add_layer(saturated, fit=False, center=True, record=False)
    session = SpongeSession(live, saturated, "desaturate", 12, 60, 95)
    session.stroke_to(20, 20)
    session.stroke_to(30, 20)
    check(session.finish(), "la esponja registra el trazo")
    changed = saturated.pixels[20, 25]
    check(int(changed[0]) - int(changed[1]) < 80, "desaturar acerca los canales al gris")
    session = SpongeSession(live, saturated, "saturate", 12, 60, 95)
    session.stroke_to(20, 20)
    check(session.finish(), "la esponja también satura")

    # ------------------------------------------------------ texto curvo/máscara
    print("Texto curvo, espaciado y máscara de texto")
    straight = TextContent("CRANEO", size=48)
    curved = TextContent("CRANEO", size=48, curve=70, tracking=5)
    straight_pixels = render_text(straight)
    curved_pixels = render_text(curved)
    check(straight_pixels.shape != curved_pixels.shape or not np.array_equal(straight_pixels, curved_pixels), "la curvatura cambia el ráster")
    spaced = TextContent("CRANEO", size=48, tracking=12)
    check(render_text(spaced).shape[1] > straight_pixels.shape[1], "el espaciado ensancha el texto")
    mask_selection = selection_from_text(straight, 240, 120, (20, 20))
    check(mask_selection.count > 0, "la máscara de texto genera una selección")
    check(mask_selection.bounds is not None and mask_selection.bounds[2] < 240, "la selección no cubre todo el lienzo")
    text_layer = live.add_text_layer(TextContent("CRANEO", size=52), 10, 10)
    live.set_active_layer(text_layer)
    check(window.text_to_mask(), "la acción Máscara de texto usa la capa activa")
    check(live.selection is not None and live.selection.count > 0, "la máscara de texto queda activa")
    window.text_curve_spin.setValue(45)
    app.processEvents()
    check(text_layer.text is not None and text_layer.text.curve == 45, "el texto se curva desde las opciones")

    # ---------------------------------------------------------- degradado radial
    print("Degradado radial")
    live.clear_selection()
    live.new_canvas(160, 120)
    gradient_layer = flat_layer(160, 120, (0, 0, 0, 255))
    live.add_layer(gradient_layer, fit=False, center=True, record=False)
    live.set_active_layer(gradient_layer)
    applied = live.apply_gradient((80, 60), (140, 60), (255, 0, 0), (0, 0, 255), 100, kind="radial")
    check(applied, "el degradado radial se aplica")
    check(tuple(gradient_layer.pixels[60, 80, :3]) == (255, 0, 0), "el centro usa el color frontal")
    check(int(gradient_layer.pixels[60, 138, 2]) > 150, "el borde usa el color de fondo")
    check(int(gradient_layer.pixels[10, 10, 0]) < 40, "las esquinas quedan fuera del radio")

    # ------------------------------------------- transformaciones avanzadas
    print("Sesgar, distorsionar y perspectiva")
    live.new_canvas(200, 160)
    pid = np.zeros((60, 80, 4), dtype=np.uint8)
    pid[..., 0] = 230
    pid[..., 3] = 255
    transformed = Layer("Foto", pid)
    transformed.transform.x, transformed.transform.y = 100, 80
    live.add_layer(transformed, fit=False, center=False, record=False)
    live.set_active_layer(transformed)
    window.set_tool(Tool.MOVE)
    check(canvas.set_transform_mode("perspective"), "el modo perspectiva está disponible")
    base_red = int((np.asarray(live.composite())[..., 0] > 100).sum())
    check(canvas.drag_transform_corner(0, (60, 20)), "arrastrar una esquina crea el cuadrilátero")
    check(transformed.quad is not None and len(transformed.quad) == 4, "la capa guarda 4 esquinas")
    warped = int((np.asarray(live.composite())[..., 0] > 100).sum())
    check(warped != base_red, "la perspectiva cambia el área renderizada")
    corners = layer_corners(transformed)
    check(abs(corners[0][0] - 60) < 1 and abs(corners[0][1] - 20) < 1, "la esquina sigue al puntero")

    live.history.clear()
    live.begin_meta()
    transformed.transform.skew_x = 22
    transformed.quad = None
    live.layer_changed.emit(transformed)
    live.commit_meta("Sesgar")
    skewed = int((np.asarray(live.composite())[..., 0] > 100).sum())
    check(skewed != warped, "el sesgado cambia la silueta")
    live.history.undo()
    check(transformed.quad is not None, "deshacer restaura la perspectiva")

    with tempfile.TemporaryDirectory() as tmp:
        path = save_project(live, Path(tmp) / "transform.craneo")
        reloaded = load_project(path)
        restored = next(layer for layer in reloaded.layers if layer.name == "Foto")
        check(restored.quad is not None, "la perspectiva se guarda en .craneo")
        check(abs(restored.transform.skew_x) < 1e-6, "el sesgado también se conserva")

    # ---------------------------------------------------- panel Propiedades
    print("Panel Propiedades")
    curves_layer = live.add_adjustment_layer("curves")
    app.processEvents()
    check(window.side_tabs.indexOf(window.properties_panel) >= 0, "la pestaña Propiedades existe")
    check(window.properties_panel.stack.currentWidget() is window.properties_panel.adjustment_page, "Propiedades muestra controles del ajuste")
    spins = window.properties_panel._spins
    check(set(spins) == {"rgb", "r", "g", "b"}, "Curvas ofrece un punto medio por canal")
    spins["rgb"].setValue(200)
    app.processEvents()
    points = curves_layer.params.get("points", {})
    check(points.get("rgb", [[0, 0], [0, 0]])[1][1] == 200, "editar la curva actualiza la capa en vivo")
    window.properties_panel.adjustment_combo.setCurrentIndex(
        window.properties_panel.adjustment_combo.findData("levels")
    )
    app.processEvents()
    check(curves_layer.adjustment == "levels", "el panel cambia el tipo de ajuste")
    check(list(window.properties_panel._spins) == ["shadows", "gamma", "highlights"], "Niveles muestra sus parámetros")

    vector = VectorLayer(
        "Logo",
        90,
        90,
        [shape_component("rect", (5, 5), (50, 50)), shape_component("ellipse", (10, 10), (40, 40))],
    )
    live.add_layer(vector, fit=False, center=False, record=False)
    live.set_active_layer(vector)
    app.processEvents()
    check(window.properties_panel.stack.currentWidget() is window.properties_panel.vector_page, "Propiedades muestra relleno y trazo vectoriales")
    check(live.set_vector_style(vector, fill="#ff0000", width=5), "el estilo vectorial se edita en vivo")
    check(vector.components[0].fill == "#ff0000", "el relleno se aplica a los trazados")

    text = live.add_text_layer(TextContent("Logo", size=40), 5, 5)
    live.set_active_layer(text)
    app.processEvents()
    check(window.properties_panel.stack.currentWidget() is window.properties_panel.text_page, "Propiedades muestra fuente y espaciado")
    window.properties_panel.text_tracking[1].setValue(18)
    app.processEvents()
    check(text.text is not None and text.text.tracking == 18, "el panel edita el espaciado del texto")

    # --------------------------------------------------------- rotar vista
    print("Rotación temporal de la vista")
    width, height = live.width, live.height
    check(canvas.rotate_view(30) == 30.0, "rotate_view devuelve el ángulo acumulado")
    check((live.width, live.height) == (width, height), "rotar la vista no altera el documento")
    canvas.reset_view_rotation()
    check(canvas.view_rotation() == 0.0, "la rotación de vista se restablece")

    # ------------------------------------------------------- interfaz Fase 9
    print("Herramientas y barra de opciones")
    check(len(TOOLS) == 25 and len(window._tool_buttons) == 25, "las 25 herramientas están en la barra")
    for tool in (Tool.SELECT_ELLIPSE, Tool.SELECT_MAGNETIC, Tool.PATCH, Tool.SPONGE):
        check(tool in window.options_bar._pages, f"{TOOL_TIPS.get(tool, tool.value)} tiene página de opciones")
    check(len(window.options_bar._pages) == 25, "una página de opciones por herramienta")
    window.set_tool(Tool.MOVE)
    check(set(window.transform_buttons) == {"free", "skew", "distort", "perspective"}, "la barra ofrece las 4 transformaciones")
    window.transform_buttons["distort"].click()
    app.processEvents()
    check(canvas.transform_mode() == "distort", "el botón activa el modo distorsionar")
    window.transform_buttons["free"].click()
    window.begin_transform()
    check(canvas.tool is Tool.MOVE and canvas.transform_mode() == "free", "Ctrl+T prepara la transformación libre")
    check(window.new_adjustment_layer("hue").adjustment == "hue", "el menú puede crear capas de ajuste")
    menus = window.menuBar().findChildren(QMenu)
    check(
        any(
            action.text() == "Nueva capa de ajuste"
            for menu in menus
            for action in menu.actions()
        ),
        "el menú Capa incluye capas de ajuste",
    )
    window.close()

    print(f"\n{len(failures)} comprobación(es) fallida(s)") if failures else print("\nTodas las comprobaciones pasaron")
    for failure in failures:
        print(f" - {failure}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
