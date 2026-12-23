"""Músicas com as batidas à mostra neste projeto: desenha na timeline e entrega os quadros às
outras janelas. Nada aparece sem passar pelo botão "Batidas…"; ao trocar de projeto, some."""

from collections.abc import Mapping

from PySide6.QtCore import QObject

from app.application.use_cases import Workspace
from app.application.use_cases.beats import SongBeats, all_beats, clip_beats
from app.domain.music import BeatCorrection
from app.ui.timeline.widget import TimelineWidget


class BeatSession(QObject):
    def __init__(self, workspace: Workspace, view: TimelineWidget, parent: QObject) -> None:
        super().__init__(parent)
        self.songs: dict[str, SongBeats] = {}  # por mídia
        self._workspace = workspace
        self._view = view
        self._document = None
        workspace.subscribe(self._document_changed)

    def frames(self) -> tuple[int, ...]:
        """Quadros das batidas escolhidas na timeline de agora."""
        document = self._workspace.document
        return all_beats(clip_beats(document.project, self.songs)) if document else ()

    def show(
        self, songs: Mapping[str, SongBeats], trying: BeatCorrection | None = None
    ) -> tuple[int, ...]:
        """Desenha uma escolha ainda não aplicada; ``refresh`` volta ao que vale."""
        document = self._workspace.document
        found = clip_beats(document.project, songs, trying) if document and songs else {}
        self._view.set_beats(found)
        return all_beats(found)

    def refresh(self) -> None:
        self.show(self.songs)

    def hide(self) -> None:
        self.songs = {}
        self.refresh()

    def _document_changed(self, document) -> None:
        if document is not self._document:
            self._document = document
            self.songs = {}
        self.refresh()
