"""Historial de deshacer/rehacer de Craneo Studio."""

from __future__ import annotations

import numpy as np
from PyQt6.QtCore import QObject, pyqtSignal


class Command:
    """Operación reversible del documento."""

    label = "Acción"

    def undo(self) -> None:
        raise NotImplementedError

    def redo(self) -> None:
        raise NotImplementedError


class PixelPatchCommand(Command):
    """Deshace un cambio de píxeles guardando solo el parche afectado."""

    def __init__(self, document, layer, rect, before, after, label: str = "Pintura") -> None:
        self.document = document
        self.layer = layer
        self.rect = tuple(int(value) for value in rect)
        self.before = np.array(before, dtype=np.uint8, copy=True)
        self.after = np.array(after, dtype=np.uint8, copy=True)
        self.label = label

    def _apply(self, patch: np.ndarray) -> None:
        x, y, width, height = self.rect
        self.layer.pixels[y : y + height, x : x + width] = patch
        self.document.notify_layer_pixels(self.layer)

    def undo(self) -> None:
        self._apply(self.before)

    def redo(self) -> None:
        self._apply(self.after)


class LayerContentCommand(Command):
    """Deshace un cambio de contenido completo (texto rasterizado o su tamaño)."""

    def __init__(
        self,
        document,
        layer,
        before_text,
        before_pixels,
        after_text,
        after_pixels,
        label: str = "Texto",
    ) -> None:
        self.document = document
        self.layer = layer
        self.before_text = before_text
        self.before_pixels = np.array(before_pixels, dtype=np.uint8, copy=True)
        self.after_text = after_text
        self.after_pixels = np.array(after_pixels, dtype=np.uint8, copy=True)
        self.label = label

    def _apply(self, text, pixels) -> None:
        self.layer.text = text
        self.layer.set_pixels(pixels)
        self.layer.name = text.label() if text is not None else self.layer.name
        self.document.notify_layer_pixels(self.layer)
        self.document.layer_changed.emit(self.layer)
        self.document.layers_changed.emit()

    def undo(self) -> None:
        self._apply(self.before_text, self.before_pixels)

    def redo(self) -> None:
        self._apply(self.after_text, self.after_pixels)


class MaskPatchCommand(Command):
    """Deshace un trazo pintado sobre la máscara de capa."""

    def __init__(self, document, layer, rect, before, after, label: str = "Máscara") -> None:
        self.document = document
        self.layer = layer
        self.rect = tuple(int(value) for value in rect)
        self.before = np.array(before, dtype=np.uint8, copy=True)
        self.after = np.array(after, dtype=np.uint8, copy=True)
        self.label = label

    def _apply(self, patch: np.ndarray) -> None:
        if self.layer.mask is None:
            return
        x, y, width, height = self.rect
        self.layer.mask[y : y + height, x : x + width] = patch
        self.document.notify_mask_changed(self.layer)

    def undo(self) -> None:
        self._apply(self.before)

    def redo(self) -> None:
        self._apply(self.after)


class MaskPresenceCommand(Command):
    """Deshace añadir, quitar o voltear la máscara completa de una capa."""

    def __init__(self, document, layer, before, after, label: str = "Máscara de capa") -> None:
        self.document = document
        self.layer = layer
        self.before = None if before is None else np.array(before, dtype=np.uint8, copy=True)
        self.after = None if after is None else np.array(after, dtype=np.uint8, copy=True)
        self.label = label

    def _apply(self, mask) -> None:
        self.layer.mask = None if mask is None else np.array(mask, dtype=np.uint8, copy=True)
        if self.layer.mask is None:
            self.layer.editing_mask = False
        self.document.notify_mask_changed(self.layer)

    def undo(self) -> None:
        self._apply(self.before)

    def redo(self) -> None:
        self._apply(self.after)


class MetaCommand(Command):
    """Deshace cambios de estructura/transformación usando estados del documento."""

    def __init__(self, document, before, after, label: str = "Cambio") -> None:
        self.document = document
        self.before = before
        self.after = after
        self.label = label

    def undo(self) -> None:
        self.document.apply_state(self.before)

    def redo(self) -> None:
        self.document.apply_state(self.after)


class UndoStack(QObject):
    """Pila ilimitada de comandos con notificación de cambios."""

    changed = pyqtSignal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._undo: list[Command] = []
        self._redo: list[Command] = []

    def push(self, command: Command) -> None:
        self._undo.append(command)
        self._redo.clear()
        self.changed.emit()

    def clear(self) -> None:
        self._undo.clear()
        self._redo.clear()
        self.changed.emit()

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    @property
    def undo_label(self) -> str:
        return self._undo[-1].label if self._undo else ""

    @property
    def redo_label(self) -> str:
        return self._redo[-1].label if self._redo else ""

    def undo(self) -> bool:
        if not self._undo:
            return False
        command = self._undo.pop()
        command.undo()
        self._redo.append(command)
        self.changed.emit()
        return True

    def redo(self) -> bool:
        if not self._redo:
            return False
        command = self._redo.pop()
        command.redo()
        self._undo.append(command)
        self.changed.emit()
        return True

    def __len__(self) -> int:
        return len(self._undo)

    # --------------------------------------------------- panel de Historia
    def states(self) -> list[str]:
        """Etiquetas de los estados aplicados, del más antiguo al actual."""
        return [command.label for command in self._undo]

    def entries(self) -> list[str]:
        """Todos los pasos (pasados y futuros), en orden cronológico."""
        return [command.label for command in self._undo] + [
            command.label for command in reversed(self._redo)
        ]

    def total(self) -> int:
        return len(self._undo) + len(self._redo)

    @property
    def position(self) -> int:
        """Número de acciones aplicadas (0 = estado inicial)."""
        return len(self._undo)

    def jump_to(self, index: int) -> bool:
        """Deshace o rehace hasta el estado `index` (0 = documento inicial)."""
        target = max(0, min(int(index), len(self._undo) + len(self._redo)))
        changed = False
        while len(self._undo) > target:
            changed = self.undo() or changed
        while len(self._undo) < target:
            changed = self.redo() or changed
        return changed
