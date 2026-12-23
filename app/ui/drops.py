"""Liga o arrastar e soltar: arquivos do Windows em qualquer lugar da janela (importa, ou abre um
``.aceclip``) e mídias, sons e arquivos na timeline. Uma soltura, um passo de desfazer."""

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import QWidget

from app.application.commands.drop import DropOnTimeline
from app.application.ports import UserPrompts
from app.application.use_cases import ImportBatch, Workspace
from app.application.use_cases.library import media_at
from app.ui.library.controller import LibraryController
from app.ui.media_import import MediaImportController
from app.ui.timeline.drops import TimelineDrops, local_files
from app.ui.timeline.panel import TimelinePanel

PROJECT_SUFFIX = ".aceclip"
NO_PROJECT = "Abra ou crie um projeto antes de soltar vídeos, fotos ou músicas."
BUSY = "Espere a importação atual terminar e solte de novo."


class DropController(QObject):
    def __init__(
        self,
        window: QWidget,
        workspace: Workspace,
        importing: MediaImportController,
        library: LibraryController,
        panel: TimelinePanel,
        prompts: UserPrompts,
        *,
        open_project: Callable[[Path], object],
        photo_frames: Callable[[], int],
    ) -> None:
        super().__init__(window)
        self._window = window
        self._workspace = workspace
        self._importing = importing
        self._library = library
        self._panel = panel
        self._prompts = prompts
        self._open_project = open_project
        self._photo_frames = photo_frames
        self.timeline = TimelineDrops(panel.view, photo_frames)
        self.timeline.media_dropped.connect(self.place_media)
        self.timeline.library_dropped.connect(self.place_library_item)
        self.timeline.files_dropped.connect(self.place_files)
        library.set_place_at(lambda media_id, where: self.place_media([media_id], *where))
        window.setAcceptDrops(True)
        window.installEventFilter(self)

    def eventFilter(self, _window: QObject, event: QEvent) -> bool:
        kind = event.type()
        if kind in (QEvent.Type.DragEnter, QEvent.Type.DragMove, QEvent.Type.Drop):
            files = local_files(event.mimeData())
            if not files:
                event.ignore()
                return True
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
            if kind == QEvent.Type.Drop:
                QTimer.singleShot(0, self, lambda: self.receive(files))
            return True
        return False

    def receive(self, files: list[Path]) -> None:
        """Soltados fora da timeline: um projeto abre; o resto entra na aba Mídia."""
        media = self._media_of(files)
        if media:
            self._import(media, None)

    def place_media(self, media_ids: list[str], frame: int, track_id: str | None) -> None:
        self._workspace.run_timeline(
            DropOnTimeline(tuple(media_ids), frame, track_id, self._photo_frames())
        )

    def place_library_item(self, item_id: str, frame: int, track_id: str | None) -> None:
        self._panel.view.set_playhead(frame)  # a janela da sobreposição começa no cursor
        self._library.place(item_id, (frame, track_id))

    def place_files(self, files: list[Path], frame: int, track_id: str | None) -> None:
        media = self._media_of(files)
        document = self._workspace.document
        if not media or document is None:
            return

        def imported(_batch: ImportBatch) -> None:
            found = [media_at(document.project, path) for path in media]
            ids = [source.media_id for source in found if source is not None]
            if ids and self._workspace.document is document:
                self.place_media(ids, frame, track_id)

        self._import(media, imported)

    def _media_of(self, files: list[Path]) -> list[Path]:
        projects = [path for path in files if path.suffix.lower() == PROJECT_SUFFIX]
        if projects:  # um projeto por vez; as mídias junto dele não têm para onde ir
            self._open_project(projects[0])
            return []
        return files

    def _import(self, files: list[Path], on_done: Callable[[ImportBatch], None] | None) -> None:
        if self._workspace.document is None:
            self._prompts.show_error("Importar mídia", NO_PROJECT)
        elif not self._importing.import_paths(files, on_done):
            importer = self._importing.importer
            reason = BUSY if importer.available else importer.unavailable_reason
            self._prompts.show_error("Importar mídia", reason)
