"""Lista de proyectos recientes de Craneo Studio (JSON en la carpeta de usuario)."""

from __future__ import annotations

import json
import os
from pathlib import Path

RECENT_LIMIT = 8


def default_recent_file() -> Path:
    """Ubicación del archivo de recientes (configuración del usuario)."""
    base = os.environ.get("APPDATA") or os.environ.get("XDG_CONFIG_HOME")
    root = Path(base) if base else Path.home() / ".config"
    return root / "CraneoStudio" / "recent.json"


def load_recent(path: str | Path | None = None) -> list[str]:
    """Proyectos recientes existentes, del más nuevo al más antiguo."""
    file_path = Path(path) if path is not None else default_recent_file()
    try:
        data = json.loads(file_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    entries = data.get("recent", []) if isinstance(data, dict) else data
    if not isinstance(entries, list):
        return []
    result: list[str] = []
    for entry in entries:
        if not isinstance(entry, str):
            continue
        if Path(entry).is_file() and entry not in result:
            result.append(entry)
    return result[:RECENT_LIMIT]


def add_recent(
    file_path: str | Path,
    path: str | Path | None = None,
    limit: int = RECENT_LIMIT,
) -> list[str]:
    """Añade (o sube al principio) un proyecto guardado en la lista."""
    resolved = str(Path(file_path).resolve())
    file_path_store = Path(path) if path is not None else default_recent_file()
    entries = [resolved]
    for entry in load_recent(file_path_store):
        if Path(entry).resolve() != Path(resolved):
            entries.append(entry)
    entries = entries[: max(1, int(limit))]
    try:
        file_path_store.parent.mkdir(parents=True, exist_ok=True)
        file_path_store.write_text(
            json.dumps({"recent": entries}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError:
        pass
    return entries


def remove_recent(file_path: str | Path, path: str | Path | None = None) -> list[str]:
    """Quita un proyecto de la lista de recientes."""
    store = Path(path) if path is not None else default_recent_file()
    target = Path(file_path).resolve()
    entries = [
        entry for entry in load_recent(store) if Path(entry).resolve() != target
    ]
    try:
        store.parent.mkdir(parents=True, exist_ok=True)
        store.write_text(
            json.dumps({"recent": entries}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError:
        pass
    return entries
