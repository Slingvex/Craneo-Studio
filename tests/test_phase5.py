"""Pruebas de la Fase 5 de Craneo Studio (Edición Pro).

Cubre máscaras de capa, tampón de clonar, sobreexponer/subexponer,
desenfocar/enfocar, lazo poligonal, los nuevos estilos fx, niveles y filtros,
el tutorial interactivo y el aviso de cambios sin guardar.

    .venv/Scripts/python.exe tests/test_phase5.py
"""

from __future__ import annotations

import os
import sys
import tempfile
import zipfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PyQt6.QtCore import QPointF, Qt  # noqa: E402
from PyQt6.QtGui import QColor  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from core.adjustments import ADJUST_LABELS, apply_adjustment  # noqa: E402
from core.document import Document, Layer  # noqa: E402
from core.effects import (  # noqa: E402
    BevelEffect,
    ColorOverlayEffect,
    GradientOverlayEffect,
    InnerGlowEffect,
    LayerEffects,
    render_layer_effects,
)
from core.painting import (  # noqa: E402
    CloneStampSession,
    MaskStrokeSession,
    ToneStrokeSession,
)
from core.project import load_project, save_project  # noqa: E402
from ui.adjust_dialog import AdjustDialog  # noqa: E402
from ui.canvas_view import CanvasView, Tool  # noqa: E402
from ui.effects_dialog import EffectsDialog  # noqa: E402
from ui.guide_dialog import GUIDE_SECTIONS, GuideDialog  # noqa: E402
from ui.main_window import MainWindow, UnsavedChangesDialog  # noqa: E402
from ui.tutorial_dialog import TUTORIAL_STEPS, TutorialDialog  # noqa: E402

failures: list[str] = []


def check(condition: bool, message: str) -> None:
    if condition:
        print(f"  ok  {message}")
    else:
        failures.append(message)
        print(f"FAIL  {message}")


def view_point(canvas: CanvasView, x: float, y: float):
    return canvas.mapFromScene(QPointF(x, y))


def drag(
    canvas: CanvasView,
    points: list[tuple[float, float]],
    modifiers=Qt.KeyboardModifier.NoModifier,
) -> None:
    viewport = canvas.viewport()
    QTest.mousePress(viewport, Qt.MouseButton.LeftButton, modifiers, view_point(canvas, *points[0]))
    for point in points[1:]:
        QTest.mouseMove(viewport, view_point(canvas, *point), 20)
    QTest.mouseRelease(
        viewport, Qt.MouseButton.LeftButton, modifiers, view_point(canvas, *points[-1])
    )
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


def doc_point(layer: Layer, canvas: CanvasView, x: float, y: float) -> tuple[float, float]:
    """Convierte coordenadas locales de la capa a coordenadas de documento."""
    transform = layer.transform
    return (
        x + transform.x - layer.width / 2.0,
        y + transform.y - layer.height / 2.0,
    )


def main() -> int:
    app = QApplication.instance() or QApplication([])
    tmp = tempfile.TemporaryDirectory()
    tmp_dir = Path(tmp.name)
    os.environ["APPDATA"] = str(tmp_dir / "appdata")
    os.environ["XDG_CONFIG_HOME"] = str(tmp_dir / "appdata")

    window = MainWindow()
    window.confirm_on_exit = False
    window.resize(1240, 860)
    window.show()
    app.processEvents()
    document: Document = window.document
    canvas: CanvasView = window.canvas
    settings = canvas.settings
    viewport = canvas.viewport()

    # =================================================================== máscaras
    print("Máscaras de capa no destructivas")
    fresh_document(window, 300, 240)
    base = solid(200, 160, (200, 60, 60, 255))
    layer = document.add_layer(Layer("Sujeto", base), fit=False, center=True)
    document.history.clear()
    app.processEvents()

    window.layers_panel.mask_button.click()
    app.processEvents()
    check(layer.mask is not None, "el botón Añadir Máscara crea la máscara")
    check(layer.mask is not None and int(layer.mask.min()) == 255, "la máscara nace toda blanca")
    check(layer.editing_mask, "al crearla se empieza editando la máscara")
    check(document.history.undo_label == "Añadir máscara", "añadir máscara es deshacible")

    composite = np.asarray(document.composite())
    local = doc_point(layer, canvas, 100, 80)
    check(int(composite[int(local[1]), int(local[0]), 3]) == 255, "una máscara blanca no oculta nada")

    window.set_tool(Tool.BRUSH)
    settings.brush_size = 46
    settings.brush_hardness = 100
    settings.foreground = QColor(0, 0, 0, 255)
    drag(canvas, [local])
    app.processEvents()

    check(int(layer.mask[80, 100]) == 0, "pintar negro en la máscara deja la máscara en 0")
    check(np.array_equal(layer.pixels, base), "la máscara no borra los píxeles originales")
    composite = np.asarray(document.composite())
    check(int(composite[int(local[1]), int(local[0]), 3]) == 0, "el negro oculta esa zona de la capa")
    check(document.history.undo_label == "Pintar máscara", "pintar la máscara se registra")
    row = window.layers_panel._row_for(layer)
    check(row is not None and not row.mask_thumb.isHidden(), "el panel muestra la miniatura de la máscara")

    document.history.undo()
    app.processEvents()
    check(int(layer.mask.min()) == 255, "deshacer recupera la máscara blanca")
    document.history.redo()
    app.processEvents()
    check(int(layer.mask.min()) == 0, "rehacer vuelve a ocultar")

    settings.foreground = QColor(255, 255, 255, 255)
    drag(canvas, [local])
    app.processEvents()
    composite = np.asarray(document.composite())
    check(int(composite[int(local[1]), int(local[0]), 3]) == 255, "el blanco vuelve a revelar lo oculto")

    settings.foreground = QColor(128, 128, 128, 255)
    drag(canvas, [local])
    app.processEvents()
    composite = np.asarray(document.composite())
    alpha = int(composite[int(local[1]), int(local[0]), 3])
    check(100 <= alpha <= 160, f"el gris deja semitransparencia (alfa {alpha})")

    document.history.undo()
    app.processEvents()

    document.toggle_mask_edit(layer)
    check(not layer.editing_mask, "la miniatura alterna entre editar imagen y máscara")
    mask_snapshot = layer.mask.copy()
    settings.foreground = QColor(0, 0, 0, 255)
    drag(canvas, [(local[0] + 20, local[1] + 20)])
    app.processEvents()
    check(
        np.array_equal(layer.mask, mask_snapshot),
        "editando la imagen, el trazo no toca la máscara",
    )

    direct_mask = np.array(layer.mask, copy=True)
    session = MaskStrokeSession(document, layer, 12.0, 100, 100, 0)
    session.stroke_to(20.0, 20.0)
    session.finish()
    app.processEvents()
    check(int(layer.mask[20, 20]) == 0, "MaskStrokeSession pinta negro en la máscara")
    document.history.undo()
    app.processEvents()
    check(np.array_equal(layer.mask, direct_mask), "deshacer revierte el trazo de máscara")

    mask_before_invert = layer.mask.copy()
    document.invert_layer_mask(layer)
    app.processEvents()
    check(
        np.array_equal(layer.mask, 255 - mask_before_invert),
        "invertir la máscara la complementa",
    )
    inverted = np.asarray(document.composite())
    check(int(inverted[45, 55, 3]) == 0, "lo que estaba revelado queda oculto al invertir")
    expected_alpha = 255 - int(mask_before_invert.min())
    check(
        abs(int(inverted[..., 3].max()) - expected_alpha) <= 2,
        f"la cobertura se invierte (alfa máx {int(inverted[..., 3].max())} ~ {expected_alpha})",
    )
    document.history.undo()
    app.processEvents()

    duplicated = document.duplicate_layer(layer)
    check(
        duplicated is not None
        and duplicated.mask is not None
        and np.array_equal(duplicated.mask, layer.mask),
        "duplicar una capa copia también su máscara",
    )
    document.history.undo()
    app.processEvents()

    project_path = tmp_dir / "con-mascara.craneo"
    document.set_active_layer(layer)
    check(save_project(document, project_path).is_file(), "el proyecto con máscara se guarda")
    with zipfile.ZipFile(project_path) as archive:
        names = archive.namelist()
        project_json = archive.read("project.json").decode("utf-8")
    index = document.layer_index(layer)
    check(f"masks/{index}.png" in names, "el .craneo incluye el PNG de la máscara")
    check('"mask"' in project_json, "project.json referencia la máscara")

    loaded = load_project(project_path)
    loaded_layer = loaded.layers[index]
    check(
        loaded_layer.mask is not None and np.array_equal(loaded_layer.mask, layer.mask),
        "abrir el .craneo recupera la máscara exacta",
    )
    difference = np.abs(
        np.asarray(document.composite(), dtype=np.int16)
        - np.asarray(_loaded_composite(loaded), dtype=np.int16)
    ).max()
    check(difference <= 2, f"el compuesto con máscara coincide (dif. {int(difference)})")

    window.remove_layer_mask()
    app.processEvents()
    check(layer.mask is None, "Quitar máscara la elimina")
    check(
        int(np.asarray(document.composite())[45, 55, 3]) == 255,
        "sin máscara la capa vuelve a verse entera",
    )

    # =================================================================== clonar
    print("Tampón de clonar (S)")
    fresh_document(window, 400, 300)
    photo = solid(200, 200, (60, 90, 140, 255))
    photo[10:40, 10:40] = (240, 40, 40, 255)
    clone_layer = document.add_layer(Layer("Foto", photo), fit=False, center=True)
    document.history.clear()
    app.processEvents()
    check(Tool.CLONE in window._tool_buttons, "el botón del tampón está en la barra izquierda")

    window.set_tool(Tool.CLONE)
    check(canvas.tool == Tool.CLONE, "la herramienta Tampón se activa")
    check(
        window.options_bar.stack.currentIndex() == window.options_bar._pages[Tool.CLONE],
        "la barra de opciones muestra tamaño, dureza y opacidad del tampón",
    )
    origin = doc_point(clone_layer, canvas, 25, 25)
    target = doc_point(clone_layer, canvas, 140, 140)
    QTest.mouseClick(
        viewport,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.AltModifier,
        view_point(canvas, *origin),
    )
    app.processEvents()
    check(canvas.clone_source() is not None, "Alt + clic define el punto de origen")

    drag(canvas, [target, (target[0] + 6, target[1] + 6)])
    app.processEvents()
    local_target = (140, 140)
    copied = clone_layer.pixels[local_target[1], local_target[0]]
    check(int(copied[0]) > 180 and int(copied[1]) < 100, "el tampón copia los píxeles del origen")
    check(document.history.undo_label == "Tampón de clonar", "el clonado se registra en el historial")
    document.history.undo()
    app.processEvents()
    restored = clone_layer.pixels[local_target[1], local_target[0]]
    check(int(restored[0]) < 120, "deshacer revierte el clonado")

    direct = CloneStampSession(
        document, clone_layer, 14.0, 100, 100, offset=(-115.0, -115.0)
    )
    direct.stroke_to(150.0, 150.0)
    direct.finish()
    check(int(clone_layer.pixels[150, 150, 0]) > 150, "CloneStampSession respeta el desplazamiento relativo")

    # ========================================================== sobreexponer
    print("Sobreexponer / Subexponer (O) y Desenfocar / Enfocar (R)")
    fresh_document(window, 320, 240)
    tone_pixels = solid(160, 160, (110, 110, 110, 255))
    tone_layer = document.add_layer(Layer("Tonos", tone_pixels), fit=False, center=True)
    document.history.clear()
    app.processEvents()

    window.set_tool(Tool.DODGE)
    settings.tone_mode = "dodge"
    settings.tone_size = 60
    settings.tone_amount = 60
    center = doc_point(tone_layer, canvas, 80, 80)
    drag(canvas, [center, (center[0] + 4, center[1] + 4)])
    app.processEvents()
    lightened = int(tone_layer.pixels[80, 80, 0])
    check(lightened > 130, f"sobreexponer aclara la zona pintada ({lightened})")
    check(document.history.undo_label == "Sobreexponer", "el aclarado se registra con su nombre")
    document.history.undo()
    app.processEvents()

    window.set_tool(Tool.DODGE)
    window.tone_mode_combo.setCurrentIndex(window.tone_mode_combo.findData("burn"))
    app.processEvents()
    check(settings.tone_mode == "burn", "el selector cambia a Subexponer")
    drag(canvas, [center, (center[0] + 4, center[1] + 4)])
    app.processEvents()
    darkened = int(tone_layer.pixels[80, 80, 0])
    check(darkened < 95, f"subexponer oscurece la zona pintada ({darkened})")
    check(document.history.undo_label == "Subexponer", "el oscurecido se registra con su nombre")
    document.history.undo()
    app.processEvents()

    sharp_base = solid(120, 120, (120, 120, 120, 255))
    sharp_base[::4, :, :3] = 220
    sharp_layer = document.add_layer(Layer("Detalle", sharp_base), fit=False, center=True)
    document.history.clear()
    app.processEvents()

    window.set_tool(Tool.BLUR)
    settings.soften_mode = "blur"
    settings.soften_size = 40
    settings.soften_strength = 100
    center = doc_point(sharp_layer, canvas, 60, 60)
    drag(canvas, [center, (center[0] + 8, center[1] + 8)])
    app.processEvents()
    softened = float(sharp_layer.pixels[..., 0].std())
    check(softened < float(sharp_base[..., 0].std()), "el pincel de desenfoque suaviza el detalle")
    check(document.history.undo_label == "Desenfocar", "el desenfoque local se registra")

    document.history.undo()
    app.processEvents()
    window.set_tool(Tool.BLUR)
    window.soften_mode_combo.setCurrentIndex(window.soften_mode_combo.findData("sharpen"))
    settings.soften_strength = 100
    app.processEvents()
    check(settings.soften_mode == "sharpen", "el selector cambia a Enfocar")
    drag(canvas, [center, (center[0] + 8, center[1] + 8)])
    app.processEvents()
    check(document.history.undo_label == "Enfocar", "el enfoque local se registra")

    # ============================================================ lazo poligonal
    print("Lazo poligonal (Shift + L)")
    fresh_document(window, 360, 260)
    document.add_layer(Layer("Fondo", solid(360, 260, (230, 230, 230, 255))), fit=False, center=True)
    document.clear_selection()
    window.activateWindow()
    window.set_tool(Tool.MOVE)
    QTest.qWait(120)
    app.processEvents()
    QTest.keyClick(window, Qt.Key.Key_L, Qt.KeyboardModifier.ShiftModifier)
    app.processEvents()
    check(canvas.tool == Tool.SELECT_POLYGON, "Shift+L activa el lazo poligonal")

    for point in ((60, 60), (280, 70), (250, 210), (90, 190)):
        QTest.mouseClick(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, view_point(canvas, *point))
        app.processEvents()
    check(len(canvas.polygon_points()) == 4, "cada clic añade un vértice")
    check(canvas.has_pending_polygon(), "el polígono queda abierto hasta cerrarlo")
    QTest.keyClick(canvas, Qt.Key.Key_Return)
    app.processEvents()

    selection = document.selection
    check(selection is not None and not selection.is_empty, "Enter cierra el polígono como selección")
    polygon_mask = selection.mask if selection is not None else np.zeros((1, 1), dtype=bool)
    check(bool(polygon_mask[120, 170]), "el interior del polígono queda seleccionado")
    check(not bool(polygon_mask[15, 340]), "la esquina exterior no se selecciona")
    count = int(polygon_mask.sum())
    check(90 * 130 < count < 230 * 160, f"la máscara sigue el polígono dibujado ({count} px)")
    check(not canvas.has_pending_polygon(), "al cerrar se retira la guía del polígono")

    # ================================================================= fx nuevos
    print("Estilos fx profesionales")
    inner = np.zeros((80, 80, 4), dtype=np.uint8)
    inner[..., :3] = 90
    inner[..., 3] = 255
    effects = LayerEffects(inner_glow=InnerGlowEffect(True, "#ffe9a8", 14, 100))
    rendered = render_layer_effects(inner, effects)
    pad = effects.padding()
    check(
        int(rendered[pad + 2, pad + 2, 0]) > int(rendered[pad + 40, pad + 40, 0]) + 8,
        "el resplandor interior ilumina el borde hacia dentro",
    )
    check(int(rendered[pad + 40, pad + 40, 3]) == 255, "el resplandor interior no altera el centro")

    color_effects = LayerEffects(color_overlay=ColorOverlayEffect(True, "#ff0000", 100))
    tinted = render_layer_effects(inner, color_effects)
    check(
        tuple(int(value) for value in tinted[40, 40, :3]) == (255, 0, 0),
        "la superposición de color tiñe la silueta",
    )
    check(int(tinted[40, 40, 3]) == 255, "la superposición conserva el alfa")

    gradient_effects = LayerEffects(
        gradient_overlay=GradientOverlayEffect(True, "#000000", "#ffffff", 0, 100)
    )
    gradient = render_layer_effects(inner, gradient_effects)
    check(
        int(gradient[40, 3, 0]) < int(gradient[40, 76, 0]) - 60,
        "la superposición de degradado recorre el ángulo elegido",
    )

    bevel_effects = LayerEffects(bevel=BevelEffect(True, 8, 2, 90))
    beveled = render_layer_effects(inner, bevel_effects)
    check(
        int(beveled[3, 3, 0]) > int(beveled[40, 40, 0]),
        "el bisel ilumina el borde superior izquierdo",
    )
    check(
        int(beveled[76, 76, 0]) < int(beveled[40, 40, 0]) + 2,
        "el bisel oscurece el borde inferior derecho",
    )

    fresh_document(window, 240, 180)
    fx_layer = document.add_layer(Layer("Logo", solid(120, 90, (220, 220, 220, 255))), fit=False, center=True)
    document.history.clear()
    app.processEvents()

    dialog = EffectsDialog(document, fx_layer, window)
    check(dialog.preview.pixmap() is not None, "el diálogo fx sigue mostrando vista previa")
    for attribute in (
        "inner_glow_check",
        "color_overlay_check",
        "gradient_check",
        "bevel_check",
    ):
        check(hasattr(dialog, attribute), f"el diálogo fx incluye {attribute}")
    dialog.color_overlay_check.setChecked(True)
    app.processEvents()
    check(
        fx_layer.effects.color_overlay.enabled,
        "marcar la superposición de color la previsualiza en vivo",
    )
    dialog.inner_glow_check.setChecked(True)
    dialog.bevel_check.setChecked(True)
    app.processEvents()
    check(
        fx_layer.effects.inner_glow.enabled and fx_layer.effects.bevel.enabled,
        "el resplandor interior y el bisel se activan desde el diálogo",
    )
    dialog.accept()
    app.processEvents()
    check(document.history.undo_label == "Estilos de capa", "aceptar registra los estilos nuevos")
    check(
        {"Superposición de color", "Resplandor interior", "Bisel y relieve"}.issubset(
            set(fx_layer.effects.labels())
        ),
        "las etiquetas de los estilos nuevos están disponibles",
    )
    document.history.undo()
    app.processEvents()
    check(fx_layer.effects.is_empty, "deshacer quita todos los estilos nuevos")

    cancel_dialog = EffectsDialog(document, fx_layer, window)
    cancel_dialog.bevel_check.setChecked(True)
    app.processEvents()
    cancel_dialog.reject()
    app.processEvents()
    check(fx_layer.effects.is_empty, "cancelar restaura los estilos anteriores")

    fx_project = tmp_dir / "fx-pro.craneo"
    document.set_layer_effects(
        fx_layer,
        LayerEffects(
            inner_glow=InnerGlowEffect(True, "#22ff88", 9, 55),
            color_overlay=ColorOverlayEffect(True, "#123456", 70),
            gradient_overlay=GradientOverlayEffect(True, "#ff0000", "#0000ff", 45, 60),
            bevel=BevelEffect(True, 11, 5, 65),
        ),
    )
    save_project(document, fx_project)
    fx_loaded = load_project(fx_project)
    loaded_effects = fx_loaded.layers[0].effects
    check(loaded_effects.inner_glow.enabled and loaded_effects.inner_glow.size == 9, "se guarda el resplandor interior")
    check(loaded_effects.color_overlay.color == "#123456", "se guarda la superposición de color")
    check(
        loaded_effects.gradient_overlay.angle == 45
        and loaded_effects.gradient_overlay.color_b == "#0000ff",
        "se guarda la superposición de degradado",
    )
    check(loaded_effects.bevel.depth == 11, "se guarda el bisel y relieve")

    # ==================================================== niveles y filtros
    print("Niveles, desenfoque de movimiento, enfocar y pixelar")
    dark = solid(20, 20, (0, 0, 0, 255))
    lifted = apply_adjustment(dark, "levels", shadows=60, gamma=100, highlights=255)
    check(int(lifted[0, 0, 0]) == 0, "las sombras de Niveles mantienen el negro puro")

    mid = solid(20, 20, (128, 128, 128, 255))
    gamma_up = apply_adjustment(mid, "levels", shadows=0, gamma=200, highlights=255)
    check(int(gamma_up[0, 0, 0]) > 128, "gamma por encima de 100 aclara los medios tonos")
    white_point = apply_adjustment(mid, "levels", shadows=0, gamma=100, highlights=180)
    check(int(white_point[0, 0, 0]) > 128, "bajar las luces aclara la imagen")

    edge = solid(80, 40, (0, 0, 0, 255))
    edge[:, 40:] = (255, 255, 255, 255)
    before_edge = int(np.abs(np.diff(edge[..., 0].astype(np.int16), axis=1)).max())
    motion = apply_adjustment(edge, "motion", angle=0, distance=14)
    after_edge = int(np.abs(np.diff(motion[..., 0].astype(np.int16), axis=1)).max())
    check(
        after_edge < before_edge * 0.5,
        f"el desenfoque de movimiento suaviza el borde ({before_edge} -> {after_edge})",
    )
    check(int(motion[20, 45, 0]) > 40, "el desenfoque de movimiento mezcla los dos lados")
    vertical = apply_adjustment(edge, "motion", angle=90, distance=10)
    check(int(vertical[20, 40, 0]) == int(edge[20, 40, 0]), "un ángulo vertical no mezcla el borde vertical")

    soft = apply_adjustment(edge, "blur", radius=1)
    sharpened = apply_adjustment(soft, "sharpen", amount=150)
    check(
        float(np.abs(np.diff(sharpened[..., 0].astype(np.int16), axis=1)).sum()) > 0,
        "enfocar recupera contraste en el borde",
    )
    check(int(sharpened[..., 3].min()) == 255, "enfocar conserva el canal alfa")

    blocks = solid(64, 64, (0, 0, 0, 255))
    blocks[:, :32] = (255, 255, 255, 255)
    pixelated = apply_adjustment(blocks, "mosaic", block=16)
    block_values = pixelated[0:16, 0:16, 0]
    check(int(block_values.min()) == int(block_values.max()), "el mosaico iguala cada bloque")
    check(
        int(pixelated[8, 8, 0]) != int(pixelated[8, 56, 0]),
        "el mosaico respeta las zonas de distinto color",
    )
    check(int(pixelated[..., 3].min()) == 255, "el mosaico conserva el alfa")

    check(
        {"levels", "motion", "sharpen", "mosaic"}.issubset(set(ADJUST_LABELS)),
        "los cuatro ajustes nuevos están registrados",
    )

    # --------------------------------------------- diálogo de niveles en vivo
    print("Diálogo de Niveles con histograma")
    fresh_document(window, 200, 150)
    tones = solid(100, 100, (90, 90, 90, 255))
    tones[::3, :, :3] = 200
    levels_layer = document.add_layer(Layer("Niveles", tones), fit=False, center=True)
    document.history.clear()
    app.processEvents()

    levels_dialog = AdjustDialog(document, levels_layer, "levels", window)
    check(set(levels_dialog.sliders) == {"shadows", "gamma", "highlights"}, "Niveles ofrece sombras, medios tonos y luces")
    check(not levels_dialog.histogram.isHidden(), "el diálogo de Niveles muestra el histograma")
    check(levels_dialog.histogram.pixmap() is not None, "el histograma se dibuja")
    mean_before = float(levels_layer.pixels[..., 0].mean())
    levels_dialog.sliders["gamma"].setValue(220)
    app.processEvents()
    check(float(levels_layer.pixels[..., 0].mean()) > mean_before, "el gamma actualiza la capa en vivo")
    levels_dialog.accept()
    app.processEvents()
    check(document.history.undo_label == "Niveles", "aceptar registra el ajuste Niveles")
    document.history.undo()
    app.processEvents()

    levels_dialog.reject()
    motion_dialog = AdjustDialog(document, levels_layer, "motion", window)
    check(set(motion_dialog.sliders) == {"angle", "distance"}, "el desenfoque de movimiento ofrece ángulo y distancia")
    motion_dialog.reject()
    mosaic_dialog = AdjustDialog(document, levels_layer, "mosaic", window)
    check(set(mosaic_dialog.sliders) == {"block"}, "pixelar ofrece el tamaño de bloque")
    mosaic_dialog.reject()
    app.processEvents()

    image_menu = window.menuBar().actions()[3].menu()
    image_labels = [action.text() for action in image_menu.actions()]
    for label in ("Niveles", "Desenfoque de movimiento", "Enfocar", "Pixelar (mosaico)"):
        check(any(item.startswith(label) for item in image_labels), f"el menú Imagen incluye {label}")

    # ============================================================== tutorial
    print("Tutorial interactivo")
    check(len(TUTORIAL_STEPS) == 4, "el tutorial tiene cuatro pasos")
    tutorial = TutorialDialog(window)
    check(tutorial.card_buttons[0].text().startswith("1."), "el tutorial lista los pasos")
    tutorial.set_step(1)
    check("Recortar" in tutorial.step_title.text(), "se puede saltar a un paso concreto")
    tutorial.set_step(0)
    practice = tutorial.practice
    start = QPointF(practice.square)
    QTest.mousePress(practice, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start.toPoint())
    QTest.mouseMove(practice, (start + QPointF(46, 30)).toPoint(), 20)
    QTest.mouseRelease(
        practice, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, (start + QPointF(46, 30)).toPoint()
    )
    app.processEvents()
    check(practice.is_done(), "arrastrar el cuadrado completa el paso 1")
    check(tutorial.completed[0], "el tutorial marca el paso como completado")

    tutorial.set_step(1)
    QTest.mousePress(practice, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPointF(60, 60).toPoint())
    QTest.mouseMove(practice, QPointF(180, 140).toPoint(), 20)
    QTest.mouseRelease(practice, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPointF(180, 140).toPoint())
    app.processEvents()
    check(practice.selection.width() > 8, "el paso 2 dibuja una selección de práctica")
    check(tutorial.completed[1], "el paso 2 se completa al dibujar")

    tutorial.set_step(2)
    tutorial.text_input.setText("Craneo")
    app.processEvents()
    check(practice.text == "Craneo", "el paso 3 recibe texto de práctica")
    check(tutorial.completed[2], "el paso 3 se completa al escribir")

    tutorial.set_step(3)
    QTest.mouseClick(practice, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPointF(90, 90).toPoint())
    app.processEvents()
    check(len(practice.mask_strokes) >= 1, "el paso 4 pinta la máscara de práctica")
    check(tutorial.completed[3], "el paso 4 se completa al pintar")
    check("4 / 4" in tutorial.progress_label.text(), "el progreso muestra los cuatro pasos")
    tutorial.reset_practice()
    app.processEvents()
    check(not practice.is_done(), "reiniciar la práctica vuelve al estado inicial")
    tutorial.close()

    from ui.start_dialog import StartDialog  # noqa: E402 - import local por claridad

    start_dialog_tutorial = StartDialog(recent_file=tmp_dir / "recent.json")
    check(hasattr(start_dialog_tutorial, "tutorial_button"), "la pantalla de inicio ofrece el tutorial")
    start_dialog_tutorial.open_tutorial()
    check(start_dialog_tutorial.action == "tutorial", "la pantalla de inicio devuelve la acción tutorial")
    start_dialog_tutorial.close()

    help_menu = [
        action
        for action in window.menuBar().actions()
        if "Ayuda" in action.text().replace("&", "")
    ][0].menu()
    shortcuts = [action.shortcut().toString() for action in help_menu.actions()]
    check("F2" in shortcuts, "F2 abre el tutorial interactivo")

    # ============================================ aviso de cambios sin guardar
    print("Aviso de cambios sin guardar")
    fresh_document(window, 160, 120)
    document.add_layer(Layer("Capa", solid(80, 60, (30, 30, 30, 255))), fit=False, center=True)
    app.processEvents()
    check(window._dirty, "el documento queda marcado con cambios")
    probe = MainWindow()
    check(probe.confirm_on_exit, "el aviso está activo por defecto")
    probe.confirm_on_exit = False
    probe.close()

    window.confirm_on_exit = True
    window.ask_unsaved_changes = lambda: UnsavedChangesDialog.CANCEL
    check(window.confirm_discard() is False, "Cancelar impide cerrar o cambiar de proyecto")
    window.ask_unsaved_changes = lambda: UnsavedChangesDialog.DISCARD
    check(window.confirm_discard() is True, "No guardar permite continuar")

    prompt = UnsavedChangesDialog(window, "demo")
    check(
        prompt.save_button.text() == "Guardar"
        and prompt.discard_button.text() == "No guardar"
        and prompt.cancel_button.text() == "Cancelar",
        "el aviso ofrece Guardar / No guardar / Cancelar",
    )
    prompt.choose_save()
    check(prompt.choice == UnsavedChangesDialog.SAVE, "el botón Guardar devuelve la opción de guardar")
    prompt = UnsavedChangesDialog(window, "demo")
    prompt.choose_discard()
    check(prompt.choice == UnsavedChangesDialog.DISCARD, "el botón No guardar devuelve la opción de descartar")
    prompt = UnsavedChangesDialog(window, "demo")
    prompt.choose_cancel()
    check(prompt.choice == UnsavedChangesDialog.CANCEL, "el botón Cancelar devuelve la opción de cancelar")

    target_project = tmp_dir / "protegido.craneo"
    save_project(document, target_project)
    window._dirty = True
    window.ask_unsaved_changes = lambda: UnsavedChangesDialog.CANCEL
    before_size = document.size
    check(window.open_project(target_project) is False, "abrir otro proyecto se bloquea si se cancela")
    check(document.size == before_size, "el documento no cambia cuando se cancela la apertura")
    window.ask_unsaved_changes = lambda: UnsavedChangesDialog.DISCARD
    document.new_canvas(90, 70)
    app.processEvents()
    check(window.open_project(target_project) is True, "No guardar permite abrir el proyecto")
    check(document.size == (160, 120), "el proyecto se carga tras descartar los cambios")
    window.confirm_on_exit = False

    # ================================================ menús, guía y barra
    print("Menús, guía y herramientas nuevas")
    layer_menu = [
        action
        for action in window.menuBar().actions()
        if "Capa" in action.text().replace("&", "")
    ][0].menu()
    layer_labels = [action.text() for action in layer_menu.actions()]
    check(
        any("máscara" in label.lower() for label in layer_labels),
        "el menú Capa ofrece las acciones de máscara",
    )

    guide = GuideDialog(window)
    guide_names = [name for name, _keys in guide.items]
    check(len(GUIDE_SECTIONS) == 5, "la guía mantiene sus cinco categorías")
    for name in (
        "Máscaras de capa",
        "Tampón de clonar",
        "Sobreexponer / Subexponer",
        "Desenfocar / Enfocar local",
        "Lazo poligonal",
        "Niveles y filtros",
        "Tutorial interactivo",
    ):
        check(name in guide_names, f"la guía explica {name}")
    guide.close()

    for tool in (Tool.CLONE, Tool.DODGE, Tool.BLUR, Tool.SELECT_POLYGON):
        check(tool in window._tool_buttons, f"la barra izquierda incluye {tool.value}")
        check(
            tool in window.options_bar._pages,
            f"la barra de opciones tiene página para {tool.value}",
        )
    check(hasattr(window, "tutorial_button"), "la barra superior muestra el botón Tutorial")

    window.close()
    app.processEvents()
    print()
    if failures:
        print(f"{len(failures)} comprobación(es) fallida(s):")
        for message in failures:
            print(f" - {message}")
        return 1
    print("Todas las comprobaciones de la Fase 5 pasaron.")
    return 0


def _loaded_composite(project) -> "object":
    """Compone un proyecto cargado para compararlo con el documento original."""
    document = Document(project.width, project.height)
    document.layers = list(project.layers)
    return document.composite()


if __name__ == "__main__":
    sys.exit(main())
