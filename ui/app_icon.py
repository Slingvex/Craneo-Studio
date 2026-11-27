"""Recursos de la aplicación: icono de ventana y rutas válidas al empaquetar."""

from __future__ import annotations

import sys
from pathlib import Path

from PyQt6.QtGui import QIcon


def resource_path(relative: str) -> Path:
    """Devuelve la ruta de un recurso tanto en el código como en PyInstaller."""
    bundle = getattr(sys, "_MEIPASS", None)
    base = Path(bundle) if bundle else Path(__file__).resolve().parents[1]
    return base / relative


def app_icon() -> QIcon:
    """Icono de Craneo Studio (vacío si el archivo no está disponible)."""
    for name in ("assets/icon.ico", "assets/icon.png"):
        path = resource_path(name)
        if path.exists():
            icon = QIcon(str(path))
            if not icon.isNull():
                return icon
    return QIcon()
