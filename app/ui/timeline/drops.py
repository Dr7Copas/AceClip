"""Soltar na timeline: mídias do projeto, itens da Biblioteca e arquivos do Windows.

Só mostra onde vai cair e avisa o que foi soltado; quem edita é o comando ``DropOnTimeline``."""

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QEvent, QMimeData, QObject, Qt, QTimer, Signal

from app.application.commands.drop import DropOnTimeline
from app.domain.timeline import TimelineError
from app.ui.drag_items import LIBRARY_MIME, MEDIA_MIME, dragged_ids
from app.ui.timeline.widget import TimelineWidget


def local_files(data: QMimeData) -> list[Path]:
    """Os arquivos arrastados do Windows (pastas e endereços da internet não contam)."""
    paths = [Path(url.toLocalFile()) for url in data.urls() if url.isLocalFile()]
    return [path for path in paths if path.is_file()]


class TimelineDrops(QObject):
    # (o que foi soltado, quadro, trilha sob o mouse ou None)
    media_dropped = Signal(list, int, object)
    library_dropped = Signal(str, int, object)
    files_dropped = Signal(list, int, object)

    def __init__(self, view: TimelineWidget, photo_frames: Callable[[], int]) -> None:
        super().__init__(view)
        self._view = view
        self._photo_frames = photo_frames
        view.setAcceptDrops(True)
        view.installEventFilter(self)

    def eventFilter(self, _view: QObject, event: QEvent) -> bool:
        kind = event.type()
        if kind in (QEvent.Type.DragEnter, QEvent.Type.DragMove):
            self._show(event)
            return True
        if kind == QEvent.Type.DragLeave:
            self._view.clear_drop()
            return True
        if kind == QEvent.Type.Drop:
            self._drop(event)
            return True
        return False

    def _place(self, event) -> tuple[int, str | None]:
        position = event.position().toPoint()
        frame = self._view.drop_frame(position.x(), event.modifiers())
        return frame, self._view.track_id_at(position.y())

    def _show(self, event) -> None:
        data = event.mimeData()
        known = data.hasFormat(MEDIA_MIME) or data.hasFormat(LIBRARY_MIME)
        if self._view.project is None or not (known or local_files(data)):
            event.ignore()
            return
        frame, track_id = self._place(event)
        preview = None
        ids = dragged_ids(data, MEDIA_MIME)
        if ids:
            command = DropOnTimeline(tuple(ids), frame, track_id, self._photo_frames())
            try:
                preview = command.apply(self._view.project)
            except TimelineError:
                preview = None  # ao soltar, o motivo aparece
        self._view.show_drop(preview, frame)
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()

    def _drop(self, event) -> None:
        data = event.mimeData()
        self._view.clear_drop()
        if self._view.project is None:
            event.ignore()
            return
        frame, track_id = self._place(event)
        media, items = dragged_ids(data, MEDIA_MIME), dragged_ids(data, LIBRARY_MIME)
        files = local_files(data)
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()
        # depois do gesto: uma janela aberta aqui dentro travaria o programa de origem
        if media:
            later = lambda: self.media_dropped.emit(media, frame, track_id)  # noqa: E731
        elif items:
            later = lambda: self.library_dropped.emit(items[0], frame, track_id)  # noqa: E731
        elif files:
            later = lambda: self.files_dropped.emit(files, frame, track_id)  # noqa: E731
        else:
            return
        QTimer.singleShot(0, self, later)
