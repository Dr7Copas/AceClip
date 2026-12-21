"""Batidas das músicas na timeline: traz os mapas guardados (sem analisar de novo), calcula
os quadros pela aplicação e abre o "Ajustar batidas" (com desfazer)."""

from collections.abc import Callable

from PySide6.QtCore import QObject

from app.application.use_cases import MusicAnalysis, Workspace, clip_beats
from app.application.use_cases.project_document import ProjectDocument
from app.domain.music import BeatCorrection, MusicMap
from app.ui.music.controller import MusicController
from app.ui.screens.media_panel import MediaPanel
from app.ui.timeline.widget import TimelineWidget

NEEDS_ANALYSIS = "Analise a música (menu da lista de mídia) antes de ajustar as batidas."

# (media_id, nome, mapa, correção atual, janela) -> correção escolhida ou None
AskCorrection = Callable[
    [str, str, MusicMap | None, BeatCorrection | None, QObject], BeatCorrection | None
]


def ask_correction(media_id, name, music, correction, parent) -> BeatCorrection | None:
    from PySide6.QtWidgets import QDialog

    from app.ui.music.correction_dialog import BeatCorrectionDialog

    dialog = BeatCorrectionDialog(media_id, name, music, correction, parent)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.correction()


class BeatsController(QObject):
    def __init__(
        self,
        music: MusicController,
        analysis: MusicAnalysis,
        workspace: Workspace,
        panel: MediaPanel,
        view: TimelineWidget,
        ask: AskCorrection = ask_correction,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._music = music
        self._analysis = analysis
        self._workspace = workspace
        self._panel = panel
        self._view = view
        self._ask = ask
        self._document: ProjectDocument | None = None
        self._checked: set[str] = set()  # mídias já procuradas no cache neste projeto
        music.analyzed.connect(lambda _media_id: self.refresh())
        panel.adjust_beats_requested.connect(self.adjust)
        workspace.subscribe(self._on_document_changed)

    def _on_document_changed(self, document: ProjectDocument | None) -> None:
        if document is not self._document:
            self._document = document
            self._checked.clear()
        if document is not None:
            self._load_cached(document)
        self.refresh()

    def _load_cached(self, document: ProjectDocument) -> None:
        """Mapas analisados antes (cache): abrir o projeto mostra as batidas sem esperar."""
        for source in document.project.media:
            if source.media_id in self._checked or not source.info.audio:
                continue
            self._checked.add(source.media_id)
            if source.media_id not in self._music.maps:
                music = self._analysis.cached(source)
                if music is not None:
                    self._music.maps[source.media_id] = music

    def refresh(self) -> None:
        document = self._workspace.document
        project = document.project if document is not None else None
        self._view.set_beats(clip_beats(project, self._music.maps) if project else {})

    def adjust(self, media_id: str) -> bool:
        document = self._workspace.document
        if document is None:
            return False
        source = document.project.media_by_id.get(media_id)
        if source is None:
            return False
        music = self._music.maps.get(media_id)
        correction = document.project.beat_correction(media_id)
        if music is None and correction is None:
            self._panel.set_status(NEEDS_ANALYSIS)
            return False
        chosen = self._ask(media_id, source.display_name, music, correction, self._view.window())
        if chosen is None or self._workspace.document is not document:
            return False
        return self._workspace.set_beat_correction(chosen)
