"""Pruebas de la Fase 4 de Craneo Studio.

Cubre lazo libre, corrector puntual, quitar fondo, voltear/duplicar, ajustes,
proyectos `.craneo`, exportación, inicio y guía.

    .venv/Scripts/python.exe tests/test_phase4.py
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
from PIL import Image  # noqa: E402
from PyQt6.QtCore import QPointF, Qt  # noqa: E402
from PyQt6.QtGui import QColor  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from core import recent as recent_store  # noqa: E402
from core.adjustments import apply_adjustment  # noqa: E402
from core.document import Document, Layer  # noqa: E402
from core.effects import LayerEffects, StrokeEffect  # noqa: E402
from core.project import export_image, load_project, save_project  # noqa: E402
from core.retouch import background_mask, heal_pixels, remove_background, stroke_mask  # noqa: E402
from core.text import TextContent  # noqa: E402
from ui.adjust_dialog import AdjustDialog  # noqa: E402
from ui.background_dialog import BackgroundDialog  # noqa: E402
from ui.canvas_view import CanvasView, Tool  # noqa: E402
from ui.export_dialog import ExportDialog  # noqa: E402
from ui.guide_dialog import GUIDE_SECTIONS, GuideDialog  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402
from ui.start_dialog import StartDialog  # noqa: E402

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
    tmp = tempfile.TemporaryDirectory()
    tmp_dir = Path(tmp.name)
    # Mantiene la lista de recientes fuera de la configuración real del usuario.
    os.environ["APPDATA"] = str(tmp_dir / "appdata")
    os.environ["XDG_CONFIG_HOME"] = str(tmp_dir / "appdata")

    window = MainWindow()
    # La Fase 5 añade aviso de cambios sin guardar; aquí se desactiva para no
    # bloquear la suite con un diálogo modal.
    window.confirm_on_exit = False
    window.resize(1200, 820)
    window.show()
    app.processEvents()
    document: Document = window.document
    canvas: CanvasView = window.canvas
    settings = canvas.settings
    viewport = canvas.viewport()

    # --------------------------------------------------------------------- lazo
    print("Lazo libre (máscara del trazo real)")
    fresh_document(window)
    document.add_layer(Layer("Fondo", solid(400, 300, (240, 240, 240, 255))), fit=False, center=True)
    document.history.clear()
    window.set_tool(Tool.SELECT_LASSO)

    QTest.mousePress(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, view_point(canvas, 60, 60))
    for point in ((150, 65), (250, 62), (320, 60), (280, 120), (230, 180), (190, 240), (120, 150)):
        QTest.mouseMove(viewport, view_point(canvas, *point), 20)
    app.processEvents()
    preview = canvas._selection_preview
    check(preview is not None, "mientras se arrastra hay una guía del lazo")
    check(
        preview is not None and preview.path().elementCount() >= 6,
        "la guía sigue el trazo libre punto a punto",
    )
    QTest.mouseRelease(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, view_point(canvas, 60, 60))
    app.processEvents()

    selection = document.selection
    check(selection is not None and not selection.is_empty, "el lazo crea una selección")
    check(selection is not None and len(selection.outline or []) >= 6, "la selección conserva el polígono dibujado")
    mask = selection.mask if selection is not None else np.zeros((1, 1), dtype=bool)
    count = int(mask.sum())
    bounds_area = 260 * 180
    check(
        count < bounds_area * 0.72,
        f"la máscara no es rectangular ({count} px de {bounds_area})",
    )
    check(bool(mask[100, 190]), "el interior del trazo queda seleccionado")
    check(not bool(mask[230, 300]), "la esquina de la caja envolvente queda fuera")
    check(canvas._selection_preview is None, "al soltar se retira la guía del lazo")
    document.clear_selection()

    window.set_tool(Tool.SELECT_RECT)
    drag(canvas, [(80, 80), (200, 180)])
    app.processEvents()
    rect_mask = document.selection.mask if document.selection else np.zeros((1, 1), dtype=bool)
    check(bool(rect_mask[80, 80]) and bool(rect_mask[179, 199]), "el Marco sigue seleccionando el rectángulo completo")
    document.clear_selection()

    # --------------------------------------------------------------- corrector
    print("Corrector puntual (J)")
    fresh_document(window)
    photo = solid(300, 200, (200, 120, 80, 255))
    photo[95:110, 150:165] = (10, 10, 10, 255)
    layer = document.add_layer(Layer("Foto", photo), fit=False, center=True)
    document.history.clear()
    app.processEvents()

    window.set_tool(Tool.HEAL)
    check(canvas.tool == Tool.HEAL, "la herramienta Corrector se activa")
    check(Tool.HEAL in window._tool_buttons, "el botón Corrector está en la barra izquierda")
    check(window.options_bar.stack.currentIndex() == window.options_bar._pages[Tool.HEAL], "la barra de opciones muestra el tamaño del corrector")

    # La capa (300×200) está centrada: su origen local está en (50, 50) del documento.
    drag(canvas, [(202, 146), (210, 154), (217, 158)])
    app.processEvents()
    healed = layer.pixels[102, 157]
    check(int(healed[0]) > 150, f"el corrector rellena la imperfección ({tuple(int(v) for v in healed[:3])})")
    check(all(abs(int(healed[i]) - int((200, 120, 80)[i])) < 45 for i in range(3)), "el relleno toma los colores vecinos")
    check(document.history.undo_label == "Corrector", "la corrección se registra en el historial")
    document.history.undo()
    app.processEvents()
    check(int(layer.pixels[102, 157, 0]) < 40, "deshacer recupera la imperfección original")
    document.history.redo()
    app.processEvents()
    check(int(layer.pixels[102, 157, 0]) > 150, "rehacer vuelve a corregirla")

    manual_mask = stroke_mask(300, 200, [(20.0, 20.0), (60.0, 40.0)], 12.0)
    check(bool(manual_mask[20, 20]) and bool(manual_mask[40, 60]), "stroke_mask dibuja el trazo con extremos redondeados")
    direct = heal_pixels(photo, stroke_mask(300, 200, [(157.0, 102.0)], 10.0))
    check(int(direct[102, 157, 0]) > 150, "heal_pixels interpola vecinos sin dependencias externas")

    # ------------------------------------------------------------ quitar fondo
    print("Quitar fondo")
    fresh_document(window)
    subject = solid(200, 200, (255, 255, 255, 255))
    subject[70:130, 70:130] = (200, 40, 40, 255)
    figure = document.add_layer(Layer("Sujeto", subject), fit=False, center=True)
    document.history.clear()
    app.processEvents()

    bg_mask = background_mask(figure.pixels, 24)
    check(bool(bg_mask[2, 2]) and not bool(bg_mask[100, 100]), "la máscara de fondo rodea al sujeto")
    removed, _ = remove_background(figure.pixels, 24, 1.5)
    check(int(removed[2, 2, 3]) < 40, "el fondo queda transparente")
    check(int(removed[100, 100, 3]) > 240, "el sujeto conserva su opacidad")

    check(document.remove_layer_background(figure, 24, 1.5), "el documento aplica Quitar fondo")
    check(int(figure.pixels[3, 3, 3]) == 0 and int(figure.pixels[100, 100, 3]) == 255, "la capa queda recortada")
    document.history.undo()
    app.processEvents()
    check(int(figure.pixels[3, 3, 3]) == 255, "deshacer restaura el fondo")

    background_dialog = BackgroundDialog(document, figure, window)
    check(background_dialog.preview.pixmap() is not None, "el diálogo Quitar fondo muestra vista previa")
    background_dialog.tolerance_slider.setValue(40)
    app.processEvents()
    check(int(figure.pixels[3, 3, 3]) < 60, "la tolerancia actualiza la capa en vivo")
    background_dialog.accept()
    app.processEvents()
    check(document.history.undo_label == "Quitar fondo", "aceptar registra un solo paso de historial")
    document.history.undo()
    app.processEvents()
    check(int(figure.pixels[3, 3, 3]) == 255, "un solo deshacer recupera el fondo")

    cancel_dialog = BackgroundDialog(document, figure, window)
    app.processEvents()
    cancel_dialog.reject()
    app.processEvents()
    check(int(figure.pixels[3, 3, 3]) == 255, "cancelar restaura la capa")

    # ----------------------------------------------------- voltear / duplicar
    print("Voltear y duplicar capas")
    fresh_document(window)
    asymmetric = solid(200, 120, (0, 0, 0, 255))
    asymmetric[:, :20] = (255, 0, 0, 255)
    flip_layer = document.add_layer(Layer("Flecha", asymmetric), fit=False, center=True)
    document.history.clear()
    app.processEvents()
    document.flip_layer(flip_layer, True)
    check(int(flip_layer.pixels[60, -1, 0]) == 255 and int(flip_layer.pixels[60, 0, 0]) == 0, "voltear horizontal mueve el contenido al otro lado")
    document.history.undo()
    app.processEvents()
    check(int(flip_layer.pixels[60, 0, 0]) == 255, "deshacer revierte el volteo")

    document.flip_layer(flip_layer, False)
    check(int(flip_layer.pixels[0, 10, 0]) == 255, "voltear vertical refleja el contenido")

    window.set_tool(Tool.MOVE)
    document.set_active_layer(flip_layer)
    before_layers = len(document.layers)
    window.layers_panel.duplicate_button.click()
    app.processEvents()
    check(len(document.layers) == before_layers + 1, "el botón de duplicar del panel crea otra capa")
    copy = document.active_layer
    check(copy is not None and copy is not flip_layer, "la copia queda activa")
    check(np.array_equal(copy.pixels, flip_layer.pixels), "la copia conserva los píxeles")
    check(copy.name.endswith("copia"), "la copia se nombra como copia")
    document.history.undo()
    app.processEvents()
    check(len(document.layers) == before_layers, "deshacer elimina la copia")

    window.layers_panel.flip_h_button.click()
    app.processEvents()
    check(document.history.undo_label == "Voltear horizontal", "el botón de voltear del panel voltea la capa activa")

    # ---------------------------------------------------------------- ajustes
    print("Ajustes de color y filtros")
    base = solid(80, 60, (120, 90, 60, 255))
    bright = apply_adjustment(base, "brightness", brightness=40, contrast=20)
    check(int(bright[..., 0].mean()) > int(base[..., 0].mean()) + 20, "brillo y contraste aclaran la imagen")

    red = solid(8, 8, (220, 30, 30, 255))
    gray = apply_adjustment(red, "hue", hue=0, saturation=-100, lightness=0)
    check(int(gray[0, 0, 0]) == int(gray[0, 0, 1]) == int(gray[0, 0, 2]), "saturación -100 deja gris")
    green = apply_adjustment(red, "hue", hue=120, saturation=0, lightness=0)
    check(int(green[0, 0, 1]) > int(green[0, 0, 0]) and int(green[0, 0, 1]) > 150, "tono +120 convierte rojo en verde")

    checker = np.zeros((60, 60, 4), dtype=np.uint8)
    checker[..., 3] = 255
    checker[::2, ::2, :3] = 255
    checker[1::2, 1::2, :3] = 255
    blurred = apply_adjustment(checker, "blur", radius=5)
    check(blurred[..., :3].std() < checker[..., :3].std() * 0.6, "el desenfoque gaussiano suaviza el detalle")
    check(int(blurred[30, 30, 3]) == 255, "el desenfoque conserva el alfa opaco")

    mono = apply_adjustment(red, "grayscale")
    check(int(mono[0, 0, 0]) == int(mono[0, 0, 1]) == int(mono[0, 0, 2]), "blanco y negro iguala los canales")
    inverted = apply_adjustment(red, "invert")
    check(tuple(int(v) for v in inverted[0, 0, :3]) == (35, 225, 225), "invertir colores complementa los canales")

    # ------------------------------------------------------------ ajustes en vivo
    print("Diálogo de ajustes con vista previa en vivo")
    fresh_document(window)
    pattern = solid(120, 90, (90, 90, 90, 255))
    pattern[::6, :, :3] = 220
    target = document.add_layer(Layer("Ajustable", pattern), fit=False, center=True)
    document.history.clear()
    app.processEvents()

    dialog = AdjustDialog(document, target, "brightness", window)
    check(dialog.preview.pixmap() is not None and not dialog.preview.pixmap().isNull(), "el diálogo muestra su miniatura")
    original = dialog.original().copy()
    dialog.sliders["brightness"].setValue(50)
    app.processEvents()
    check(int(target.pixels[..., 0].mean()) > 120, "el deslizador aclara la capa en vivo")
    dialog.reject()
    app.processEvents()
    check(np.array_equal(target.pixels, original), "cancelar restaura los píxeles originales")

    accept_dialog = AdjustDialog(document, target, "blur", window)
    accept_dialog.sliders["radius"].setValue(3)
    app.processEvents()
    accept_dialog.accept()
    app.processEvents()
    check(document.history.undo_label == "Desenfoque gaussiano", "aceptar registra el ajuste con su nombre")
    document.history.undo()
    app.processEvents()
    check(np.array_equal(target.pixels, original), "un solo deshacer revierte el ajuste")

    for mode in ("brightness", "hue", "blur", "grayscale", "invert"):
        quick = AdjustDialog(document, target, mode, window)
        check(quick.windowTitle().startswith(("Brillo", "Tono", "Desenfoque", "Blanco", "Invertir")), f"el diálogo de {mode} se construye")
        quick.reject()
        app.processEvents()

    check(window.menuBar().actions()[3].text().replace("&", "") == "Imagen", "existe el menú Imagen")
    adjust_menu = window.menuBar().actions()[3].menu()
    labels = [action.text() for action in adjust_menu.actions()]
    check(len(labels) >= 5 and any("Desenfoque" in label for label in labels), "el menú Imagen lista los ajustes")

    # ------------------------------------------------------ guardar / abrir proyecto
    print("Proyectos editables (.craneo)")
    fresh_document(window, 320, 240)
    back = document.add_layer(Layer("Fondo", solid(320, 240, (40, 60, 90, 255))), fit=False, center=True)
    back.opacity = 0.8
    text_layer = document.add_text_layer(TextContent(text="Proyecto", size=36, color="#ffcc00"), 40, 60)
    document.update_transform(text_layer, rotation=15.0, scale_x=1.2, scale_y=0.9)
    document.set_blend_mode(text_layer, "multiply")
    document.set_layer_effects(text_layer, LayerEffects(stroke=StrokeEffect(True, 5, "#ffffff")))
    document.set_active_layer(text_layer)
    app.processEvents()
    before_composite = np.asarray(document.composite()).copy()

    project_path = tmp_dir / "sesion.craneo"
    check(window.save_project(project_path) is True, "guardar proyecto devuelve éxito")
    check(project_path.is_file(), "el archivo .craneo existe")
    check(not window._dirty, "guardar limpia el estado de cambios")
    check("sesion" in window.windowTitle(), "el título muestra el proyecto guardado")

    with zipfile.ZipFile(project_path) as archive:
        names = archive.namelist()
    check("project.json" in names and "layers/0.png" in names and "layers/1.png" in names, "el .craneo es un ZIP con JSON y un PNG por capa")

    loaded = load_project(project_path)
    check(loaded.width == 320 and loaded.height == 240, "el proyecto conserva el tamaño del lienzo")
    check(len(loaded.layers) == 2, "el proyecto conserva el orden de las capas")
    check(loaded.layers[0].opacity == 0.8, "se conserva la opacidad")
    check(abs(loaded.layers[1].transform.rotation - 15.0) < 1e-6, "se conserva la rotación")
    check(loaded.layers[1].blend_mode == "multiply", "se conserva el modo de fusión")
    check(loaded.layers[1].effects.stroke.enabled and loaded.layers[1].effects.stroke.width == 5, "se conservan los estilos fx")
    check(loaded.layers[1].text is not None and loaded.layers[1].text.text == "Proyecto", "se conserva el texto editable")

    window.open_project(project_path)
    app.processEvents()
    check(document.size == (320, 240) and len(document.layers) == 2, "abrir reemplaza el documento actual")
    check(document.active_layer is not None and document.active_layer.text is not None, "la capa de texto vuelve a ser editable")
    difference = np.abs(
        np.asarray(document.composite(), dtype=np.int16) - before_composite.astype(np.int16)
    ).max()
    check(difference <= 2, f"el compuesto cargado coincide con el guardado (dif. {int(difference)})")
    check(not document.history.can_undo, "abrir un proyecto reinicia el historial")

    recents = recent_store.load_recent()
    check(str(project_path.resolve()) in recents, "el proyecto aparece en recientes")

    # --------------------------------------------------------------- exportación
    print("Exportación PNG / JPG / WEBP")
    cover = Layer("Fondo", solid(160, 120, (30, 120, 200, 255)))
    cover.transform.x, cover.transform.y = 80.0, 60.0
    square = Layer("Forma", solid(60, 60, (250, 200, 40, 255)))
    square.transform.x, square.transform.y = 80.0, 60.0
    document.replace_content(160, 120, [cover, square], 1)
    app.processEvents()

    png_path = export_image(document, tmp_dir / "salida", "PNG")
    with Image.open(png_path) as image:
        png = image.convert("RGBA")
        png.load()
    check(png_path.suffix == ".png" and png.size == (160, 120), "PNG conserva el tamaño del lienzo")
    check(np.asarray(png)[..., 3].min() == 255, "PNG conserva los píxeles opacos")

    transparent_doc = Document(60, 60)
    transparent_doc.add_layer(Layer("Parcial", solid(40, 40, (255, 0, 0, 255))), fit=False, center=True)
    rgba_png = export_image(transparent_doc, tmp_dir / "alfa.png", "PNG")
    with Image.open(rgba_png) as image:
        alpha = np.asarray(image.convert("RGBA"))[..., 3]
    check(alpha.min() == 0 and alpha.max() == 255, "PNG mantiene la transparencia real")

    jpg_path = export_image(document, tmp_dir / "salida", "JPG", quality=70)
    with Image.open(jpg_path) as image:
        check(image.format == "JPEG" and image.mode == "RGB", "JPG se guarda sin canal alfa")
    check(jpg_path.stat().st_size > 200, "JPG contiene datos")

    webp_path = export_image(document, tmp_dir / "salida", "WEBP", quality=80)
    with Image.open(webp_path) as image:
        check(image.format == "WEBP" and image.size == (160, 120), "WEBP se exporta correctamente")

    check(window.export_button.isEnabled(), "el botón Exportar está habilitado")
    export_dialog = ExportDialog(document, window, "prueba")
    check(export_dialog.format_combo.count() >= 3, "el diálogo ofrece PNG, JPG y WEBP")
    check(not export_dialog.quality_slider.isEnabled(), "PNG desactiva la calidad")
    export_dialog.format_combo.setCurrentIndex(export_dialog.format_combo.findData("JPG"))
    app.processEvents()
    check(export_dialog.quality_slider.isEnabled(), "JPG habilita la calidad ajustable")
    check(export_dialog.output_path().suffix == ".jpg", "el destino ajusta la extensión al formato")
    export_dialog.path_edit.setText(str(tmp_dir / "dialogo.jpg"))
    export_dialog.quality_slider.setValue(55)
    check(export_dialog.export_now() is True, "el diálogo exporta la imagen")
    check((tmp_dir / "dialogo.jpg").is_file(), "el archivo del diálogo existe")
    export_dialog.close()

    # ------------------------------------------------------------ inicio / guía
    print("Pantalla de inicio y guía de herramientas")
    recent_file = tmp_dir / "recent.json"
    recent_store.add_recent(project_path, recent_file)
    start = StartDialog(recent_file=recent_file)
    check(start.preset_combo.count() >= 3, "la pantalla de inicio ofrece presets")
    check(start.recent_list.count() == 1, "la pantalla de inicio lista los recientes")
    start._create_canvas()
    check(start.action == "new" and start.canvas_size == (1280, 720), "crear lienzo devuelve tamaño y acción")
    start.close()

    start_open = StartDialog(recent_file=recent_file)
    start_open.open_path(project_path)
    check(start_open.action == "open" and start_open.project_path == str(project_path), "abrir proyecto devuelve la ruta")
    start_open.close()

    fresh_document(window, 200, 150)
    starter = StartDialog(recent_file=recent_file)
    starter.open_path(project_path)
    window.apply_start_action(starter)
    app.processEvents()
    check(document.size == (320, 240), "la pantalla de inicio abre el proyecto en la ventana")

    guide = GuideDialog(window)
    check(len(guide.items) >= 20, f"la guía incluye todas las herramientas ({len(guide.items)})")
    check(len(GUIDE_SECTIONS) == 5, "la guía se organiza en cinco categorías")
    names = [name for name, _keys in guide.items]
    check("Lazo libre" in names and "Corrector puntual" in names and "Quitar fondo" in names, "la guía explica lazo, corrector y quitar fondo")
    check(any(keys == "Ctrl + J" for _name, keys in guide.items), "la guía documenta Ctrl+J")
    guide.close()

    help_actions = [
        action
        for action in window.menuBar().actions()
        if "Ayuda" in action.text().replace("&", "")
    ]
    check(bool(help_actions), "existe el menú Ayuda")
    shortcuts = [
        action.shortcut().toString() for action in help_actions[0].menu().actions()
    ]
    check("F1" in shortcuts, "F1 abre la guía de herramientas")
    check(window.help_button.text() == "?", "la barra superior muestra el botón ?")

    # ------------------------------------------------------------- atajos nuevos
    print("Atajos y menús de la Fase 4")
    window.activateWindow()
    window.set_tool(Tool.MOVE)
    QTest.qWait(120)
    app.processEvents()
    QTest.keyClick(window, Qt.Key.Key_J)
    app.processEvents()
    check(canvas.tool == Tool.HEAL, "el atajo J activa el corrector")

    document.set_active_layer(document.layers[-1])
    layers_before = len(document.layers)
    QTest.keyClick(window, Qt.Key.Key_J, Qt.KeyboardModifier.ControlModifier)
    app.processEvents()
    check(len(document.layers) == layers_before + 1, "Ctrl+J duplica la capa activa")

    menu_titles = [action.text().replace("&", "") for action in window.menuBar().actions()]
    check(
        {"Archivo", "Edición", "Capa", "Imagen", "Ayuda"}.issubset(set(menu_titles)),
        f"los menús principales existen ({', '.join(menu_titles)})",
    )

    window.close()
    print()
    if failures:
        print(f"{len(failures)} comprobación(es) fallida(s):")
        for message in failures:
            print(f" - {message}")
        return 1
    print("Todas las comprobaciones de la Fase 4 pasaron.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
