"""Itens que saem das listas (Mídia e Biblioteca) arrastados para a timeline."""

import json
from collections.abc import Callable

from PySide6.QtCore import QMimeData
from PySide6.QtWidgets import QListWidget

MEDIA_MIME = "application/x-aceclip-media"  # lista de media_id
LIBRARY_MIME = "application/x-aceclip-library"  # lista com um item_id


class DragList(QListWidget):
    """Lista de onde se arrasta; ``payload`` diz o que vai (vazio: não arrasta)."""

    def __init__(self, mime: str, payload: Callable[[], list[str]]) -> None:
        super().__init__()
        self._mime = mime
        self._payload = payload

    def allow_drag(self) -> None:
        """Chamar depois de ``setMovement``, que desliga o arraste."""
        self.setDragDropMode(QListWidget.DragDropMode.DragOnly)

    def startDrag(self, actions) -> None:
        if self._payload():
            super().startDrag(actions)

    def mimeData(self, _items) -> QMimeData:
        data = QMimeData()
        data.setData(self._mime, json.dumps(self._payload()).encode())
        return data


def dragged_ids(data: QMimeData, mime: str) -> list[str]:
    return [str(i) for i in json.loads(bytes(data.data(mime)))] if data.hasFormat(mime) else []
