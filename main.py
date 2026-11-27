"""Craneo Studio — editor de imágenes y diseño gráfico ligero.

Punto de entrada de la aplicación: inicio y recientes, lienzo, capas, pintura,
selecciones, texto, formas, retoque, ajustes y exportación.
"""

from __future__ import annotations

import sys

from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import QApplication

from ui.app_icon import app_icon
from ui.main_window import STYLE_SHEET, MainWindow
from ui.start_dialog import StartDialog


def build_dark_palette() -> QPalette:
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor("#1e1e1e"))
    palette.setColor(QPalette.ColorRole.WindowText, QColor("#d8d8d8"))
    palette.setColor(QPalette.ColorRole.Base, QColor("#232323"))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor("#262626"))
    palette.setColor(QPalette.ColorRole.Text, QColor("#dcdcdc"))
    palette.setColor(QPalette.ColorRole.Button, QColor("#2b2b2b"))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor("#dcdcdc"))
    palette.setColor(QPalette.ColorRole.Highlight, QColor("#3b6ea5"))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor("#2b2b2b"))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor("#e0e0e0"))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor("#7a7a7a"))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor("#6b6b6b"))
    return palette


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv if argv is None else argv)
    app = QApplication(args)
    app.setApplicationName("Craneo Studio")
    app.setApplicationDisplayName("Craneo Studio")
    app.setStyle("Fusion")
    app.setPalette(build_dark_palette())
    app.setStyleSheet(STYLE_SHEET)

    icon = app_icon()
    if not icon.isNull():
        app.setWindowIcon(icon)

    skip_start = "--skip-start" in args
    start = None if skip_start else StartDialog()

    window = MainWindow()
    if start is not None:
        start.exec()
        window.apply_start_action(start)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
