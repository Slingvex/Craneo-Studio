"""Ventana principal de Craneo Studio."""

from __future__ import annotations

import os
from pathlib import Path

from PyQt6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QAction,
    QBrush,
    QColor,
    QFont,
    QIcon,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QShortcut,
)
from PyQt6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFontComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from core import recent as recent_store
from core.adjustments import ADJUST_LABELS
from core.align import ALIGN_MODES, DISTRIBUTE_MODES
from core.document import SUPPORTED_EXTENSIONS, Document
from core.guides import HORIZONTAL, VERTICAL
from core.painting import PaintSettings
from core.project import (
    PROJECT_FILTER,
    export_image,
    load_project as read_project,
    save_project as write_project,
)
from core.text import ALIGNMENT_LABELS, ALIGNMENTS, TextContent, selection_from_text
from core.vector import BOOLEAN_LABELS, BOOLEAN_MODES, VECTOR_SHAPES, VectorLayer
from ui.adjust_dialog import AdjustDialog
from ui.background_dialog import BackgroundDialog
from ui.canvas_view import CanvasView, Tool
from ui.color_widgets import ColorButton, ColorPreview, ColorSwatches
from ui.contextual_bar import ContextualBar
from ui.effects_dialog import EffectsDialog
from ui.export_dialog import ExportDialog
from ui.guide_dialog import GuideDialog
from ui.history_panel import HistoryPanel
from ui.layers_panel import LayersPanel
from ui.paths_panel import PathsPanel
from ui.properties_panel import PropertiesPanel
from ui.start_dialog import StartDialog
from ui.text_dialog import TextDialog
from ui.tool_slots import TOOL_GROUPS, ToolSlotButton, slot_for
from ui.tutorial_dialog import TutorialDialog

APP_NAME = "Craneo Studio"

PRESETS: tuple[tuple[str, int, int], ...] = (
    ("Miniatura YouTube", 1280, 720),
    ("Cuadrado", 1080, 1080),
    ("Vertical", 1080, 1920),
)

TOOLS: tuple[tuple[Tool, str, str, str], ...] = (
    (Tool.MOVE, "move", "Mover", "V"),
    (Tool.HAND, "hand", "Mano", "H"),
    (Tool.ZOOM, "zoom", "Zoom", "Z"),
    (Tool.CROP, "crop", "Recorte", "C"),
    (Tool.BRUSH, "brush", "Pincel", "B"),
    (Tool.ERASER, "eraser", "Borrador", "E"),
    (Tool.HEAL, "heal", "Corrector", "J"),
    (Tool.PATCH, "patch", "Parche", "⇧J"),
    (Tool.BUCKET, "bucket", "Bote", "G"),
    (Tool.GRADIENT, "gradient", "Degradado", "⇧G"),
    (Tool.EYEDROPPER, "eyedropper", "Gotero", "I"),
    (Tool.SELECT_RECT, "select_rect", "Marco", "M"),
    (Tool.SELECT_ELLIPSE, "select_ellipse", "Marco elíptico", "⇧M"),
    (Tool.SELECT_LASSO, "select_lasso", "Lazo", "L"),
    (Tool.SELECT_MAGNETIC, "select_magnetic", "Lazo magnético", "⇧L"),
    (Tool.SELECT_WAND, "select_wand", "Varita", "W"),
    (Tool.TEXT, "text", "Texto", "T"),
    (Tool.SHAPE, "shape", "Formas", "U"),
    (Tool.CLONE, "clone", "Clonar", "S"),
    (Tool.DODGE, "dodge", "Tonos", "O"),
    (Tool.SPONGE, "sponge", "Esponja", "⇧O"),
    (Tool.BLUR, "blur", "Enfoque", "R"),
    (Tool.SELECT_POLYGON, "select_polygon", "Polígono", "⇧L"),
    (Tool.PEN, "pen", "Pluma", "P"),
    (Tool.PATH_SELECT, "path_select", "Trazado", "A"),
)

TOOL_META: dict[Tool, tuple[str, str, str]] = {
    tool: (kind, label, key) for tool, kind, label, key in TOOLS
}

#: Variantes detrás de Shift + tecla cuando la herramienta actual es de otra familia.
SHIFT_TOOL_VARIANTS: dict[str, Tool] = {
    "G": Tool.GRADIENT,
    "L": Tool.SELECT_POLYGON,
    "M": Tool.SELECT_ELLIPSE,
    "J": Tool.PATCH,
    "O": Tool.SPONGE,
}

#: Qué hace cada modificador con la herramienta activa (pista en vivo).
TOOL_MODIFIERS: dict[Tool, str] = {
    Tool.MOVE: "Shift: proporción · Alt: desde el centro · Esc: cancelar",
    Tool.HAND: "Espacio: paneo temporal · Alt: rueda de zoom",
    Tool.ZOOM: "Alt: alejar · Ctrl + rueda: zoom continuo",
    Tool.CROP: "Enter: aplicar recorte · Esc: cancelar",
    Tool.BRUSH: "Shift: línea recta · Alt: cuentagotas · [ ]: tamaño",
    Tool.ERASER: "Shift: línea recta · Alt: cuentagotas",
    Tool.HEAL: "Alt: muestrear origen · Shift: trazo recto",
    Tool.BUCKET: "Shift: restringir a la selección · Alt: cuentagotas",
    Tool.GRADIENT: "Shift: ángulo a 45° · Esc: cancelar",
    Tool.EYEDROPPER: "Alt: color de fondo · Shift: muestrear 5×5",
    Tool.SELECT_RECT: "Shift: cuadrado · Alt: desde el centro · Shift+M: marco elíptico",
    Tool.SELECT_ELLIPSE: "Shift: círculo · suavizado ajustable en Opciones",
    Tool.SELECT_LASSO: "Shift: añadir a la selección · Alt: restar",
    Tool.SELECT_MAGNETIC: "El lazo se adhiere a los bordes de mayor contraste",
    Tool.SELECT_POLYGON: "Enter o doble clic: cerrar · Esc: cancelar",
    Tool.SELECT_WAND: "Shift: sumar · Alt: restar · Ctrl: invertir",
    Tool.TEXT: "Enter: aplicar texto · Esc: cancelar · doble clic: editar",
    Tool.SHAPE: "Shift: cuadrado/círculo · Alt: desde el centro",
    Tool.PATCH: "Alt + clic: fijar origen · el parche iguala la iluminación",
    Tool.SPONGE: "Alt: cambiar entre saturar y desaturar",
    Tool.CLONE: "Alt + clic: fijar origen · Shift: trazo recto",
    Tool.DODGE: "Alt: cambiar a subexponer · Shift: trazo recto",
    Tool.BLUR: "Alt: cambiar a enfocar · Shift: trazo recto",
    Tool.PEN: "Clic: vértice · arrastra: curva · Enter: terminar · Esc: cancelar",
    Tool.PATH_SELECT: "Shift: multiselección de anclas · Alt: tiradores independientes",
}

#: Espacios de trabajo: orden de pestañas y pestaña enfocada.
WORKSPACES: dict[str, dict[str, object]] = {
    "Completo": {
        "tabs": ("layers_panel", "properties_panel", "paths_panel", "history_panel"),
        "focus": "layers_panel",
        "contextual": True,
    },
    "Diseño de Logos": {
        "tabs": ("paths_panel", "properties_panel", "layers_panel", "history_panel"),
        "focus": "paths_panel",
        "contextual": True,
    },
    "Edición y Miniaturas": {
        "tabs": ("layers_panel", "properties_panel", "history_panel"),
        "focus": "layers_panel",
        "contextual": True,
    },
}

TOOL_GROUP_SHORT: dict[str, str] = {
    "Mover y selección": "MOVER",
    "Recorte y medición": "RECORTE",
    "Retoque": "RETOQUE",
    "Pintura": "PINTURA",
    "Vector y texto": "VECTOR",
    "Navegación": "NAVEGAR",
}

TAB_LABELS = {
    "layers_panel": "Capas",
    "properties_panel": "Propiedades",
    "paths_panel": "Trazados",
    "history_panel": "Historia",
}

TOOL_TIPS: dict[Tool, str] = {
    Tool.MOVE: "Mover / Transformar",
    Tool.HAND: "Mano / Pan",
    Tool.ZOOM: "Zoom",
    Tool.CROP: "Recortar lienzo",
    Tool.BRUSH: "Pincel",
    Tool.ERASER: "Borrador",
    Tool.HEAL: "Corrector puntual",
    Tool.BUCKET: "Bote de pintura",
    Tool.GRADIENT: "Degradado lineal",
    Tool.EYEDROPPER: "Cuentagotas",
    Tool.SELECT_RECT: "Marco rectangular",
    Tool.SELECT_ELLIPSE: "Marco elíptico",
    Tool.SELECT_MAGNETIC: "Lazo magnético",
    Tool.SELECT_LASSO: "Lazo libre",
    Tool.SELECT_WAND: "Varita mágica",
    Tool.TEXT: "Texto editable",
    Tool.SHAPE: "Formas vectoriales",
    Tool.PATCH: "Parche",
    Tool.SPONGE: "Esponja (saturar/desaturar)",
    Tool.CLONE: "Tampón de clonar",
    Tool.DODGE: "Sobreexponer / Subexponer",
    Tool.BLUR: "Desenfocar / Enfocar puntual",
    Tool.SELECT_POLYGON: "Lazo poligonal",
    Tool.PEN: "Pluma (trazados Bézier)",
    Tool.PATH_SELECT: "Selección de trazado / directa",
}

TOOL_HINTS: dict[Tool, str] = {
    Tool.MOVE: (
        "Mover: arrastra la capa; esquinas para escalar (Shift mantiene proporción); "
        "el punto superior rota."
    ),
    Tool.HAND: "Mano: arrastra para desplazar la vista (o mantén Espacio).",
    Tool.ZOOM: "Zoom: clic para acercar, Alt + clic para alejar, Ctrl + rueda continuo.",
    Tool.CROP: "Recorte: arrastra un área y pulsa Enter para aplicarla (Esc cancela).",
    Tool.BRUSH: "Pincel: pinta en la capa activa. Alt captura el color bajo el cursor.",
    Tool.ERASER: "Borrador: elimina píxeles dejando transparencia real.",
    Tool.HEAL: (
        "Corrector: pinta sobre una imperfección y se rellena con los colores vecinos "
        "(J). Ajusta el tamaño en la barra de opciones."
    ),
    Tool.BUCKET: "Bote: rellena áreas similares o toda la selección activa.",
    Tool.GRADIENT: "Degradado: arrastra una línea del color frontal al de fondo.",
    Tool.EYEDROPPER: "Cuentagotas: clic para capturar el color exacto del lienzo.",
    Tool.SELECT_RECT: "Marco: arrastra para seleccionar un rectángulo.",
    Tool.SELECT_ELLIPSE: "Marco elíptico: arrastra para seleccionar un óvalo o círculo.",
    Tool.SELECT_MAGNETIC: (
        "Lazo magnético: arrastra cerca de un borde y la selección se adhiere al "
        "contorno de mayor contraste."
    ),
    Tool.SELECT_LASSO: "Lazo: dibuja una selección libre.",
    Tool.SELECT_WAND: "Varita: clic para seleccionar píxeles conectados de color similar.",
    Tool.TEXT: "Texto: clic en el lienzo para crear texto; doble clic lo vuelve a editar.",
    Tool.SHAPE: (
        "Formas: arrastra para dibujar. Shift hace cuadrado/círculo o líneas a 45°."
    ),
    Tool.PATCH: (
        "Parche: con una selección activa, Alt + clic fija el origen y un clic "
        "clona la textura mezclando la iluminación del destino."
    ),
    Tool.SPONGE: (
        "Esponja: pinta para saturar o desaturar; elige el modo y el flujo en la "
        "barra de opciones (Shift + O)."
    ),
    Tool.CLONE: (
        "Tampón de clonar: Alt + clic fija el origen y al arrastrar copia esos "
        "píxeles manteniendo el desplazamiento (S)."
    ),
    Tool.DODGE: (
        "Sobreexponer / Subexponer: aclara u oscurece las zonas donde pintas (O). "
        "Elige modo e intensidad en la barra de opciones."
    ),
    Tool.BLUR: (
        "Desenfocar / Enfocar: suaviza bordes o resalta detalle de forma localizada (R)."
    ),
    Tool.SELECT_POLYGON: (
        "Lazo poligonal: clic para añadir vértices; doble clic o Enter cierra el "
        "polígono (Shift + L)."
    ),
    Tool.PEN: (
        "Pluma: clic crea vértices rectos, clic + arrastrar extrae curvas Bézier; "
        "clic en el primer nodo cierra el trazado (Enter termina, Esc cancela)."
    ),
    Tool.PATH_SELECT: (
        "Selección directa: arrastra el trazado completo, un ancla o sus tiradores "
        "de curvatura en tiempo real."
    ),
}

STYLE_SHEET = """
QMainWindow, QDialog { background-color: #1e1e1e; }
QWidget { color: #d8d8d8; font-family: "Segoe UI", sans-serif; font-size: 12px; }
#TopBar { background-color: #262626; border-bottom: 1px solid #141414; }
#OptionsBar { background-color: #232323; border-bottom: 1px solid #141414; }
#ToolBar { background-color: #262626; border-right: 1px solid #141414; }
#ToolBarScroll { background-color: #262626; border: none; border-right: 1px solid #141414; }
#LayersPanel { background-color: #262626; border-left: 1px solid #141414; }
#Brand { font-size: 15px; font-weight: 800; color: #f2f2f2; }
#BrandAccent { font-size: 15px; font-weight: 300; color: #4d8bd0; }
#VerticalSeparator { background-color: #3a3a3a; }
QPushButton, QToolButton {
    background-color: #333333;
    border: 1px solid #3f3f3f;
    border-radius: 5px;
    padding: 6px 12px;
    color: #dcdcdc;
}
QPushButton:hover, QToolButton:hover { background-color: #3d3d3d; border-color: #4a4a4a; }
QPushButton:pressed, QToolButton:pressed { background-color: #2b2b2b; }
QPushButton:disabled { color: #6b6b6b; background-color: #2a2a2a; border-color: #333333; }
QPushButton#AccentButton, QToolButton#AccentButton {
    background-color: #3b6ea5;
    border-color: #4d8bd0;
    color: #ffffff;
    font-weight: 600;
    padding: 7px 14px;
}
QPushButton#AccentButton:hover, QToolButton#AccentButton:hover { background-color: #4680bd; }
QPushButton#OptionButton, QToolButton#OptionButton {
    padding: 4px 10px;
    background-color: #313131;
    border-color: #3d3d3d;
}
QPushButton#OptionButton:hover, QToolButton#OptionButton:hover { background-color: #3b3b3b; }
#UndoButton { padding: 2px 6px; font-size: 15px; }
#ToolBar QToolButton {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 0px;
}
#ToolButton { background: transparent; border: 1px solid transparent; border-radius: 6px; }
#ToolButton:hover { background-color: #333333; }
#ToolButton[checked="true"] { background-color: #3b6ea5; border-color: #4d8bd0; }
#ToolName { font-size: 9px; color: #dcdcdc; }
#ToolKey { font-size: 8px; color: #9a9a9a; }
#ToolButton[checked="true"] QLabel { color: #ffffff; }
#OptionHint { color: #8f8f8f; }
#ValueLabel { color: #c9c9c9; font-size: 11px; }
#EyeButton { background: transparent; border: none; padding: 0px; }
#EyeButton:hover { background-color: #333333; border-radius: 4px; }
#DangerButton { color: #e08383; }
#DangerButton:hover { background-color: #4a2a2a; border-color: #7a3a3a; }
#LayerList {
    background-color: #1f1f1f;
    border: 1px solid #141414;
    border-radius: 4px;
    outline: none;
    padding: 2px;
}
#LayerList::item { border: none; background: transparent; }
#LayerList::item:selected { background: transparent; }
#PanelHeader { font-size: 11px; font-weight: 700; color: #9a9a9a; }
#FxBadge { color: #e0b25c; font-size: 10px; font-weight: 700; }
#FxButton { background-color: #313131; border: 1px solid #3d3d3d; border-radius: 4px;
    color: #dcdcdc; font-weight: 700; font-style: italic; padding: 0px; }
#FxButton:hover { background-color: #3b3b3b; border-color: #4d8bd0; }
#FxButton[active="true"] { background-color: #6b5320; border-color: #e0b25c; color: #ffe4a3; }
QComboBox, QFontComboBox {
    background-color: #2a2a2a;
    border: 1px solid #3d3d3d;
    border-radius: 4px;
    padding: 3px 6px;
    color: #dcdcdc;
}
QComboBox:hover, QFontComboBox:hover { border-color: #4d8bd0; }
QComboBox::drop-down, QFontComboBox::drop-down { border: none; width: 16px; }
QComboBox QAbstractItemView {
    background-color: #2b2b2b;
    border: 1px solid #3d3d3d;
    selection-background-color: #3b6ea5;
    color: #dcdcdc;
}
#EffectsPreview { background-color: #242424; border: 1px solid #3a3a3a; border-radius: 4px; }
QGroupBox { border: 1px solid #3a3a3a; border-radius: 5px; margin-top: 10px; padding-top: 6px; }
QGroupBox::title { subcontrol-origin: margin; left: 8px; color: #b8b8b8; }
#MutedLabel { color: #9a9a9a; }
#HintLabel { color: #7d7d7d; font-size: 10px; }
QCheckBox { spacing: 6px; color: #b8b8b8; }
QCheckBox::indicator {
    width: 13px;
    height: 13px;
    border-radius: 3px;
    border: 1px solid #4a4a4a;
    background-color: #2a2a2a;
}
QCheckBox::indicator:checked { background-color: #4d8bd0; border-color: #6aa8e0; }
QSlider::groove:horizontal { height: 4px; background: #3a3a3a; border-radius: 2px; }
QSlider::handle:horizontal {
    background: #4d8bd0;
    width: 12px;
    height: 12px;
    margin: -5px 0;
    border-radius: 6px;
}
QSlider::handle:horizontal:hover { background: #5c9cdd; }
QSlider:disabled::handle:horizontal { background: #4a4a4a; }
QStatusBar { background-color: #1a1a1a; color: #9a9a9a; border-top: 1px solid #141414; }
QStatusBar::item { border: none; }
QMenu { background-color: #2b2b2b; border: 1px solid #3d3d3d; padding: 4px; }
QMenu::item { padding: 7px 26px 7px 16px; border-radius: 4px; color: #dcdcdc; }
QMenu::item:selected { background-color: #3b6ea5; color: #ffffff; }
QMenu::separator { height: 1px; background: #3d3d3d; margin: 4px 8px; }
QScrollBar:vertical { background: #1f1f1f; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: #3f3f3f; min-height: 24px; border-radius: 5px; }
QScrollBar::handle:vertical:hover { background: #4d4d4d; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0px; width: 0px; }
QScrollBar:horizontal { background: #1f1f1f; height: 10px; }
QScrollBar::handle:horizontal { background: #3f3f3f; min-width: 24px; border-radius: 5px; }
QToolTip {
    background-color: #2b2b2b;
    color: #e0e0e0;
    border: 1px solid #3d3d3d;
    padding: 4px;
}
QSpinBox {
    background-color: #2a2a2a;
    border: 1px solid #3d3d3d;
    border-radius: 4px;
    padding: 4px 6px;
    color: #dcdcdc;
}
QLabel { background: transparent; }
QMenuBar { background-color: #202020; color: #d0d0d0; border-bottom: 1px solid #141414; }
QMenuBar::item { background: transparent; padding: 5px 10px; border-radius: 4px; }
QMenuBar::item:selected { background-color: #3b6ea5; color: #ffffff; }
#HelpButton { font-size: 15px; font-weight: 800; padding: 0px; }
#GuideSection { color: #6fa8e0; font-size: 11px; font-weight: 800; margin-top: 6px; }
#GuideCard { background-color: #262626; border: 1px solid #333333; border-radius: 6px; }
#GuideTitle { font-size: 12px; font-weight: 700; color: #ededed; }
#GuideKey {
    background-color: #333333;
    border: 1px solid #444444;
    border-radius: 3px;
    padding: 1px 7px;
    color: #cfcfcf;
    font-size: 10px;
}
#GuideText { color: #9f9f9f; font-size: 11px; }
#StatusChip { color: #8fbfe8; font-size: 11px; }
#ClipBadge { color: #6fa8e0; font-size: 11px; font-weight: 700; }
QTabWidget::pane { border: none; }
QTabBar::tab {
    background-color: #232323;
    color: #9a9a9a;
    padding: 5px 12px;
    border: 1px solid #333333;
    border-bottom: none;
}
QTabBar::tab:selected { background-color: #2d2d2d; color: #e8e8e8; }
#ToolGroupLabel {
    color: #6f6f6f;
    font-size: 8px;
    font-weight: 700;
    letter-spacing: 0.5px;
    padding: 4px 2px 1px 2px;
}
#ToolDivider { background-color: #2e2e2e; }
#ContextualBar {
    background-color: rgba(38, 38, 38, 235);
    border: 1px solid #4a4a4a;
    border-radius: 12px;
}
#ContextTitle {
    color: #9fb6cc;
    font-size: 10px;
    font-weight: 700;
    padding: 0 8px 0 2px;
}
#ContextAction {
    background-color: #333333;
    color: #e6e6e6;
    border: 1px solid #454545;
    border-radius: 8px;
    padding: 5px 10px;
    font-size: 11px;
}
#ContextAction:hover { background-color: #3f5c78; border-color: #5c87ad; }
#ContextAction:pressed { background-color: #2f4a63; }
#ToolHintLabel { color: #9a9a9a; font-size: 11px; padding-left: 6px; }
#HistoryList {
    background-color: #1e1e1e;
    border: 1px solid #333333;
    border-radius: 4px;
    color: #d8d8d8;
}
#HistoryList::item { padding: 5px 6px; }
#HistoryList::item:selected { background-color: #31465c; color: #ffffff; }
"""


def tool_icon(kind: str) -> QIcon:
    """Dibuja los iconos de herramientas con QPainter (sin recursos externos)."""
    pixmap = QPixmap(48, 48)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.scale(2.0, 2.0)
    pen = QPen(QColor("#dcdcdc"), 1.5)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    if kind == "move":
        painter.drawLine(QPointF(12, 4), QPointF(12, 20))
        painter.drawLine(QPointF(4, 12), QPointF(20, 12))
        chevrons = (
            ((9, 7), (12, 4), (15, 7)),
            ((9, 17), (12, 20), (15, 17)),
            ((7, 9), (4, 12), (7, 15)),
            ((17, 9), (20, 12), (17, 15)),
        )
        for start, tip, end in chevrons:
            painter.drawLine(QPointF(*start), QPointF(*tip))
            painter.drawLine(QPointF(*tip), QPointF(*end))
    elif kind == "hand":
        painter.drawRoundedRect(QRectF(7.0, 11.0, 10.0, 10.0), 3.0, 3.0)
        for x in (9.0, 12.0, 15.0):
            painter.drawLine(QPointF(x, 12.0), QPointF(x, 8.0))
        painter.drawLine(QPointF(7.0, 14.5), QPointF(4.0, 10.5))
    elif kind == "zoom":
        painter.drawEllipse(QPointF(11, 11), 6.0, 6.0)
        painter.drawLine(QPointF(15.5, 15.5), QPointF(20, 20))
        painter.drawLine(QPointF(8.5, 11), QPointF(13.5, 11))
    elif kind == "crop":
        for points in (
            ((4, 10), (4, 4), (10, 4)),
            ((14, 20), (20, 20), (20, 14)),
        ):
            path = QPainterPath()
            path.moveTo(QPointF(*points[0]))
            path.lineTo(QPointF(*points[1]))
            path.lineTo(QPointF(*points[2]))
            painter.drawPath(path)
        dash = QPen(QColor("#b0b0b0"), 1.1)
        dash.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(dash)
        painter.drawLine(QPointF(8, 16), QPointF(16, 8))
    elif kind == "brush":
        painter.drawLine(QPointF(5.5, 18.5), QPointF(14.5, 9.5))
        path = QPainterPath()
        path.moveTo(13.6, 8.6)
        path.lineTo(17.0, 5.2)
        path.lineTo(19.4, 7.6)
        path.lineTo(16.0, 11.0)
        path.closeSubpath()
        painter.setBrush(QColor("#dcdcdc"))
        painter.drawPath(path)
    elif kind == "heal":
        dashed = QPen(QColor("#9a9a9a"), 1.2)
        dashed.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(dashed)
        painter.drawEllipse(QPointF(12.0, 12.0), 6.6, 6.6)
        painter.setPen(QPen(QColor("#dcdcdc"), 1.5))
        painter.drawLine(QPointF(12.0, 8.4), QPointF(12.0, 15.6))
        painter.drawLine(QPointF(8.4, 12.0), QPointF(15.6, 12.0))
    elif kind == "eraser":
        painter.save()
        painter.translate(12.0, 12.0)
        painter.rotate(-35.0)
        painter.drawRoundedRect(QRectF(-6.5, -3.5, 13.0, 7.0), 1.6, 1.6)
        painter.drawLine(QPointF(0.0, -3.5), QPointF(0.0, 3.5))
        painter.restore()
        painter.drawLine(QPointF(4.0, 20.0), QPointF(18.0, 20.0))
    elif kind == "bucket":
        path = QPainterPath()
        path.moveTo(5.5, 11.0)
        path.lineTo(12.5, 4.0)
        path.lineTo(19.5, 11.0)
        path.lineTo(12.5, 18.0)
        path.closeSubpath()
        painter.drawPath(path)
        painter.drawLine(QPointF(5.5, 11.0), QPointF(12.5, 18.0))
        painter.setBrush(QColor("#dcdcdc"))
        painter.drawEllipse(QPointF(19.0, 15.5), 1.4, 2.0)
    elif kind == "gradient":
        gradient = QLinearGradient(0.0, 0.0, 24.0, 0.0)
        gradient.setColorAt(0.0, QColor("#f0f0f0"))
        gradient.setColorAt(1.0, QColor("#2b2b2b"))
        painter.setBrush(QBrush(gradient))
        painter.setPen(QPen(QColor("#8a8a8a"), 1.2))
        painter.drawRoundedRect(QRectF(4.0, 6.0, 16.0, 12.0), 2.0, 2.0)
    elif kind == "eyedropper":
        painter.drawLine(QPointF(5.5, 18.5), QPointF(14.0, 10.0))
        painter.drawLine(QPointF(13.0, 9.0), QPointF(15.0, 11.0))
        painter.setBrush(QColor("#dcdcdc"))
        painter.drawEllipse(QPointF(17.5, 6.5), 2.6, 2.6)
        painter.drawLine(QPointF(4.2, 19.8), QPointF(5.8, 18.2))
    elif kind == "select_rect":
        dash = QPen(QColor("#dcdcdc"), 1.3)
        dash.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(dash)
        painter.drawRect(QRectF(4.0, 5.0, 16.0, 14.0))
    elif kind == "select_lasso":
        path = QPainterPath()
        path.moveTo(7.0, 8.0)
        path.cubicTo(10.0, 2.5, 19.0, 4.0, 18.5, 10.0)
        path.cubicTo(18.0, 15.5, 10.0, 16.5, 8.5, 20.5)
        path.cubicTo(7.5, 22.5, 12.0, 22.0, 13.0, 19.0)
        painter.drawPath(path)
        painter.setBrush(QColor("#dcdcdc"))
        painter.drawEllipse(QPointF(7.5, 19.0), 1.4, 1.4)
    elif kind == "text":
        painter.drawLine(QPointF(6.0, 5.0), QPointF(18.0, 5.0))
        painter.drawLine(QPointF(12.0, 5.0), QPointF(12.0, 19.0))
        painter.drawLine(QPointF(8.0, 19.0), QPointF(16.0, 19.0))
    elif kind == "shape":
        painter.drawRect(QRectF(4.0, 4.0, 9.0, 9.0))
        painter.drawEllipse(QPointF(16.5, 16.5), 4.5, 4.5)
        painter.drawLine(QPointF(4.0, 20.0), QPointF(13.0, 20.0))
    elif kind == "clone":
        dash = QPen(QColor("#9a9a9a"), 1.1)
        dash.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(dash)
        painter.drawRect(QRectF(4.0, 4.0, 9.0, 9.0))
        painter.setPen(QPen(QColor("#dcdcdc"), 1.4))
        painter.drawRect(QRectF(11.0, 11.0, 9.0, 9.0))
        painter.drawLine(QPointF(9.5, 9.5), QPointF(13.5, 13.5))
        painter.drawLine(QPointF(13.5, 13.5), QPointF(13.5, 10.5))
        painter.drawLine(QPointF(13.5, 13.5), QPointF(10.5, 13.5))
    elif kind == "dodge":
        painter.drawEllipse(QPointF(12.0, 12.0), 3.4, 3.4)
        for dx, dy in ((0, -8), (0, 8), (-8, 0), (8, 0), (-5.6, -5.6), (5.6, 5.6), (-5.6, 5.6), (5.6, -5.6)):
            painter.drawLine(
                QPointF(12.0 + dx * 0.6, 12.0 + dy * 0.6),
                QPointF(12.0 + dx, 12.0 + dy),
            )
    elif kind == "blur":
        for radius, offset in ((3.2, 0.0), (6.0, 0.8), (8.8, 1.6)):
            painter.drawEllipse(
                QPointF(12.0 + offset, 12.0 + offset), radius, radius
            )
        painter.setBrush(QColor("#dcdcdc"))
        painter.drawEllipse(QPointF(12.0, 12.0), 1.5, 1.5)
    elif kind == "select_polygon":
        polygon = QPainterPath()
        points = [(5.0, 8.0), (13.0, 4.0), (20.0, 10.0), (16.0, 19.0), (7.0, 17.0)]
        polygon.moveTo(QPointF(*points[0]))
        for point in points[1:]:
            polygon.lineTo(QPointF(*point))
        polygon.closeSubpath()
        dash = QPen(QColor("#dcdcdc"), 1.2)
        dash.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(dash)
        painter.drawPath(polygon)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#f2f2f2"))
        for point in points:
            painter.drawEllipse(QPointF(*point), 1.6, 1.6)
    elif kind == "select_wand":
        painter.drawLine(QPointF(5.0, 20.0), QPointF(14.5, 10.5))
        painter.setBrush(QColor("#dcdcdc"))
        path = QPainterPath()
        path.moveTo(17.0, 4.0)
        path.lineTo(18.4, 8.2)
        path.lineTo(22.0, 9.5)
        path.lineTo(18.4, 10.8)
        path.lineTo(17.0, 15.0)
        path.lineTo(15.6, 10.8)
        path.lineTo(12.0, 9.5)
        path.lineTo(15.6, 8.2)
        path.closeSubpath()
        painter.drawPath(path)
    elif kind == "pen":
        nib = QPainterPath()
        nib.moveTo(12.0, 3.4)
        nib.lineTo(16.6, 12.0)
        nib.lineTo(12.0, 20.6)
        nib.lineTo(7.4, 12.0)
        nib.closeSubpath()
        painter.drawPath(nib)
        painter.drawLine(QPointF(12.0, 9.4), QPointF(12.0, 14.6))
        painter.setBrush(QColor("#dcdcdc"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(12.0, 17.4), 1.1, 1.1)
    elif kind == "path_select":
        arrow = QPainterPath()
        arrow.moveTo(5.0, 3.0)
        arrow.lineTo(5.0, 17.0)
        arrow.lineTo(9.0, 13.4)
        arrow.lineTo(12.0, 20.0)
        arrow.lineTo(14.6, 18.8)
        arrow.lineTo(11.6, 12.4)
        arrow.lineTo(17.2, 12.0)
        arrow.closeSubpath()
        painter.drawPath(arrow)
        painter.setBrush(QColor("#f2f2f2"))
        painter.drawRect(QRectF(14.0, 4.0, 5.0, 5.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(QRectF(17.0, 14.0, 4.0, 4.0))

    painter.end()
    pixmap.setDevicePixelRatio(2.0)
    return QIcon(pixmap)


class ToolButton(QFrame):
    """Botón de herramienta con icono, nombre y atajo visible."""

    clicked = pyqtSignal()

    def __init__(self, icon: QIcon, label: str, shortcut: str, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("ToolButton")
        self.setFixedSize(66, 46)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setProperty("checked", False)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(7, 4, 6, 4)
        layout.setSpacing(6)

        icon_label = QLabel(self)
        icon_label.setPixmap(icon.pixmap(22, 22))
        icon_label.setFixedSize(22, 22)
        icon_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(icon_label)

        texts = QVBoxLayout()
        texts.setContentsMargins(0, 0, 0, 0)
        texts.setSpacing(0)
        name_label = QLabel(label, self)
        name_label.setObjectName("ToolName")
        name_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        key_label = QLabel(shortcut, self)
        key_label.setObjectName("ToolKey")
        key_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        texts.addWidget(name_label)
        texts.addWidget(key_label)
        layout.addLayout(texts)

    def set_checked(self, checked: bool) -> None:
        if bool(self.property("checked")) == checked:
            return
        self.setProperty("checked", checked)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class OptionsBar(QFrame):
    """Barra de opciones que cambia según la herramienta activa."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("OptionsBar")
        self.setFixedHeight(46)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 5, 14, 5)
        layout.setSpacing(10)
        self.stack = QStackedWidget(self)
        layout.addWidget(self.stack)
        self._pages: dict[Tool, int] = {}

    def add_page(self, tool: Tool, widget: QWidget) -> None:
        self._pages[tool] = self.stack.addWidget(widget)

    def set_tool(self, tool: Tool) -> None:
        index = self._pages.get(tool)
        if index is not None:
            self.stack.setCurrentIndex(index)


class NewCanvasDialog(QDialog):
    """Diálogo de tamaño personalizado para un lienzo nuevo."""

    def __init__(self, parent=None, width: int = 1280, height: int = 720) -> None:
        super().__init__(parent)
        self.setWindowTitle("Nuevo lienzo")
        self.setModal(True)

        form = QFormLayout()
        form.setSpacing(10)
        self.width_spin = QSpinBox(self)
        self.width_spin.setRange(1, 20000)
        self.width_spin.setSuffix(" px")
        self.width_spin.setValue(width)
        self.height_spin = QSpinBox(self)
        self.height_spin.setRange(1, 20000)
        self.height_spin.setSuffix(" px")
        self.height_spin.setValue(height)
        form.addRow("Ancho", self.width_spin)
        form.addRow("Alto", self.height_spin)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Crear")
        buttons.button(QDialogButtonBox.StandardButton.Ok).setObjectName("AccentButton")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 14)
        layout.setSpacing(16)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def values(self) -> tuple[int, int]:
        return self.width_spin.value(), self.height_spin.value()


class UnsavedChangesDialog(QDialog):
    """Pregunta si guardar los cambios antes de cerrar o cambiar de proyecto."""

    SAVE = "save"
    DISCARD = "discard"
    CANCEL = "cancel"

    def __init__(self, parent=None, project_name: str = "Sin título") -> None:
        super().__init__(parent)
        self.choice = self.CANCEL
        self.setWindowTitle("Cambios sin guardar")
        self.setModal(True)
        self.setMinimumWidth(420)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 14)
        layout.setSpacing(12)

        title = QLabel("¿Guardar cambios antes de salir?", self)
        title.setObjectName("GuideTitle")
        layout.addWidget(title)

        message = QLabel(
            f"El proyecto «{project_name}» tiene cambios sin guardar (marcados con * "
            "en el título). Puedes guardarlos, descartarlos o seguir editando.",
            self,
        )
        message.setObjectName("MutedLabel")
        message.setWordWrap(True)
        layout.addWidget(message)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch(1)

        self.cancel_button = QPushButton("Cancelar", self)
        self.cancel_button.setObjectName("OptionButton")
        self.cancel_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.cancel_button.clicked.connect(self.choose_cancel)
        buttons.addWidget(self.cancel_button)

        self.discard_button = QPushButton("No guardar", self)
        self.discard_button.setObjectName("OptionButton")
        self.discard_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.discard_button.clicked.connect(self.choose_discard)
        buttons.addWidget(self.discard_button)

        self.save_button = QPushButton("Guardar", self)
        self.save_button.setObjectName("AccentButton")
        self.save_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.save_button.setDefault(True)
        self.save_button.clicked.connect(self.choose_save)
        buttons.addWidget(self.save_button)

        layout.addLayout(buttons)

    def choose_save(self) -> None:
        self.choice = self.SAVE
        self.accept()

    def choose_discard(self) -> None:
        self.choice = self.DISCARD
        self.accept()

    def choose_cancel(self) -> None:
        self.choice = self.CANCEL
        self.reject()


class RasterizeVectorDialog(QDialog):
    """Aviso rápido: una herramienta ráster necesita rasterizar la capa."""

    def __init__(self, parent=None, layer_name: str = "Trazado") -> None:
        super().__init__(parent)
        self.accepted_rasterize = False
        self.setWindowTitle("Capa vectorial")
        self.setModal(True)
        self.setMinimumWidth(430)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 14)
        layout.setSpacing(12)

        title = QLabel("¿Rasterizar capa vectorial para pintar sobre ella?", self)
        title.setObjectName("GuideTitle")
        title.setWordWrap(True)
        layout.addWidget(title)

        message = QLabel(
            f"«{layer_name}» es un trazado editable. El pincel, el borrador y el "
            "tampón necesitan píxeles: al rasterizarla perderá sus anclas y curvas "
            "Bézier, aunque conservará el aspecto, los estilos fx y la máscara.",
            self,
        )
        message.setObjectName("MutedLabel")
        message.setWordWrap(True)
        layout.addWidget(message)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch(1)
        cancel = QPushButton("Cancelar", self)
        cancel.setObjectName("OptionButton")
        cancel.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        rasterize = QPushButton("Rasterizar y pintar", self)
        rasterize.setObjectName("AccentButton")
        rasterize.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        rasterize.setDefault(True)
        rasterize.clicked.connect(self.choose_rasterize)
        buttons.addWidget(rasterize)
        layout.addLayout(buttons)

    def choose_rasterize(self) -> None:
        self.accepted_rasterize = True
        self.accept()


class NewGuideDialog(QDialog):
    """Crea una guía indicando orientación y posición exacta."""

    def __init__(self, parent=None, maximum: int = 20000) -> None:
        super().__init__(parent)
        self.setWindowTitle("Nueva guía")
        self.setModal(True)
        self.setMinimumWidth(320)

        form = QFormLayout()
        form.setSpacing(10)
        self.orientation_combo = QComboBox(self)
        self.orientation_combo.addItem("Horizontal (Y)", HORIZONTAL)
        self.orientation_combo.addItem("Vertical (X)", VERTICAL)
        self.position_spin = QDoubleSpinBox(self)
        self.position_spin.setRange(0.0, float(maximum))
        self.position_spin.setDecimals(1)
        self.position_spin.setSuffix(" px")
        form.addRow("Orientación", self.orientation_combo)
        form.addRow("Posición", self.position_spin)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Crear guía")
        buttons.button(QDialogButtonBox.StandardButton.Ok).setObjectName("AccentButton")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 14)
        layout.setSpacing(14)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def values(self) -> tuple[str, float]:
        return str(self.orientation_combo.currentData()), float(self.position_spin.value())


class MainWindow(QMainWindow):
    """Ventana principal: barras, herramientas, lienzo y capas."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1440, 900)
        self.setMinimumSize(1024, 640)

        self.document = Document(1280, 720, self)
        self.canvas = CanvasView(self.document, self)
        self.layers_panel = LayersPanel(self)
        self.paths_panel = PathsPanel(self)
        self.history_panel = HistoryPanel(self)
        self.properties_panel = PropertiesPanel(self.document, self)
        self.contextual_bar = ContextualBar(self.canvas)
        self.contextual_visible = True
        self._slot_buttons: list[ToolSlotButton] = []
        self._key_tools: dict[str, Tool] = {}
        self._color_previews: list[QWidget] = []
        self._tool_buttons: dict[Tool, ToolSlotButton] = {}
        self._shortcuts: list[QShortcut] = []
        self._project_path = None
        self._dirty = False
        # Puede desactivarse en automatización para cerrar sin diálogos modales.
        self.confirm_on_exit = True
        # Aviso de rasterizado de capas vectoriales (desactivable en pruebas).
        self.confirm_rasterize = True
        self._boolean_button_sets: list[dict[str, QToolButton]] = []

        self._build_menu()

        central = QWidget(self)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_top_bar())
        root.addWidget(self._build_options_bar())

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(self._build_tool_bar())
        body.addWidget(self.canvas, 1)
        body.addWidget(self._build_side_panel())
        root.addLayout(body, 1)
        self.setCentralWidget(central)

        self.layers_panel.set_document(self.document)
        self.paths_panel.set_document(self.document)
        self.history_panel.set_document(self.document)
        self._build_status_bar()
        self._build_shortcuts()
        self._connect_signals()

        self.set_tool(Tool.MOVE)
        self.canvas.set_rulers_visible(True)
        self._sync_view_actions()
        self._refresh_history_buttons()
        self._update_title()
        self.apply_workspace("Completo", announce=False)
        self.update_contextual_bar()
        self.canvas.installEventFilter(self)
        QTimer.singleShot(0, self._place_contextual)
        QTimer.singleShot(0, self.canvas.fit_to_canvas)

    def _build_side_panel(self) -> QTabWidget:
        """Pestañas Capas / Trazados en el lateral derecho."""
        tabs = QTabWidget(self)
        tabs.setObjectName("SideTabs")
        tabs.setFixedWidth(300)
        tabs.setDocumentMode(True)
        tabs.addTab(self.layers_panel, "Capas")
        tabs.addTab(self.properties_panel, "Propiedades")
        tabs.addTab(self.paths_panel, "Trazados")
        tabs.addTab(self.history_panel, "Historia")
        self.side_tabs = tabs
        return tabs

    # ------------------------------------------------------------- conexiones
    def _connect_signals(self) -> None:
        self.canvas.zoom_changed.connect(self._on_zoom_changed)
        self.canvas.colors_changed.connect(self._on_colors_changed)
        self.canvas.status_message.connect(lambda text: self.statusBar().showMessage(text, 2500))
        self.document.canvas_changed.connect(self._update_title)
        self.document.layers_changed.connect(self._update_title)
        self.document.history.changed.connect(self._refresh_history_buttons)
        self.document.active_layer_changed.connect(self._sync_text_options)
        self.document.active_layer_changed.connect(self._sync_clip_action)
        self.document.active_layer_changed.connect(self._sync_view_actions)
        self.document.active_layer_changed.connect(self.update_contextual_bar)
        self.document.active_layer_changed.connect(self.properties_panel.refresh)
        self.document.layers_changed.connect(self.properties_panel.refresh)
        self.document.layer_changed.connect(lambda _layer: self.properties_panel.refresh())
        self.document.guides_changed.connect(self._sync_view_actions)
        self.canvas.text_requested.connect(self._on_text_requested)
        self.canvas.text_edit_requested.connect(self.edit_text_layer)
        self.layers_panel.effects_requested.connect(self.open_effects_dialog)
        self.layers_panel.duplicate_requested.connect(self.duplicate_layer)
        self.layers_panel.flip_requested.connect(self.flip_layer)
        self.layers_panel.background_requested.connect(self.remove_background)
        self.layers_panel.mask_requested.connect(self.add_layer_mask)
        self.layers_panel.new_layer_requested.connect(self.add_blank_layer)
        self.history_panel.message.connect(
            lambda text: self.statusBar().showMessage(text, 2500)
        )
        self.document.selection_changed.connect(self.update_contextual_bar)
        self.document.layers_changed.connect(self.update_contextual_bar)
        self.document.history.changed.connect(self._mark_dirty)
        self.document.mask_changed.connect(self._on_mask_changed)
        self.canvas.vector_rasterize_requested.connect(self.on_vector_rasterize_requested)
        self.paths_panel.message.connect(
            lambda text: self.statusBar().showMessage(text, 2800)
        )
        self.paths_panel.changed.connect(self.layers_panel.refresh_controls)

    # ------------------------------------------------------------- barra superior
    def _build_top_bar(self) -> QFrame:
        bar = QFrame(self)
        bar.setObjectName("TopBar")
        bar.setFixedHeight(58)

        layout = QHBoxLayout(bar)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.setSpacing(10)

        brand = QLabel("CRANEO", bar)
        brand.setObjectName("Brand")
        accent = QLabel("STUDIO", bar)
        accent.setObjectName("BrandAccent")
        brand_box = QHBoxLayout()
        brand_box.setSpacing(5)
        brand_box.addWidget(brand)
        brand_box.addWidget(accent)
        layout.addLayout(brand_box)

        layout.addSpacing(10)
        separator = QFrame(bar)
        separator.setObjectName("VerticalSeparator")
        separator.setFixedWidth(1)
        separator.setFixedHeight(26)
        layout.addWidget(separator)
        layout.addSpacing(6)

        self.new_button = QToolButton(bar)
        self.new_button.setText("＋  Nuevo Lienzo")
        self.new_button.setMenu(self._new_canvas_menu())
        self.new_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.new_button.setObjectName("AccentButton")
        self.new_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.new_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.new_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.new_button.setToolTip("Crear un lienzo nuevo")
        layout.addWidget(self.new_button)

        self.import_button = QPushButton("Abrir / Importar imagen como capa", bar)
        self.import_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.import_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.import_button.setToolTip("Importa PNG, JPG o WEBP como capa independiente")
        self.import_button.clicked.connect(self.import_images)
        layout.addWidget(self.import_button)

        self.export_button = QPushButton("Exportar", bar)
        self.export_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.export_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.export_button.setToolTip("Exportar a PNG, JPG o WEBP (Ctrl+E)")
        self.export_button.clicked.connect(lambda: self.open_export_dialog())
        layout.addWidget(self.export_button)

        self.help_button = QToolButton(bar)
        self.help_button.setObjectName("HelpButton")
        self.help_button.setText("?")
        self.help_button.setFixedSize(30, 30)
        self.help_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.help_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.help_button.setToolTip("Guía de herramientas (F1)")
        self.help_button.clicked.connect(self.show_guide)
        layout.addWidget(self.help_button)

        self.tutorial_button = QPushButton("Tutorial", bar)
        self.tutorial_button.setObjectName("OptionButton")
        self.tutorial_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.tutorial_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.tutorial_button.setToolTip("Tutorial interactivo paso a paso (F2)")
        self.tutorial_button.clicked.connect(self.show_tutorial)
        layout.addWidget(self.tutorial_button)

        layout.addSpacing(8)
        workspace_label = QLabel("Espacio", bar)
        workspace_label.setObjectName("MutedLabel")
        layout.addWidget(workspace_label)
        self.workspace_combo = QComboBox(bar)
        self.workspace_combo.setObjectName("WorkspaceCombo")
        self.workspace_combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.workspace_combo.setFixedWidth(168)
        self.workspace_combo.setToolTip(
            "Espacio de trabajo: reordena y enfoca las pestañas del panel derecho"
        )
        self.workspace_combo.addItems(list(WORKSPACES)) 
        self.workspace_combo.currentTextChanged.connect(
            lambda name: self.apply_workspace(name)
        )
        layout.addWidget(self.workspace_combo)

        layout.addStretch(1)

        self.undo_button = QToolButton(bar)
        self.undo_button.setObjectName("UndoButton")
        self.undo_button.setText("↶")
        self.undo_button.setFixedSize(32, 30)
        self.undo_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.undo_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.undo_button.setToolTip("Deshacer (Ctrl+Z)")
        self.undo_button.clicked.connect(self.undo)
        layout.addWidget(self.undo_button)

        self.redo_button = QToolButton(bar)
        self.redo_button.setObjectName("UndoButton")
        self.redo_button.setText("↷")
        self.redo_button.setFixedSize(32, 30)
        self.redo_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.redo_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.redo_button.setToolTip("Rehacer (Ctrl+Y)")
        self.redo_button.clicked.connect(self.redo)
        layout.addWidget(self.redo_button)
        return bar

    def _build_menu(self) -> None:
        """Menús Archivo, Edición, Capa, Imagen y Ayuda con sus atajos."""
        bar = self.menuBar()
        bar.setNativeMenuBar(False)

        def add(menu: QMenu, text: str, shortcut: str, callback, tip: str = ""):
            action = QAction(text, self)
            if shortcut:
                action.setShortcut(QKeySequence(shortcut))
            if tip:
                action.setStatusTip(tip)
            action.triggered.connect(lambda _checked=False, cb=callback: cb())
            menu.addAction(action)
            return action

        file_menu = bar.addMenu("&Archivo")
        add(file_menu, "Nuevo lienzo…", "Ctrl+N", self._new_canvas_prompt)
        add(file_menu, "Abrir proyecto…", "Ctrl+O", self.open_project)
        file_menu.addSeparator()
        add(file_menu, "Guardar proyecto", "Ctrl+S", self.save_current_project)
        add(file_menu, "Guardar como…", "Ctrl+Shift+S", self.save_project_as)
        add(file_menu, "Exportar imagen…", "Ctrl+E", self.open_export_dialog)
        file_menu.addSeparator()
        add(file_menu, "Inicio / Recientes", "", self.show_start_screen)
        add(file_menu, "Salir", "Ctrl+Q", self.close)

        edit_menu = bar.addMenu("&Edición")
        add(edit_menu, "Deshacer", "", self.undo)
        add(edit_menu, "Rehacer", "", self.redo)
        edit_menu.addSeparator()
        add(edit_menu, "Copiar", "", self.copy_selection)
        add(edit_menu, "Pegar como capa", "", self.paste_selection)
        add(edit_menu, "Borrar selección", "", self.delete_selection)
        edit_menu.addSeparator()
        add(edit_menu, "Deseleccionar", "", self.deselect)
        add(edit_menu, "Invertir selección", "", self.invert_selection)

        layer_menu = bar.addMenu("Ca&pa")
        add(layer_menu, "Duplicar capa", "Ctrl+J", self.duplicate_layer)
        add(layer_menu, "Voltear horizontal", "", self.flip_horizontal)
        add(layer_menu, "Voltear vertical", "", self.flip_vertical)
        layer_menu.addSeparator()
        adjustment_menu = layer_menu.addMenu("Nueva capa de ajuste")
        for key, label in (
            ("levels", "Niveles"),
            ("brightness", "Brillo y contraste"),
            ("hue", "Tono y saturación"),
            ("curves", "Curvas"),
        ):
            action = adjustment_menu.addAction(label)
            action.triggered.connect(
                lambda _checked=False, mode=key: self.new_adjustment_layer(mode)
            )
        add(layer_menu, "Máscara de texto", "", self.text_to_mask)
        layer_menu.addSeparator()
        add(layer_menu, "Añadir máscara", "", self.add_layer_mask)
        add(layer_menu, "Quitar máscara", "", self.remove_layer_mask)
        add(layer_menu, "Invertir máscara", "", self.invert_layer_mask)
        add(layer_menu, "Editar máscara / imagen", "", self.toggle_mask_edit)
        layer_menu.addSeparator()
        add(layer_menu, "Quitar fondo…", "", self.remove_background)
        add(layer_menu, "Estilos de capa (fx)…", "", self.open_active_effects)
        layer_menu.addSeparator()
        add(layer_menu, "Combinar componentes del trazado", "", self.combine_components)
        add(layer_menu, "Rasterizar capa vectorial", "", self.rasterize_active_vector)
        add(layer_menu, "Trazado → Selección", "", self.path_to_selection)
        add(layer_menu, "Selección → Trazado", "", self.selection_to_path)
        layer_menu.addSeparator()
        self.action_clip = add(
            layer_menu, "Crear máscara de recorte", "Ctrl+Alt+G", self.toggle_clipping_mask
        )
        layer_menu.addSeparator()
        add(layer_menu, "Añadir mesa de trabajo", "", self.add_artboard)
        add(layer_menu, "Duplicar mesa de trabajo", "", self.duplicate_artboard)
        add(layer_menu, "Exportar mesa de trabajo…", "", self.export_current_artboard)

        image_menu = bar.addMenu("&Imagen")
        for mode, label in ADJUST_LABELS.items():
            if mode == "curves":
                continue
            add(
                image_menu,
                f"{label}…",
                "",
                lambda m=mode: self.open_adjustment(m),
            )

        view_menu = bar.addMenu("&Vista")
        self.action_rulers = add(view_menu, "Mostrar reglas", "Ctrl+R", self.toggle_rulers)
        self.action_guides = add(view_menu, "Mostrar guías", "Ctrl+;", self.toggle_guides)
        self.action_guide_lock = add(
            view_menu, "Bloquear guías", "", self.toggle_guide_lock
        )
        add(view_menu, "Nueva guía…", "", self.new_guide)
        add(
            view_menu,
            "Nueva guía desde forma/capa",
            "",
            self.guide_from_active_layer,
        )
        add(view_menu, "Borrar guías", "", self.clear_guides)
        view_menu.addSeparator()
        add(view_menu, "Rotar vista a la izquierda", "", lambda: self.rotate_view(-15))
        add(view_menu, "Rotar vista a la derecha", "", lambda: self.rotate_view(15))
        add(view_menu, "Restablecer rotación de vista", "", self.reset_view_rotation)
        view_menu.addSeparator()
        self.action_grid = add(
            view_menu, "Mostrar cuadrícula", "Ctrl+'", self.toggle_grid
        )
        self.action_snap = add(view_menu, "Ajustar (Snap)", "", self.toggle_snap)
        view_menu.addSeparator()
        self.action_contextual = add(
            view_menu,
            "Ocultar barra de tareas contextual",
            "",
            self.toggle_contextual_bar,
        )

        help_menu = bar.addMenu("A&yuda")
        add(help_menu, "Guía de herramientas", "F1", self.show_guide)
        add(help_menu, "Tutorial interactivo", "F2", self.show_tutorial)

    def _new_canvas_menu(self) -> QMenu:
        menu = QMenu(self)
        for label, width, height in PRESETS:
            action = menu.addAction(f"{label} — {width} × {height}")
            action.triggered.connect(
                lambda _checked=False, w=width, h=height: self.new_canvas(w, h)
            )
        menu.addSeparator()
        custom = menu.addAction("Tamaño personalizado…")
        custom.triggered.connect(self._custom_canvas)
        return menu

    # ---------------------------------------------------------- barra de opciones
    def _build_options_bar(self) -> OptionsBar:
        self.options_bar = OptionsBar(self)
        self.options_bar.add_page(Tool.MOVE, self._page_move())
        self.options_bar.add_page(Tool.HAND, self._page_hand())
        self.options_bar.add_page(Tool.ZOOM, self._page_zoom())
        self.options_bar.add_page(Tool.CROP, self._page_crop())
        self.options_bar.add_page(Tool.BRUSH, self._page_brush())
        self.options_bar.add_page(Tool.ERASER, self._page_eraser())
        self.options_bar.add_page(Tool.HEAL, self._page_heal())
        self.options_bar.add_page(Tool.BUCKET, self._page_bucket())
        self.options_bar.add_page(Tool.GRADIENT, self._page_gradient())
        self.options_bar.add_page(Tool.EYEDROPPER, self._page_eyedropper())
        self.options_bar.add_page(Tool.SELECT_RECT, self._page_selection())
        self.options_bar.add_page(Tool.SELECT_ELLIPSE, self._page_ellipse())
        self.options_bar.add_page(Tool.SELECT_MAGNETIC, self._page_magnetic())
        self.options_bar.add_page(Tool.PATCH, self._page_patch())
        self.options_bar.add_page(Tool.SPONGE, self._page_sponge())
        self.options_bar.add_page(Tool.SELECT_LASSO, self._page_selection())
        self.options_bar.add_page(Tool.SELECT_WAND, self._page_wand())
        self.options_bar.add_page(Tool.TEXT, self._page_text())
        self.options_bar.add_page(Tool.SHAPE, self._page_shape())
        self.options_bar.add_page(Tool.CLONE, self._page_clone())
        self.options_bar.add_page(Tool.DODGE, self._page_tone())
        self.options_bar.add_page(Tool.BLUR, self._page_soften())
        self.options_bar.add_page(Tool.SELECT_POLYGON, self._page_selection())
        self.options_bar.add_page(Tool.PEN, self._page_pen())
        self.options_bar.add_page(Tool.PATH_SELECT, self._page_path_select())
        return self.options_bar

    def _page(self) -> tuple[QWidget, QHBoxLayout]:
        page = QWidget(self)
        layout = QHBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        return page, layout

    def _hint(self, text: str) -> QLabel:
        label = QLabel(text, self)
        label.setObjectName("OptionHint")
        return label

    def _option_button(self, text: str, tooltip: str, callback) -> QPushButton:
        button = QPushButton(text, self)
        button.setObjectName("OptionButton")
        button.setToolTip(tooltip)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(callback)
        return button

    def _color_preview(self) -> QWidget:
        preview = ColorPreview(self.canvas.settings, self)
        self._color_previews.append(preview)
        return preview

    def _slider_group(
        self,
        label: str,
        minimum: int,
        maximum: int,
        value: int,
        setter,
        suffix: str,
        width: int = 96,
    ) -> QWidget:
        box = QWidget(self)
        layout = QHBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(7)

        name = QLabel(label, box)
        name.setObjectName("MutedLabel")
        slider = QSlider(Qt.Orientation.Horizontal, box)
        slider.setRange(minimum, maximum)
        slider.setValue(value)
        slider.setFixedWidth(width)
        slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        value_label = QLabel(f"{value}{suffix}", box)
        value_label.setObjectName("ValueLabel")
        value_label.setMinimumWidth(42)

        def on_change(new_value: int) -> None:
            value_label.setText(f"{new_value}{suffix}")
            setter(new_value)

        slider.valueChanged.connect(on_change)
        layout.addWidget(name)
        layout.addWidget(slider)
        layout.addWidget(value_label)
        return box

    def _page_move(self) -> QWidget:
        page, layout = self._page()
        layout.addWidget(
            self._hint(
                "Arrastra la capa · Shift+clic en el panel: multiselección · "
                "las guías rosas ajustan al lienzo, guías y capas"
            )
        )
        layout.addWidget(self._alignment_tools(page))
        layout.addWidget(self._transform_mode_group(page))
        layout.addWidget(self._option_button("Restablecer", "Volver a escala 1:1 y rotación 0", self._reset_transform))
        layout.addStretch(1)
        return page

    def _alignment_tools(self, page: QWidget) -> QWidget:
        """Botones de alineación y distribución para Mover y Selección directa."""
        box = QWidget(page)
        layout = QHBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        caption = QLabel("Alinear", box)
        caption.setObjectName("MutedLabel")
        layout.addWidget(caption)

        short = {
            "left": "Izq",
            "center_h": "Centro H",
            "right": "Der",
            "top": "Arr",
            "center_v": "Centro V",
            "bottom": "Abajo",
        }
        self.align_buttons: dict[str, QToolButton] = {}
        for mode, label in ALIGN_MODES:
            button = QToolButton(box)
            button.setText(short.get(mode, label))
            button.setToolTip(
                f"{label} · alinea la capa activa, las capas seleccionadas "
                "(Shift + clic) o los trazados"
            )
            button.setObjectName("OptionButton")
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFixedHeight(26)
            button.clicked.connect(lambda _checked=False, m=mode: self.align_selection(m))
            self.align_buttons[mode] = button
            layout.addWidget(button)

        separator = QFrame(box)
        separator.setObjectName("VerticalSeparator")
        separator.setFixedWidth(1)
        separator.setFixedHeight(20)
        layout.addWidget(separator)

        for axis, label in DISTRIBUTE_MODES:
            button = QToolButton(box)
            button.setText("Dist H" if axis == "horizontal" else "Dist V")
            button.setToolTip(label + " (3 o más capas o trazados)")
            button.setObjectName("OptionButton")
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFixedHeight(26)
            button.clicked.connect(
                lambda _checked=False, a=axis: self.distribute_selection(a)
            )
            layout.addWidget(button)
        return box

    def _page_hand(self) -> QWidget:
        page, layout = self._page()
        layout.addWidget(self._hint("Espacio + arrastrar desplaza la vista desde cualquier herramienta"))
        layout.addWidget(self._option_button("Ajustar a ventana", "Encajar el lienzo", self.canvas.fit_to_canvas))
        layout.addStretch(1)
        return page

    def _page_zoom(self) -> QWidget:
        page, layout = self._page()
        layout.addWidget(self._option_button("Acercar", "Zoom +", self.canvas.zoom_in))
        layout.addWidget(self._option_button("Alejar", "Zoom −", self.canvas.zoom_out))
        layout.addWidget(self._option_button("Ajustar a ventana", "Encajar el lienzo", self.canvas.fit_to_canvas))
        layout.addWidget(self._option_button("100%", "Tamaño real", lambda: self.canvas.set_zoom(1.0)))
        layout.addStretch(1)
        return page

    def _page_crop(self) -> QWidget:
        page, layout = self._page()
        layout.addWidget(self._hint("Arrastra un área sobre el lienzo y aplica el recorte"))
        layout.addWidget(self._option_button("Aplicar recorte", "Recortar (Enter)", self.canvas.apply_crop))
        layout.addWidget(self._option_button("Cancelar", "Cancelar recorte (Esc)", self.canvas.cancel_crop))
        layout.addStretch(1)
        return page

    def _page_brush(self) -> QWidget:
        page, layout = self._page()
        settings = self.canvas.settings
        layout.addWidget(
            self._slider_group(
                "Tamaño", 1, 200, settings.brush_size,
                self._set_brush_size, " px",
            )
        )
        layout.addWidget(
            self._slider_group(
                "Dureza", 0, 100, settings.brush_hardness,
                self._set_brush_hardness, " %",
            )
        )
        layout.addWidget(
            self._slider_group(
                "Opacidad", 1, 100, settings.brush_opacity,
                self._set_brush_opacity, " %",
            )
        )
        layout.addWidget(self._color_preview())
        layout.addStretch(1)
        return page

    def _page_eraser(self) -> QWidget:
        page, layout = self._page()
        settings = self.canvas.settings
        layout.addWidget(
            self._slider_group(
                "Tamaño", 1, 200, settings.eraser_size,
                self._set_eraser_size, " px",
            )
        )
        layout.addWidget(
            self._slider_group(
                "Dureza", 0, 100, settings.eraser_hardness,
                self._set_eraser_hardness, " %",
            )
        )
        layout.addWidget(
            self._slider_group(
                "Opacidad", 1, 100, settings.eraser_opacity,
                self._set_eraser_opacity, " %",
            )
        )
        layout.addStretch(1)
        return page

    def _page_heal(self) -> QWidget:
        page, layout = self._page()
        settings = self.canvas.settings
        layout.addWidget(
            self._hint(
                "Pinta sobre la imperfección: se rellena con los colores de alrededor · "
                "Alt captura color"
            )
        )
        layout.addWidget(
            self._slider_group(
                "Tamaño", 4, 200, int(settings.heal_size), self._set_heal_size, " px", 120
            )
        )
        layout.addStretch(1)
        return page

    def _page_bucket(self) -> QWidget:
        page, layout = self._page()
        layout.addWidget(
            self._slider_group(
                "Tolerancia", 0, 255, self.canvas.settings.tolerance,
                self._set_tolerance, "", 110,
            )
        )
        checkbox = QCheckBox("Rellenar toda la selección", page)
        checkbox.setChecked(self.canvas.settings.fill_whole_selection)
        checkbox.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        checkbox.toggled.connect(self._set_fill_selection)
        layout.addWidget(checkbox)
        layout.addWidget(self._color_preview())
        layout.addStretch(1)
        return page

    def _page_gradient(self) -> QWidget:
        page, layout = self._page()
        layout.addWidget(self._hint("Arrastra una línea: color frontal → color de fondo. Shift restringe a 45°."))
        self.gradient_kind_combo = QComboBox(page)
        self.gradient_kind_combo.addItem("Lineal", "linear")
        self.gradient_kind_combo.addItem("Radial", "radial")
        self.gradient_kind_combo.setCurrentIndex(
            max(0, self.gradient_kind_combo.findData(self.canvas.settings.gradient_kind))
        )
        self.gradient_kind_combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.gradient_kind_combo.currentIndexChanged.connect(self._set_gradient_kind)
        layout.addWidget(self.gradient_kind_combo)
        layout.addWidget(self._color_preview())
        layout.addStretch(1)
        return page

    def _page_eyedropper(self) -> QWidget:
        page, layout = self._page()
        layout.addWidget(self._hint("Clic para capturar el color (o Alt con el pincel y el borrador)."))
        layout.addWidget(self._color_preview())
        layout.addStretch(1)
        return page

    def _page_selection(self) -> QWidget:
        page, layout = self._page()
        layout.addWidget(self._hint("Selección activa: el pincel y el bote solo actúan dentro."))
        layout.addWidget(self._option_button("Invertir", "Invertir (Ctrl+Shift+I)", self.invert_selection))
        layout.addWidget(self._option_button("Deseleccionar", "Deseleccionar (Ctrl+D)", self.deselect))
        layout.addWidget(self._option_button("Borrar contenido", "Borrar selección (Supr)", self.delete_selection))
        layout.addStretch(1)
        return page

    def _page_wand(self) -> QWidget:
        page, layout = self._page()
        layout.addWidget(
            self._slider_group(
                "Tolerancia", 0, 255, self.canvas.settings.tolerance,
                self._set_tolerance, "", 110,
            )
        )
        layout.addWidget(self._option_button("Invertir", "Invertir (Ctrl+Shift+I)", self.invert_selection))
        layout.addWidget(self._option_button("Deseleccionar", "Deseleccionar (Ctrl+D)", self.deselect))
        layout.addStretch(1)
        return page

    def _page_text(self) -> QWidget:
        page, layout = self._page()
        settings = self.canvas.settings

        layout.addWidget(self._hint("Clic en el lienzo crea una capa de texto · doble clic la edita"))

        self.text_font_combo = QFontComboBox(page)
        self.text_font_combo.setMinimumWidth(160)
        self.text_font_combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.text_font_combo.setCurrentFont(QFont(settings.text_family))
        self.text_font_combo.currentFontChanged.connect(self._apply_text_options)
        layout.addWidget(self.text_font_combo)

        self.text_size_spin = QSpinBox(page)
        self.text_size_spin.setRange(4, 600)
        self.text_size_spin.setSuffix(" px")
        self.text_size_spin.setValue(int(settings.text_size))
        self.text_size_spin.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.text_size_spin.valueChanged.connect(self._apply_text_options)
        layout.addWidget(self.text_size_spin)

        self.text_bold_button = QToolButton(page)
        self.text_bold_button.setText("B")
        self.text_bold_button.setCheckable(True)
        self.text_bold_button.setChecked(bool(settings.text_bold))
        self.text_bold_button.setFixedSize(28, 26)
        self.text_bold_button.setToolTip("Negrita")
        self.text_bold_button.setStyleSheet("font-weight: 800;")
        self.text_bold_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.text_bold_button.toggled.connect(self._apply_text_options)
        layout.addWidget(self.text_bold_button)

        self.text_italic_button = QToolButton(page)
        self.text_italic_button.setText("I")
        self.text_italic_button.setCheckable(True)
        self.text_italic_button.setChecked(bool(settings.text_italic))
        self.text_italic_button.setFixedSize(28, 26)
        self.text_italic_button.setToolTip("Cursiva")
        self.text_italic_button.setStyleSheet("font-style: italic; font-weight: 600;")
        self.text_italic_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.text_italic_button.toggled.connect(self._apply_text_options)
        layout.addWidget(self.text_italic_button)

        self.text_align_combo = QComboBox(page)
        for key in ALIGNMENTS:
            self.text_align_combo.addItem(ALIGNMENT_LABELS[key], key)
        self.text_align_combo.setCurrentIndex(max(0, self.text_align_combo.findData(settings.text_align)))
        self.text_align_combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.text_align_combo.currentIndexChanged.connect(self._apply_text_options)
        layout.addWidget(self.text_align_combo)

        self.text_color_button = ColorButton(QColor(settings.text_color), page, "Color del texto")
        self.text_color_button.color_changed.connect(self._apply_text_options)
        layout.addWidget(self.text_color_button)

        self.text_curve_spin = QSpinBox(page)
        self.text_curve_spin.setRange(-100, 100)
        self.text_curve_spin.setValue(int(settings.text_curve))
        self.text_curve_spin.setPrefix("Curva ")
        self.text_curve_spin.setToolTip("Curvatura del texto en arco (-100 a 100)")
        self.text_curve_spin.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.text_curve_spin.valueChanged.connect(self._set_text_curve)
        layout.addWidget(self.text_curve_spin)

        self.text_tracking_spin = QSpinBox(page)
        self.text_tracking_spin.setRange(-30, 80)
        self.text_tracking_spin.setValue(int(settings.text_tracking))
        self.text_tracking_spin.setPrefix("Espaciado ")
        self.text_tracking_spin.setSuffix(" px")
        self.text_tracking_spin.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.text_tracking_spin.valueChanged.connect(self._set_text_tracking)
        layout.addWidget(self.text_tracking_spin)

        layout.addWidget(
            self._option_button("Editar texto…", "Editar la capa de texto activa", self._edit_active_text)
        )
        layout.addStretch(1)
        return page

    def _page_shape(self) -> QWidget:
        page, layout = self._page()
        settings = self.canvas.settings
        layout.addWidget(
            self._hint("Formas vectoriales editables · Shift: cuadrado/círculo o 45°")
        )

        self.shape_combo = QComboBox(page)
        for key, label in VECTOR_SHAPES:
            self.shape_combo.addItem(label, key)
        self.shape_combo.setCurrentIndex(max(0, self.shape_combo.findData(settings.shape_kind)))
        self.shape_combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.shape_combo.setMinimumWidth(120)
        self.shape_combo.currentIndexChanged.connect(self._set_shape_kind)
        layout.addWidget(self.shape_combo)

        self.shape_fill_check = QCheckBox("Relleno", page)
        self.shape_fill_check.setChecked(bool(settings.shape_fill_enabled))
        self.shape_fill_check.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.shape_fill_check.toggled.connect(self._set_shape_fill_enabled)
        layout.addWidget(self.shape_fill_check)

        self.shape_fill_button = ColorButton(QColor(settings.shape_fill), page, "Color de relleno")
        self.shape_fill_button.color_changed.connect(self._set_shape_fill)
        layout.addWidget(self.shape_fill_button)

        layout.addWidget(QLabel("Borde", page))
        self.shape_stroke_button = ColorButton(QColor(settings.shape_stroke), page, "Color del borde")
        self.shape_stroke_button.color_changed.connect(self._set_shape_stroke)
        layout.addWidget(self.shape_stroke_button)

        layout.addWidget(
            self._slider_group(
                "Grosor", 1, 40, int(settings.shape_width), self._set_shape_width, " px", 80
            )
        )
        layout.addWidget(
            self._slider_group(
                "Esquinas", 0, 120, int(settings.shape_radius), self._set_shape_radius, " px", 70
            )
        )
        layout.addWidget(
            self._slider_group(
                "Lados", 3, 16, int(settings.shape_sides), self._set_shape_sides, "", 60
            )
        )
        layout.addWidget(
            self._slider_group(
                "Puntas", 10, 100, int(settings.shape_star_ratio),
                self._set_shape_star_ratio, " %", 60,
            )
        )
        layout.addWidget(self._boolean_group(page, settings.vector_boolean))
        layout.addWidget(
            self._option_button(
                "Combinar componentes",
                "Fusiona los trazados en el resultado definitivo de las operaciones",
                self.combine_components,
            )
        )
        layout.addStretch(1)
        return page

    def _boolean_group(self, page: QWidget, current: str) -> QWidget:
        """Selector compacto de los 4 modos booleanos de Photoshop."""
        box = QWidget(page)
        layout = QHBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        label = QLabel("Forma:", box)
        label.setObjectName("MutedLabel")
        layout.addWidget(label)
        self.boolean_group = QButtonGroup(box)
        self.boolean_group.setExclusive(True)
        self.boolean_buttons: dict[str, QToolButton] = {}
        short = {
            "combine": "Combinar",
            "subtract": "Restar",
            "intersect": "Intersecar",
            "exclude": "Excluir",
        }
        for key, full_label in BOOLEAN_MODES:
            button = QToolButton(box)
            button.setText(short.get(key, full_label))
            button.setToolTip(full_label)
            button.setCheckable(True)
            button.setChecked(key == current)
            button.setObjectName("OptionButton")
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _checked=False, k=key: self._set_vector_boolean(k))
            self.boolean_group.addButton(button)
            self.boolean_buttons[key] = button
            layout.addWidget(button)
        self._boolean_button_sets.append(dict(self.boolean_buttons))
        return box

    def _page_pen(self) -> QWidget:
        page, layout = self._page()
        settings = self.canvas.settings
        layout.addWidget(
            self._hint(
                "Clic: vértice recto · clic + arrastrar: curva Bézier · clic en el "
                "primer nodo: cerrar · Enter: terminar · Esc: cancelar"
            )
        )
        self.pen_fill_button = ColorButton(QColor(settings.shape_fill), page, "Relleno del trazado")
        self.pen_fill_button.color_changed.connect(self._set_shape_fill)
        layout.addWidget(self.pen_fill_button)
        self.pen_stroke_button = ColorButton(QColor(settings.shape_stroke), page, "Contorno del trazado")
        self.pen_stroke_button.color_changed.connect(self._set_shape_stroke)
        layout.addWidget(self.pen_stroke_button)
        layout.addWidget(
            self._slider_group(
                "Grosor", 1, 40, int(settings.shape_width), self._set_shape_width, " px", 80
            )
        )
        layout.addWidget(self._boolean_group(page, settings.vector_boolean))
        layout.addWidget(
            self._option_button(
                "Combinar componentes",
                "Fusiona los trazados en el resultado definitivo",
                self.combine_components,
            )
        )
        layout.addStretch(1)
        return page

    def _page_path_select(self) -> QWidget:
        page, layout = self._page()
        layout.addWidget(
            self._hint(
                "Arrastra un trazado, un ancla o sus tiradores · el ajuste rosa "
                "alinea con el lienzo, guías y otras capas"
            )
        )
        layout.addWidget(self._alignment_tools(page))
        layout.addWidget(
            self._option_button(
                "Trazado → Selección",
                "Convierte el trazado activo en selección de píxeles",
                self.path_to_selection,
            )
        )
        layout.addWidget(
            self._option_button(
                "Selección → Trazado",
                "Crea un trazado desde la selección activa",
                self.selection_to_path,
            )
        )
        layout.addWidget(
            self._option_button(
                "Combinar componentes",
                "Fusiona los trazados en uno definitivo",
                self.combine_components,
            )
        )
        layout.addWidget(
            self._option_button(
                "Rasterizar capa",
                "Convierte la capa vectorial en píxeles",
                self.rasterize_active_vector,
            )
        )
        layout.addStretch(1)
        return page

    # ------------------------------------- herramientas profesionales (Fase 5)
    def _page_clone(self) -> QWidget:
        page, layout = self._page()
        settings = self.canvas.settings
        layout.addWidget(
            self._hint("Alt + clic fija el origen · arrastra para copiar esos píxeles")
        )
        layout.addWidget(
            self._slider_group(
                "Tamaño", 2, 200, settings.clone_size, self._set_clone_size, " px"
            )
        )
        layout.addWidget(
            self._slider_group(
                "Dureza", 0, 100, settings.clone_hardness, self._set_clone_hardness, " %"
            )
        )
        layout.addWidget(
            self._slider_group(
                "Opacidad", 1, 100, settings.clone_opacity, self._set_clone_opacity, " %"
            )
        )
        layout.addStretch(1)
        return page

    def _page_tone(self) -> QWidget:
        page, layout = self._page()
        settings = self.canvas.settings
        layout.addWidget(self._hint("Pincel suave de luz: aclara o da volumen con sombras"))
        self.tone_mode_combo = QComboBox(page)
        self.tone_mode_combo.addItem("Sobreexponer (aclarar)", "dodge")
        self.tone_mode_combo.addItem("Subexponer (oscurecer)", "burn")
        self.tone_mode_combo.setCurrentIndex(
            max(0, self.tone_mode_combo.findData(settings.tone_mode))
        )
        self.tone_mode_combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.tone_mode_combo.currentIndexChanged.connect(self._set_tone_mode)
        layout.addWidget(self.tone_mode_combo)
        layout.addWidget(
            self._slider_group(
                "Tamaño", 4, 240, settings.tone_size, self._set_tone_size, " px"
            )
        )
        layout.addWidget(
            self._slider_group(
                "Intensidad", 1, 100, settings.tone_amount, self._set_tone_amount, " %"
            )
        )
        layout.addStretch(1)
        return page

    def _page_soften(self) -> QWidget:
        page, layout = self._page()
        settings = self.canvas.settings
        layout.addWidget(self._hint("Suaviza bordes o resalta detalles solo donde pintas"))
        self.soften_mode_combo = QComboBox(page)
        self.soften_mode_combo.addItem("Desenfocar", "blur")
        self.soften_mode_combo.addItem("Enfocar", "sharpen")
        self.soften_mode_combo.setCurrentIndex(
            max(0, self.soften_mode_combo.findData(settings.soften_mode))
        )
        self.soften_mode_combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.soften_mode_combo.currentIndexChanged.connect(self._set_soften_mode)
        layout.addWidget(self.soften_mode_combo)
        layout.addWidget(
            self._slider_group(
                "Tamaño", 4, 240, settings.soften_size, self._set_soften_size, " px"
            )
        )
        layout.addWidget(
            self._slider_group(
                "Intensidad", 1, 100, settings.soften_strength, self._set_soften_strength, " %"
            )
        )
        layout.addStretch(1)
        return page

    # ---------------------------------------------------- barra de herramientas
    def _build_tool_bar(self) -> QScrollArea:
        scroll = QScrollArea(self)
        scroll.setObjectName("ToolBarScroll")
        scroll.setWidgetResizable(True)
        scroll.setFixedWidth(84)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        bar = QFrame(scroll)
        bar.setObjectName("ToolBar")
        layout = QVBoxLayout(bar)
        layout.setContentsMargins(7, 10, 7, 10)
        layout.setSpacing(4)

        self._slot_buttons = []
        self._tool_buttons = {}
        for group in TOOL_GROUPS:
            section = QLabel(TOOL_GROUP_SHORT.get(group.title, group.title.upper()), bar)
            section.setObjectName("ToolGroupLabel")
            section.setToolTip(group.title)
            section.setMaximumWidth(70)
            section.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            layout.addWidget(section)
            for slot in group.slots:
                entries = [
                    (tool, tool_icon(TOOL_META[tool][0]), TOOL_META[tool][1], TOOL_META[tool][2])
                    for tool in slot.tools
                ]
                button = ToolSlotButton(entries, bar)
                button.chosen.connect(self.set_tool)
                self._slot_buttons.append(button)
                for tool in slot.tools:
                    self._tool_buttons[tool] = button
                layout.addWidget(button)
            if group is not TOOL_GROUPS[-1]:
                divider = QFrame(bar)
                divider.setObjectName("ToolDivider")
                divider.setFixedHeight(1)
                layout.addWidget(divider)

        self._key_tools = {}
        for tool, _kind, _label, key in TOOLS:
            base = key.replace("⇧", "").strip().upper()
            self._key_tools.setdefault(base, tool)

        layout.addStretch(1)

        swatch_row = QHBoxLayout()
        swatch_row.setContentsMargins(0, 0, 0, 0)
        swatch_row.addStretch(1)
        self.swatches = ColorSwatches(self.canvas.settings, bar)
        self.swatches.colors_changed.connect(self._on_colors_changed)
        swatch_row.addWidget(self.swatches)
        swatch_row.addStretch(1)
        layout.addLayout(swatch_row)

        colors_box = QHBoxLayout()
        colors_box.setSpacing(4)
        colors_box.addStretch(1)
        swap = QToolButton(bar)
        swap.setText("⇄")
        swap.setFixedSize(22, 24)
        swap.setToolTip("Intercambiar color frontal y de fondo (X)")
        swap.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        swap.setCursor(Qt.CursorShape.PointingHandCursor)
        swap.clicked.connect(self.swap_colors)
        colors_box.addWidget(swap)

        reset = QToolButton(bar)
        reset.setText("D")
        reset.setFixedSize(22, 24)
        reset.setToolTip("Colores por defecto: negro / blanco (D)")
        reset.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        reset.setCursor(Qt.CursorShape.PointingHandCursor)
        reset.clicked.connect(self.reset_colors)
        colors_box.addWidget(reset)
        colors_box.addStretch(1)
        layout.addLayout(colors_box)

        scroll.setWidget(bar)
        return scroll

    def _build_status_bar(self) -> None:
        status = self.statusBar()
        status.setSizeGripEnabled(True)
        self.tool_hint_label = QLabel("", self)
        self.tool_hint_label.setObjectName("ToolHintLabel")
        self.tool_hint_label.setMinimumWidth(360)
        self.tool_hint_label.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        status.addPermanentWidget(self.tool_hint_label, 1)
        self.zoom_label = QLabel("100%", self)
        self.zoom_label.setContentsMargins(0, 0, 10, 0)
        status.addPermanentWidget(self.zoom_label)
        status.showMessage("Listo")

    def _build_shortcuts(self) -> None:
        tool_keys = (
            ("V", Tool.MOVE),
            ("H", Tool.HAND),
            ("Z", Tool.ZOOM),
            ("C", Tool.CROP),
            ("B", Tool.BRUSH),
            ("E", Tool.ERASER),
            ("J", Tool.HEAL),
            ("G", Tool.BUCKET),
            ("I", Tool.EYEDROPPER),
            ("M", Tool.SELECT_RECT),
            ("L", Tool.SELECT_LASSO),
            ("W", Tool.SELECT_WAND),
            ("T", Tool.TEXT),
            ("U", Tool.SHAPE),
            ("S", Tool.CLONE),
            ("O", Tool.DODGE),
            ("R", Tool.BLUR),
            ("P", Tool.PEN),
            ("A", Tool.PATH_SELECT),
        )
        for key, tool in tool_keys:
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.activated.connect(lambda t=tool: self.set_tool(t))
            self._shortcuts.append(shortcut)

        # Shift + tecla alterna entre las variantes de la ranura.
        for key in sorted(self._key_tools):
            shortcut = QShortcut(QKeySequence(f"Shift+{key}"), self)
            shortcut.activated.connect(lambda k=key: self.cycle_tool_shortcut(k))
            self._shortcuts.append(shortcut)

        actions = (
            ("Ctrl+Z", self.undo),
            ("Ctrl+Y", self.redo),
            ("Ctrl+Shift+Z", self.redo),
            ("Ctrl+D", self.deselect),
            ("Ctrl+Shift+I", self.invert_selection),
            ("Ctrl+C", self.copy_selection),
            ("Ctrl+V", self.paste_selection),
            ("Delete", self.delete_selection),
            ("Ctrl+T", self.begin_transform),
            ("X", self.swap_colors),
            ("D", self.reset_colors),
        )
        for key, callback in actions:
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.activated.connect(callback)
            self._shortcuts.append(shortcut)

    # --------------------------------------------------------------- opciones
    def _set_brush_size(self, value: int) -> None:
        self.canvas.settings.brush_size = value

    def _set_brush_hardness(self, value: int) -> None:
        self.canvas.settings.brush_hardness = value

    def _set_brush_opacity(self, value: int) -> None:
        self.canvas.settings.brush_opacity = value

    def _set_eraser_size(self, value: int) -> None:
        self.canvas.settings.eraser_size = value

    def _set_eraser_hardness(self, value: int) -> None:
        self.canvas.settings.eraser_hardness = value

    def _set_eraser_opacity(self, value: int) -> None:
        self.canvas.settings.eraser_opacity = value

    def _set_heal_size(self, value: int) -> None:
        self.canvas.settings.heal_size = int(value)

    def _set_clone_size(self, value: int) -> None:
        self.canvas.settings.clone_size = int(value)

    def _set_clone_hardness(self, value: int) -> None:
        self.canvas.settings.clone_hardness = int(value)

    def _set_clone_opacity(self, value: int) -> None:
        self.canvas.settings.clone_opacity = int(value)

    def _set_tone_mode(self, _index: int) -> None:
        mode = self.tone_mode_combo.currentData()
        if mode:
            self.canvas.settings.tone_mode = str(mode)

    def _set_tone_size(self, value: int) -> None:
        self.canvas.settings.tone_size = int(value)

    def _set_tone_amount(self, value: int) -> None:
        self.canvas.settings.tone_amount = int(value)

    def _set_soften_mode(self, _index: int) -> None:
        mode = self.soften_mode_combo.currentData()
        if mode:
            self.canvas.settings.soften_mode = str(mode)

    def _set_soften_size(self, value: int) -> None:
        self.canvas.settings.soften_size = int(value)

    def _set_soften_strength(self, value: int) -> None:
        self.canvas.settings.soften_strength = int(value)

    # ------------------------------------------------ opciones Fase 9
    def _transform_mode_group(self, page: QWidget) -> QWidget:
        box = QWidget(page)
        layout = QHBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        label = QLabel("Transformar", box)
        label.setObjectName("MutedLabel")
        layout.addWidget(label)
        self.transform_buttons: dict[str, QToolButton] = {}
        self.transform_group = QButtonGroup(box)
        self.transform_group.setExclusive(True)
        for mode, text in (
            ("free", "Libre"),
            ("skew", "Sesgar"),
            ("distort", "Distorsionar"),
            ("perspective", "Perspectiva"),
        ):
            button = QToolButton(box)
            button.setText(text)
            button.setCheckable(True)
            button.setChecked(mode == self.canvas.transform_mode())
            button.setObjectName("OptionButton")
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.clicked.connect(lambda _checked=False, m=mode: self._set_transform_mode(m))
            self.transform_group.addButton(button)
            self.transform_buttons[mode] = button
            layout.addWidget(button)
        return box

    def _set_transform_mode(self, mode: str) -> None:
        self.canvas.set_transform_mode(mode)
        if mode != "free":
            self.set_tool(Tool.MOVE)
        self.statusBar().showMessage(
            f"Transformación: {self.transform_buttons[mode].text()}" if mode in self.transform_buttons else mode,
            2200,
        )

    def _page_ellipse(self) -> QWidget:
        page, layout = self._page()
        layout.addWidget(
            self._hint("Marco elíptico: arrastra para un óvalo; Shift lo hace circular")
        )
        layout.addWidget(
            self._slider_group(
                "Suavizado", 0, 30, int(self.canvas.settings.selection_feather),
                self._set_selection_feather, " px", 90,
            )
        )
        layout.addWidget(self._option_button("Invertir", "Invertir selección", self.invert_selection))
        layout.addWidget(self._option_button("Deseleccionar", "Deseleccionar (Ctrl+D)", self.deselect))
        layout.addStretch(1)
        return page

    def _page_magnetic(self) -> QWidget:
        page, layout = self._page()
        layout.addWidget(
            self._hint("Lazo magnético: arrastra y se pega a los bordes de contraste")
        )
        layout.addWidget(self._option_button("Invertir", "Invertir selección", self.invert_selection))
        layout.addWidget(self._option_button("Deseleccionar", "Deseleccionar (Ctrl+D)", self.deselect))
        layout.addStretch(1)
        return page

    def _page_patch(self) -> QWidget:
        page, layout = self._page()
        layout.addWidget(
            self._hint("Parche: Alt + clic fija el origen; clic aplica el parche con luz igualada")
        )
        layout.addStretch(1)
        return page

    def _page_sponge(self) -> QWidget:
        page, layout = self._page()
        settings = self.canvas.settings
        layout.addWidget(self._hint("Esponja: satura o desatura con el pincel"))
        self.sponge_mode_combo = QComboBox(page)
        self.sponge_mode_combo.addItem("Saturar", "saturate")
        self.sponge_mode_combo.addItem("Desaturar", "desaturate")
        self.sponge_mode_combo.setCurrentIndex(
            max(0, self.sponge_mode_combo.findData(settings.sponge_mode))
        )
        self.sponge_mode_combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.sponge_mode_combo.currentIndexChanged.connect(self._set_sponge_mode)
        layout.addWidget(self.sponge_mode_combo)
        layout.addWidget(
            self._slider_group(
                "Tamaño", 4, 240, settings.sponge_size, self._set_sponge_size, " px"
            )
        )
        layout.addWidget(
            self._slider_group(
                "Flujo", 1, 100, settings.sponge_flow, self._set_sponge_flow, " %"
            )
        )
        layout.addStretch(1)
        return page

    def _set_selection_feather(self, value: int) -> None:
        self.canvas.settings.selection_feather = int(value)

    def _set_sponge_mode(self, _index: int) -> None:
        mode = self.sponge_mode_combo.currentData()
        if mode:
            self.canvas.settings.sponge_mode = str(mode)

    def _set_sponge_size(self, value: int) -> None:
        self.canvas.settings.sponge_size = int(value)

    def _set_sponge_flow(self, value: int) -> None:
        self.canvas.settings.sponge_flow = int(value)

    def _set_gradient_kind(self, _index: int) -> None:
        kind = self.gradient_kind_combo.currentData()
        if kind:
            self.canvas.settings.gradient_kind = str(kind)

    def _set_text_curve(self, value: int) -> None:
        self.canvas.settings.text_curve = int(value)
        self._apply_text_options()

    def _set_text_tracking(self, value: int) -> None:
        self.canvas.settings.text_tracking = int(value)
        self._apply_text_options()

    # ------------------------------------------------ acciones de Fase 9
    def begin_transform(self) -> None:
        """Ctrl+T: transformación libre de la capa activa."""
        if self.document.active_layer is None:
            self.statusBar().showMessage("Selecciona una capa para transformar", 2200)
            return
        self.set_tool(Tool.MOVE)
        self._set_transform_mode("free")

    def rotate_view(self, degrees: float) -> float:
        angle = self.canvas.rotate_view(degrees)
        self.statusBar().showMessage(f"Vista rotada: {angle:.0f}°", 2000)
        return angle

    def reset_view_rotation(self) -> None:
        self.canvas.reset_view_rotation()
        self.statusBar().showMessage("Rotación de vista restablecida", 2000)

    def new_adjustment_layer(self, adjustment: str = "brightness"):
        layer = self.document.add_adjustment_layer(adjustment)
        self.statusBar().showMessage(f"Capa de ajuste creada: {layer.name}", 2600)
        self.set_tool(Tool.MOVE)
        return layer

    def text_to_mask(self) -> bool:
        """Máscara de texto: selección con la forma de las letras de la capa activa."""
        layer = self.document.active_layer
        if layer is None or getattr(layer, "text", None) is None:
            self.statusBar().showMessage("Selecciona una capa de texto", 2400)
            return False
        origin = (
            int(round(layer.transform.x - layer.width / 2.0)),
            int(round(layer.transform.y - layer.height / 2.0)),
        )
        selection = selection_from_text(
            layer.text, self.document.width, self.document.height, origin
        )
        if selection.is_empty:
            self.statusBar().showMessage("La máscara de texto está vacía", 2400)
            return False
        self.document.set_selection(selection)
        self.statusBar().showMessage("Máscara de texto creada", 2400)
        return True

    def _set_tolerance(self, value: int) -> None:
        self.canvas.settings.tolerance = value

    def _set_fill_selection(self, checked: bool) -> None:
        self.canvas.settings.fill_whole_selection = checked

    # ------------------------------------------------------- opciones de formas
    def _set_shape_kind(self, _index: int) -> None:
        kind = self.shape_combo.currentData()
        if kind:
            self.canvas.settings.shape_kind = str(kind)

    def _set_shape_fill_enabled(self, checked: bool) -> None:
        self.canvas.settings.shape_fill_enabled = bool(checked)

    def _set_shape_fill(self, color: QColor) -> None:
        self.canvas.settings.shape_fill = QColor(color)

    def _set_shape_stroke(self, color: QColor) -> None:
        self.canvas.settings.shape_stroke = QColor(color)

    def _set_shape_width(self, value: int) -> None:
        self.canvas.settings.shape_width = int(value)

    def _set_shape_radius(self, value: int) -> None:
        self.canvas.settings.shape_radius = int(value)

    def _set_shape_sides(self, value: int) -> None:
        self.canvas.settings.shape_sides = int(value)

    def _set_shape_star_ratio(self, value: int) -> None:
        self.canvas.settings.shape_star_ratio = int(value)

    def _set_vector_boolean(self, mode: str) -> None:
        if mode not in BOOLEAN_LABELS:
            return
        self.canvas.settings.vector_boolean = mode
        for buttons in getattr(self, "_boolean_button_sets", []):
            button = buttons.get(mode)
            if button is not None:
                button.setChecked(True)
        self.statusBar().showMessage(
            f"Operación al añadir formas: {BOOLEAN_LABELS[mode]}", 2200
        )

    # ------------------------------------------------------- capas vectoriales
    def combine_components(self) -> int:
        count = self.paths_panel.combine_path()
        self.canvas.viewport().update()
        return count

    def path_to_selection(self) -> bool:
        return self.paths_panel.path_to_selection()

    def selection_to_path(self):
        return self.paths_panel.selection_to_path()

    def rasterize_active_vector(self) -> None:
        self.on_vector_rasterize_requested(self.document.active_layer)

    def on_vector_rasterize_requested(self, layer) -> None:
        """Pregunta si rasterizar la capa vectorial y la convierte si acepta."""
        if not isinstance(layer, VectorLayer):
            return
        if self.confirm_rasterize:
            dialog = RasterizeVectorDialog(self, layer.name)
            dialog.exec()
            if not dialog.accepted_rasterize:
                self.statusBar().showMessage(
                    "Pintar sobre vectoriales requiere rasterizar la capa", 3000
                )
                return
        if self.document.rasterize_vector_layer(layer) is not None:
            self.statusBar().showMessage(
                "Capa rasterizada · ya puedes pintar sobre ella", 4000
            )
            self.layers_panel.refresh_controls()
            self.canvas.viewport().update()

    # -------------------------------------------------------- opciones de texto
    def text_style(self) -> TextContent:
        """Estilo de texto actual de la barra de opciones."""
        color = self.text_color_button.color()
        family = self.text_font_combo.currentFont().family() or self.canvas.settings.text_family
        return TextContent(
            text="Texto",
            family=family,
            size=int(self.text_size_spin.value()),
            bold=self.text_bold_button.isChecked(),
            italic=self.text_italic_button.isChecked(),
            align=str(self.text_align_combo.currentData() or "left"),
            color=f"#{color.red():02x}{color.green():02x}{color.blue():02x}",
            curve=int(self.canvas.settings.text_curve),
            tracking=int(self.canvas.settings.text_tracking),
        )

    def _apply_text_options(self, *_args) -> None:
        if not hasattr(self, "text_font_combo"):
            return
        style = self.text_style()
        settings = self.canvas.settings
        settings.text_family = style.family
        settings.text_size = style.size
        settings.text_bold = style.bold
        settings.text_italic = style.italic
        settings.text_align = style.align
        settings.text_color = self.text_color_button.color()

        layer = self.document.active_layer
        if layer is not None and layer.text is not None:
            content = TextContent(
                text=layer.text.text,
                family=style.family,
                size=style.size,
                bold=style.bold,
                italic=style.italic,
                align=style.align,
                color=style.color,
                curve=style.curve,
                tracking=style.tracking,
            )
            if content != layer.text:
                self.document.set_text(layer, content, "Estilo de texto")

    def _sync_text_options(self, layer) -> None:
        if layer is None or layer.text is None or not hasattr(self, "text_font_combo"):
            return
        content = layer.text
        widgets = (
            self.text_font_combo,
            self.text_size_spin,
            self.text_bold_button,
            self.text_italic_button,
            self.text_align_combo,
            getattr(self, "text_curve_spin", None),
            getattr(self, "text_tracking_spin", None),
        )
        for widget in widgets:
            if widget is not None:
                widget.blockSignals(True)
        self.text_font_combo.setCurrentFont(QFont(content.family))
        self.text_size_spin.setValue(int(content.size))
        self.text_bold_button.setChecked(bool(content.bold))
        self.text_italic_button.setChecked(bool(content.italic))
        index = self.text_align_combo.findData(content.align)
        self.text_align_combo.setCurrentIndex(max(0, index))
        self.text_color_button.set_color(QColor(content.color))
        if getattr(self, "text_curve_spin", None) is not None:
            self.text_curve_spin.setValue(int(content.curve))
            self.text_tracking_spin.setValue(int(content.tracking))
        for widget in widgets:
            if widget is not None:
                widget.blockSignals(False)

    def _on_text_requested(self, point) -> None:
        dialog = TextDialog(self.text_style(), self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self.create_text_layer(dialog.content(), point.x(), point.y())

    def create_text_layer(self, content: TextContent, x: float, y: float):
        layer = self.document.add_text_layer(content, x, y)
        self.statusBar().showMessage(f"Texto creado: {layer.name}", 2500)
        return layer

    def edit_text_layer(self, layer) -> None:
        if layer is None or layer.text is None:
            return
        dialog = TextDialog(layer.text, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        if self.document.set_text(layer, dialog.content(), "Editar texto"):
            self.statusBar().showMessage("Texto actualizado", 2000)

    def _edit_active_text(self) -> None:
        layer = self.document.active_layer
        if layer is None or layer.text is None:
            self.statusBar().showMessage("Selecciona una capa de texto para editarla", 2500)
            return
        self.edit_text_layer(layer)

    # ----------------------------------------------------------- estilos de capa
    def open_effects_dialog(self, layer) -> None:
        if layer is None:
            return
        dialog = EffectsDialog(self.document, layer, self)
        dialog.exec()
        self.layers_panel.refresh_controls()
        self.canvas.viewport().update()

    def _on_colors_changed(self) -> None:
        self.swatches.update()
        for preview in self._color_previews:
            preview.update()

    def swap_colors(self) -> None:
        self.canvas.settings.swap_colors()
        self._on_colors_changed()

    def _reset_transform(self) -> None:
        layer = self.document.active_layer
        if layer is None:
            return
        self.document.begin_meta()
        self.document.update_transform(
            layer, rotation=0.0, scale_x=1.0, scale_y=1.0
        )
        self.document.commit_meta("Restablecer transformación")

    # --------------------------------------------------------------- historial
    def undo(self) -> None:
        label = self.document.history.undo_label
        if self.document.history.undo():
            self.statusBar().showMessage(f"Deshecho: {label}", 2000)
        else:
            self.statusBar().showMessage("No hay acciones para deshacer", 1500)

    def redo(self) -> None:
        label = self.document.history.redo_label
        if self.document.history.redo():
            self.statusBar().showMessage(f"Rehecho: {label}", 2000)
        else:
            self.statusBar().showMessage("No hay acciones para rehacer", 1500)

    def _refresh_history_buttons(self) -> None:
        history = self.document.history
        self.undo_button.setEnabled(history.can_undo)
        self.redo_button.setEnabled(history.can_redo)
        self.undo_button.setToolTip(
            f"Deshacer {history.undo_label} (Ctrl+Z)" if history.can_undo else "Deshacer (Ctrl+Z)"
        )
        self.redo_button.setToolTip(
            f"Rehacer {history.redo_label} (Ctrl+Y)" if history.can_redo else "Rehacer (Ctrl+Y)"
        )

    # --------------------------------------------------------------- selección
    def deselect(self) -> None:
        self.document.clear_selection()
        self.statusBar().showMessage("Selección eliminada", 1500)

    def invert_selection(self) -> None:
        self.document.invert_selection()
        self.statusBar().showMessage("Selección invertida", 1500)

    def delete_selection(self) -> None:
        layer = self.document.active_layer
        if isinstance(layer, VectorLayer) and self.document.selection is not None:
            self.on_vector_rasterize_requested(layer)
            return
        if self.document.delete_selection():
            self.statusBar().showMessage("Contenido seleccionado borrado", 1800)
        else:
            self.statusBar().showMessage("No hay selección activa que borrar", 1800)

    def copy_selection(self) -> None:
        if self.document.copy_selection():
            self.statusBar().showMessage("Área copiada", 1500)

    def paste_selection(self) -> None:
        layer = self.document.paste()
        if layer is not None:
            self.statusBar().showMessage("Pegado como capa nueva", 1800)
        else:
            self.statusBar().showMessage("No hay nada en el portapapeles", 1500)

    # ------------------------------------------------------------------- acciones
    def set_tool(self, tool: Tool) -> None:
        self.canvas.set_tool(tool)
        for slot in self._slot_buttons:
            if tool in slot.tools:
                slot.set_tool(tool)
            slot.set_checked(tool in slot.tools)
        if hasattr(self, "options_bar"):
            self.options_bar.set_tool(tool)
        if hasattr(self, "tool_hint_label"):
            self._refresh_tool_hint()
        self.update_contextual_bar()
        self.statusBar().showMessage(TOOL_HINTS.get(tool, ""))
        self.canvas.setFocus()

    # -------------------------------------------------- ranuras y espacios
    def _base_key(self, tool: Tool) -> str:
        meta = TOOL_META.get(tool)
        if meta is None:
            return ""
        return meta[2].replace("⇧", "").strip().upper()

    def cycle_tool_shortcut(self, key: str) -> None:
        """Shift + tecla: alterna las variantes de la ranura de esa familia."""
        key = key.upper()
        tool = self._key_tools.get(key)
        slot = slot_for(tool) if tool is not None else None
        if tool is None or slot is None:
            return
        current = self.canvas.tool
        if current in slot.tools:
            index = slot.tools.index(current)
            target = None
            # Si otra variante posterior comparte la tecla pulsada, salta a ella
            # (Shift+G -> Degradado); si no, avanza en el ciclo (Shift+B).
            for candidate in slot.tools[index + 1 :]:
                if self._base_key(candidate) == key:
                    target = candidate
                    break
            if target is None:
                target = slot.tools[(index + 1) % len(slot.tools)]
        else:
            target = SHIFT_TOOL_VARIANTS.get(key, slot.tools[0])
        self.set_tool(target)
        self.statusBar().showMessage(
            f"Herramienta: {TOOL_TIPS.get(target, target.value)}", 1800
        )

    def reset_colors(self) -> None:
        """D: vuelve a negro/blanco como en Photoshop."""
        settings = self.canvas.settings
        settings.foreground = QColor(20, 20, 20, 255)
        settings.background = QColor(255, 255, 255, 255)
        self._on_colors_changed()
        self.statusBar().showMessage("Colores por defecto: negro / blanco", 1800)

    def apply_workspace(self, name: str, announce: bool = True) -> bool:
        """Reordena y enfoca las pestañas laterales para el flujo elegido."""
        config = WORKSPACES.get(name)
        if config is None:
            return False
        self.current_workspace = name
        if hasattr(self, "side_tabs"):
            for attr in ("layers_panel", "properties_panel", "paths_panel", "history_panel"):
                widget = getattr(self, attr)
                index = self.side_tabs.indexOf(widget)
                if index >= 0:
                    self.side_tabs.removeTab(index)
            for attr in config["tabs"]:
                self.side_tabs.addTab(getattr(self, attr), TAB_LABELS[attr])
            self.side_tabs.setCurrentWidget(getattr(self, config["focus"]))
        if hasattr(self, "workspace_combo"):
            if self.workspace_combo.currentText() != name:
                self.workspace_combo.blockSignals(True)
                self.workspace_combo.setCurrentText(name)
                self.workspace_combo.blockSignals(False)
        self.contextual_visible = bool(config.get("contextual", True))
        self.contextual_bar.setVisible(self.contextual_visible and bool(self.contextual_bar._actions))
        if announce:
            self.statusBar().showMessage(f"Espacio de trabajo: {name}", 2600)
        return True

    # ------------------------------------------------ barra contextual
    def toggle_contextual_bar(self) -> None:
        self.contextual_visible = not self.contextual_visible
        self.action_contextual.setText(
            "Ocultar barra de tareas contextual"
            if self.contextual_visible
            else "Barra de tareas contextual"
        )
        self.update_contextual_bar()
        self.statusBar().showMessage(
            "Barra contextual visible" if self.contextual_visible else "Barra contextual oculta",
            2000,
        )

    def _place_contextual(self) -> None:
        self.contextual_bar.raise_()
        self.contextual_bar.reposition()

    def update_contextual_bar(self) -> None:
        """Elige las 3-4 acciones útiles según selección, capa y contenido."""
        bar = getattr(self, "contextual_bar", None)
        if bar is None:
            return
        document = self.document
        layer = document.active_layer
        actions: list[tuple[str, object, str]] = []
        if document.selection is not None:
            title = "Selección activa"
            actions = [
                ("Invertir selección", self.invert_selection, "Ctrl+Shift+I"),
                ("Rellenar", self.fill_selection, "Rellena la selección con el color frontal"),
                ("Recortar a selección", self.crop_to_selection, "Recorta el lienzo a la selección"),
                ("Deseleccionar", self.deselect, "Ctrl+D"),
            ]
        elif isinstance(layer, VectorLayer):
            title = f"Trazado · {layer.name}"
            actions = [
                ("Estilos fx…", lambda: self.open_effects_dialog(layer), "Contorno, sombra y resplandor"),
                ("Combinar formas", self.combine_components, "Fusiona los trazados"),
                ("Alinear al centro", lambda: self.align_selection("center_h"), "Centro horizontal del lienzo"),
                ("Exportar SVG…", self.export_svg_dialog, "Exportación vectorial"),
            ]
        elif layer is not None and layer.text is not None:
            title = f"Texto · {layer.name}"
            actions = [
                ("Editar texto", lambda: self.edit_text_layer(layer), "Vuelve a editar el texto"),
                ("Estilos fx…", lambda: self.open_effects_dialog(layer), "Contorno, sombra y resplandor"),
                ("Alinear al centro", lambda: self.align_selection("center_h"), "Centro horizontal del lienzo"),
                ("Exportar SVG…", self.export_svg_dialog, "Exporta el texto como vectores"),
            ]
        elif layer is not None:
            title = f"Capa · {layer.name}"
            actions = [
                ("Quitar fondo", self.remove_background, "Recorta el fondo de la capa activa"),
                ("Duplicar", self.duplicate_layer, "Ctrl+J"),
                ("Añadir máscara", self.add_layer_mask, "Máscara no destructiva"),
                ("fx", lambda: self.open_effects_dialog(layer), "Estilos de capa"),
            ]
        else:
            title = "Lienzo vacío"
            actions = [
                ("Nueva capa", self.add_blank_layer, "Capa transparente del tamaño del lienzo"),
                ("Importar imagen", self.import_images, "Abre una imagen como capa"),
            ]
        signature = (title, tuple(label for label, _cb, _tip in actions), self.contextual_visible)
        if signature == getattr(self, "_contextual_signature", None):
            bar.setVisible(self.contextual_visible)
            return
        self._contextual_signature = signature
        bar.set_actions(title, actions, self.contextual_visible)

    def _refresh_tool_hint(self) -> None:
        tool = self.canvas.tool
        hint = TOOL_HINTS.get(tool, "")
        modifiers = TOOL_MODIFIERS.get(tool, "")
        pressed = []
        active = QApplication.keyboardModifiers()
        if active & Qt.KeyboardModifier.ShiftModifier:
            pressed.append("Shift")
        if active & Qt.KeyboardModifier.AltModifier:
            pressed.append("Alt")
        text = hint
        if modifiers:
            text = f"{hint}   ·   {modifiers}"
        if pressed:
            text = f"{text}   ·   {'+'.join(pressed)} pulsado"
        self.tool_hint_label.setText(text)
        self.tool_hint_label.setToolTip(text)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj is self.canvas:
            if event.type() == QEvent.Type.Resize:
                self.contextual_bar.reposition()
            elif event.type() in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
                QTimer.singleShot(0, self._refresh_tool_hint)
        return super().eventFilter(obj, event)

    def new_canvas(self, width: int, height: int) -> None:
        if self.document.layers:
            answer = QMessageBox.question(
                self,
                "Nuevo lienzo",
                "Se descartarán las capas actuales. ¿Continuar?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self.document.new_canvas(width, height)
        self.canvas.fit_to_canvas()
        self.statusBar().showMessage(f"Lienzo nuevo de {width} × {height} px", 4000)

    def _custom_canvas(self) -> None:
        dialog = NewCanvasDialog(self, self.document.width, self.document.height)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            width, height = dialog.values()
            self.new_canvas(width, height)

    def import_images(self) -> None:
        patterns = " ".join(f"*{ext}" for ext in SUPPORTED_EXTENSIONS)
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Importar imagen como capa",
            "",
            f"Imágenes ({patterns})",
        )
        if not paths:
            return

        was_empty = not self.document.layers
        errors: list[str] = []
        added = 0
        for path in paths:
            try:
                self.document.import_image(path)
                added += 1
            except Exception as exc:  # noqa: BLE001 - se informa al usuario
                errors.append(f"{os.path.basename(path)}: {exc}")

        if errors:
            QMessageBox.warning(self, "No se pudieron importar", "\n".join(errors))
        if added:
            self.set_tool(Tool.MOVE)
            if was_empty:
                self.canvas.fit_to_canvas()
            self.statusBar().showMessage(f"{added} capa(s) importada(s)", 4000)

    # -------------------------------------------------------------------- estado
    def _on_zoom_changed(self, zoom: float) -> None:
        self.zoom_label.setText(f"{zoom * 100:.0f}%")

    def _update_title(self) -> None:
        name = self._project_path.stem if self._project_path else "Sin título"
        mark = "*" if self._dirty else ""
        self.setWindowTitle(
            f"{APP_NAME} — {name}{mark} — {self.document.width} × {self.document.height} px"
            f" · {len(self.document.layers)} capa(s)"
        )

    # ---------------------------------------------------------------- proyectos
    def _mark_dirty(self) -> None:
        if not self._dirty:
            self._dirty = True
            self._update_title()

    def _new_canvas_prompt(self) -> None:
        dialog = NewCanvasDialog(self, self.document.width, self.document.height)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            width, height = dialog.values()
            self.new_canvas(width, height)

    def save_current_project(self) -> bool:
        return self.save_project()

    def save_project(self, path=None, notify: bool = True) -> bool:
        """Guarda el proyecto editable `.craneo` (pide ruta si hace falta)."""
        target = Path(path) if path else self._project_path
        if target is None:
            return self.save_project_as()
        try:
            saved = write_project(self.document, target)
        except OSError as exc:
            QMessageBox.warning(self, "No se pudo guardar", str(exc))
            return False
        self._project_path = saved
        self._dirty = False
        recent_store.add_recent(saved)
        self._update_title()
        if notify:
            self.statusBar().showMessage(f"Proyecto guardado: {saved.name}", 4000)
        return True

    def save_project_as(self) -> bool:
        suggested = (
            str(self._project_path)
            if self._project_path
            else str(Path.home() / "mi-proyecto.craneo")
        )
        path, _ = QFileDialog.getSaveFileName(
            self, "Guardar proyecto", suggested, PROJECT_FILTER
        )
        if not path:
            return False
        return self.save_project(path)

    def open_project(self, path=None) -> bool:
        """Abre un proyecto `.craneo` completo, con capas, textos y fx."""
        if not path:
            path, _ = QFileDialog.getOpenFileName(
                self, "Abrir proyecto", "", PROJECT_FILTER
            )
            if not path:
                return False
        if not self.confirm_discard():
            return False
        try:
            data = read_project(path)
        except Exception as exc:  # noqa: BLE001 - se informa al usuario
            QMessageBox.warning(
                self,
                "No se pudo abrir",
                f"{Path(str(path)).name}: {exc}",
            )
            return False

        self.document.replace_content(
            data.width,
            data.height,
            data.layers,
            data.active_index,
            guides=data.guides,
            artboards=data.artboards,
            active_artboard=data.active_artboard,
        )
        self.document.set_grid_visible(data.grid_visible)
        self.document.set_grid_size(data.grid_size)
        self.document.set_snap_enabled(data.snap_enabled)
        self._sync_view_actions()
        self._project_path = Path(path)
        self._dirty = False
        recent_store.add_recent(self._project_path)
        self.canvas.fit_to_canvas()
        self.set_tool(Tool.MOVE)
        self.layers_panel.refresh_controls()
        self._update_title()
        self.statusBar().showMessage(f"Proyecto abierto: {data.name}", 4000)
        return True

    def open_export_dialog(
        self, artboard_index: int | None = None, initial_format: str | None = None
    ) -> bool:
        """Exporta el documento compuesto (o una mesa de trabajo) a imagen."""
        if not self.document.layers:
            self.statusBar().showMessage("Añade al menos una capa antes de exportar", 3000)
            return False
        stem = self._project_path.stem if self._project_path else "craneo"
        dialog = ExportDialog(
            self.document,
            self,
            stem,
            artboard_index=artboard_index,
            initial_format=initial_format,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return False
        self.statusBar().showMessage(f"Imagen exportada: {dialog.exported_path}", 5000)
        return True

    # ------------------------------------------ capa rápida y acciones (F8)
    def add_blank_layer(self):
        """Botón «Nueva capa vacía»: ráster transparente del tamaño del lienzo."""
        layer = self.document.add_blank_layer()
        self.statusBar().showMessage(f"Capa vacía creada: {layer.name}", 2500)
        self.canvas.setFocus()
        return layer

    def fill_selection(self) -> bool:
        """Rellena la selección con el color frontal (crea capa si hace falta)."""
        if self.document.selection is None:
            self.statusBar().showMessage("No hay selección que rellenar", 2200)
            return False
        color = self.canvas.settings.foreground_rgb()
        if self.document.fill_selection_with(color):
            self.statusBar().showMessage("Selección rellenada con el color frontal", 2200)
            return True
        self.statusBar().showMessage("No se pudo rellenar la selección", 2200)
        return False

    def crop_to_selection(self) -> bool:
        """Recorta el lienzo al rectángulo de la selección."""
        if self.document.crop_to_selection():
            self.canvas.fit_to_canvas()
            self.statusBar().showMessage("Lienzo recortado a la selección", 2200)
            return True
        self.statusBar().showMessage("Necesitas una selección activa para recortar", 2400)
        return False

    def export_svg_dialog(self) -> bool:
        return self.open_export_dialog(initial_format="SVG")

    # -------------------------------------- precisión geométrica (Fase 7)
    def _sync_view_actions(self) -> None:
        """Refleja el estado de reglas, guías, cuadrícula y ajuste en el menú."""
        if not hasattr(self, "action_rulers"):
            return
        rulers = self.canvas.rulers_visible()
        self.action_rulers.setText("Ocultar reglas" if rulers else "Mostrar reglas")
        guides = self.document.guides
        self.action_guides.setText(
            "Ocultar guías" if guides.visible else "Mostrar guías"
        )
        self.action_guide_lock.setText(
            "Desbloquear guías" if guides.locked else "Bloquear guías"
        )
        self.action_grid.setText(
            "Ocultar cuadrícula" if self.document.show_grid else "Mostrar cuadrícula"
        )
        self.action_snap.setText(
            "Desactivar ajuste (Snap)"
            if self.document.snap_enabled
            else "Ajustar (Snap)"
        )

    def toggle_rulers(self) -> None:
        visible = not self.canvas.rulers_visible()
        self.canvas.set_rulers_visible(visible)
        self._sync_view_actions()
        self.statusBar().showMessage(
            "Reglas visibles" if visible else "Reglas ocultas", 2200
        )

    def toggle_guides(self) -> None:
        visible = not self.document.guides.visible
        self.document.set_guides_visible(visible)
        self._sync_view_actions()
        self.statusBar().showMessage(
            f"Guías {'visibles' if visible else 'ocultas'} "
            f"({len(self.document.guides)})",
            2200,
        )

    def toggle_guide_lock(self) -> None:
        locked = not self.document.guides.locked
        self.document.set_guides_locked(locked)
        self._sync_view_actions()
        self.statusBar().showMessage(
            "Guías bloqueadas" if locked else "Guías desbloqueadas", 2200
        )

    def toggle_snap(self) -> None:
        enabled = not self.document.snap_enabled
        self.document.set_snap_enabled(enabled)
        self._sync_view_actions()
        self.statusBar().showMessage(
            "Ajuste magnético activado" if enabled else "Ajuste magnético desactivado",
            2200,
        )

    def toggle_grid(self) -> None:
        visible = not self.document.show_grid
        self.document.set_grid_visible(visible)
        self._sync_view_actions()
        self.statusBar().showMessage(
            "Cuadrícula visible" if visible else "Cuadrícula oculta", 2200
        )

    def new_guide(self) -> None:
        dialog = NewGuideDialog(self, max(self.document.width, self.document.height))
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        orientation, position = dialog.values()
        guide = self.document.add_guide(orientation, position)
        self._sync_view_actions()
        axis = "Y" if guide.orientation == HORIZONTAL else "X"
        self.statusBar().showMessage(
            f"Guía creada en {axis} = {guide.position:.0f} px"
            f" · total {len(self.document.guides)}",
            3000,
        )

    def guide_from_active_layer(self) -> None:
        layer = self.document.active_layer
        if layer is None:
            self.statusBar().showMessage("Selecciona una capa para crear su guía", 3000)
            return
        guide = self.document.guide_from_layer(layer)
        self._sync_view_actions()
        self.statusBar().showMessage(
            f"Guía desde '{layer.name}' en Y = {guide.position:.0f} px", 3000
        )

    def clear_guides(self) -> None:
        count = len(self.document.guides)
        self.document.clear_guides()
        self._sync_view_actions()
        self.statusBar().showMessage(
            f"{count} guía(s) eliminada(s)" if count else "No hay guías", 2200
        )

    def align_selection(self, mode: str) -> None:
        labels = dict(ALIGN_MODES)
        moved = self.document.align_selection(mode)
        message = (
            f"Alineado {labels.get(mode, mode).lower()}: {moved} capa(s)"
            if moved
            else "Ya estaba alineado o no hay selección"
        )
        self.statusBar().showMessage(message, 2600)
        self.canvas.clear_smart_guides()

    def distribute_selection(self, axis: str) -> None:
        labels = dict(DISTRIBUTE_MODES)
        moved = self.document.distribute_selection(axis)
        message = (
            f"{labels.get(axis, axis)}: {moved} capa(s)/trazado(s)"
            if moved
            else "Necesitas 3 capas o 3 trazados seleccionados"
        )
        self.statusBar().showMessage(message, 2600)

    def toggle_clipping_mask(self) -> None:
        layer = self.document.active_layer
        if layer is None:
            self.statusBar().showMessage("Selecciona una capa para recortar", 3000)
            return
        if not layer.clipped and not self.document.can_clip(layer):
            self.statusBar().showMessage(
                "Coloca una capa base debajo con contenido visible", 3200
            )
            return
        was_clipped = layer.clipped
        if not self.document.toggle_clipping_mask(layer):
            self.statusBar().showMessage("No se pudo crear la máscara de recorte", 3000)
            return
        self._sync_clip_action()
        self.layers_panel.refresh_controls()
        self.statusBar().showMessage(
            f"Máscara de recorte {'soltada' if was_clipped else 'creada'}: {layer.name}",
            3200,
        )

    def _sync_clip_action(self) -> None:
        if not hasattr(self, "action_clip"):
            return
        layer = self.document.active_layer
        self.action_clip.setText(
            "Soltar máscara de recorte"
            if layer is not None and layer.clipped
            else "Crear máscara de recorte"
        )

    def add_artboard(self) -> None:
        board = self.document.add_artboard()
        self.canvas.refresh_artboards()
        self.canvas.fit_to_canvas()
        self.statusBar().showMessage(
            f"Mesa de trabajo añadida: {board.name}", 3200
        )

    def duplicate_artboard(self) -> None:
        board = self.document.add_artboard(duplicate=True)
        self.canvas.refresh_artboards()
        self.canvas.fit_to_canvas()
        self.statusBar().showMessage(
            f"Mesa de trabajo duplicada: {board.name}", 3200
        )

    def export_current_artboard(self) -> bool:
        return self.open_export_dialog(
            artboard_index=self.document.active_artboard_index
        )

    # --------------------------------------------------------- inicio y ayuda
    def show_start_screen(self) -> None:
        dialog = StartDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.apply_start_action(dialog)

    def apply_start_action(self, dialog: StartDialog) -> None:
        """Aplica la decisión tomada en la pantalla de inicio."""
        if dialog.action == "open" and dialog.project_path:
            self.open_project(dialog.project_path)
        elif dialog.action == "new":
            self.new_canvas(*dialog.canvas_size)
        elif dialog.action == "tutorial":
            # Se abre cuando la ventana ya está visible (la pantalla de inicio
            # se ejecuta antes de mostrarla).
            QTimer.singleShot(0, self.show_tutorial)

    def show_guide(self) -> None:
        GuideDialog(self).exec()

    def show_tutorial(self) -> None:
        """Abre el tutorial interactivo guiado sobre su lienzo de práctica."""
        TutorialDialog(self).exec()

    # ------------------------------------------------- cambios sin guardar
    def ask_unsaved_changes(self) -> str:
        """Muestra el aviso de cambios sin guardar y devuelve la elección."""
        name = self._project_path.stem if self._project_path else "Sin título"
        dialog = UnsavedChangesDialog(self, name)
        dialog.exec()
        return dialog.choice

    def confirm_discard(self) -> bool:
        """Devuelve True si se puede cerrar o cambiar de proyecto."""
        if not self.confirm_on_exit or not self._dirty:
            return True
        choice = self.ask_unsaved_changes()
        if choice == UnsavedChangesDialog.CANCEL:
            self.statusBar().showMessage("Operación cancelada: cambios sin guardar", 3000)
            return False
        if choice == UnsavedChangesDialog.SAVE:
            return self.save_current_project()
        return True

    def closeEvent(self, event) -> None:  # noqa: N802
        if self.confirm_discard():
            event.accept()
        else:
            event.ignore()

    # -------------------------------------------------------------- capa rápida
    def duplicate_layer(self) -> None:
        layer = self.document.duplicate_layer()
        if layer is not None:
            self.statusBar().showMessage(f"Capa duplicada: {layer.name}", 2500)
        else:
            self.statusBar().showMessage("Selecciona una capa para duplicarla", 2500)

    def flip_layer(self, horizontal: bool = True) -> None:
        layer = self.document.active_layer
        if layer is None:
            self.statusBar().showMessage("Selecciona una capa para voltearla", 2500)
            return
        self.document.flip_layer(layer, bool(horizontal))
        self.statusBar().showMessage(
            "Capa volteada en horizontal" if horizontal else "Capa volteada en vertical",
            2000,
        )

    def flip_horizontal(self) -> None:
        self.flip_layer(True)

    def flip_vertical(self) -> None:
        self.flip_layer(False)

    def remove_background(self) -> None:
        layer = self.document.active_layer
        if layer is None:
            self.statusBar().showMessage("Selecciona una capa para quitar el fondo", 2500)
            return
        if isinstance(layer, VectorLayer):
            self.on_vector_rasterize_requested(layer)
            return
        dialog = BackgroundDialog(self.document, layer, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.statusBar().showMessage("Fondo eliminado de la capa", 3000)

    # --------------------------------------------------------- máscaras de capa
    def _on_mask_changed(self, _layer) -> None:
        self.layers_panel.refresh_controls()
        self.canvas.viewport().update()

    def add_layer_mask(self) -> None:
        layer = self.document.active_layer
        if layer is None:
            self.statusBar().showMessage("Selecciona una capa para enmascarar", 2500)
            return
        if layer.mask is not None:
            self.statusBar().showMessage("La capa ya tiene máscara", 2000)
            return
        if self.document.add_layer_mask(layer):
            self.set_tool(Tool.BRUSH)
            self.statusBar().showMessage(
                "Máscara añadida · pinta en negro para ocultar y en blanco para revelar",
                5000,
            )

    def remove_layer_mask(self) -> None:
        layer = self.document.active_layer
        if layer is None or layer.mask is None:
            self.statusBar().showMessage("La capa no tiene máscara", 2000)
            return
        if self.document.remove_layer_mask(layer):
            self.statusBar().showMessage("Máscara eliminada", 2500)

    def invert_layer_mask(self) -> None:
        layer = self.document.active_layer
        if layer is None or layer.mask is None:
            self.statusBar().showMessage("La capa no tiene máscara", 2000)
            return
        if self.document.invert_layer_mask(layer):
            self.statusBar().showMessage("Máscara invertida", 2500)

    def toggle_mask_edit(self) -> None:
        layer = self.document.active_layer
        if layer is None or layer.mask is None:
            self.statusBar().showMessage("La capa no tiene máscara", 2000)
            return
        editing = self.document.toggle_mask_edit(layer)
        self.layers_panel.refresh_controls()
        self.statusBar().showMessage(
            "Editando la máscara: negro oculta, blanco revela"
            if editing
            else "Editando la imagen de la capa",
            3000,
        )

    def open_active_effects(self) -> None:
        layer = self.document.active_layer
        if layer is None:
            self.statusBar().showMessage("Selecciona una capa para aplicar estilos", 2500)
            return
        self.open_effects_dialog(layer)

    # ------------------------------------------------------------------ ajustes
    def open_adjustment(self, mode: str) -> None:
        layer = self.document.active_layer
        if layer is None:
            self.statusBar().showMessage("Selecciona una capa para ajustarla", 2500)
            return
        if isinstance(layer, VectorLayer):
            # Los ajustes son de píxeles: se ofrece rasterizar antes.
            self.on_vector_rasterize_requested(layer)
            return
        dialog = AdjustDialog(self.document, layer, mode, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.statusBar().showMessage(f"Ajuste aplicado: {ADJUST_LABELS.get(mode, mode)}", 3000)

    # ----------------------------------------------------------------- eventos
    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Space:
            self.canvas.begin_space_pan()
            event.accept()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Space:
            self.canvas.end_space_pan()
            event.accept()
            return
        super().keyReleaseEvent(event)
