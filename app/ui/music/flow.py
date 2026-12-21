"""Fluxo Music Edits: tela inicial → música e clipes → análise → montagem → ajuste → exportação.

Só encadeia o que o editor já faz (as regras ficam em ``use_cases.music_edits``). Cada passo
confere se o projeto ainda é o mesmo: trocar de projeto no meio encerra o fluxo. No fim, o
usuário fica no editor para ajustar; a exportação é a de sempre.
"""

import math
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, QTimer

from app.application.ports import UserPrompts
from app.application.use_cases import (
    ImportBatch,
    MontageRequest,
    ProjectDocument,
    Workspace,
    fills_by_default,
    montage_clips,
)
from app.application.use_cases import music_edits as rules
from app.application.use_cases.music_edits import Excerpt
from app.domain.project import FrameRate
from app.ui.music.controller import MusicController
from app.ui.music.montage import MontageController
from app.ui.screens.media_panel import MediaPanel
from app.ui.screens.start_screen import StartScreen

SONG_TITLE = "Music Edits: escolha a música"
CLIPS_TITLE = "Music Edits: escolha os clipes"
CANCELLED = (
    "Edit não montado: a música e os clipes estão no projeto. Monte quando quiser em "
    '"Montar nas batidas…" (menu da música na lista).'
)
QUEUED = "Esperando a análise em andamento terminar para analisar a música do edit…"
READY = (
    'Edit pronto: confira no preview, troque a ordem dos clipes em "Nova variação da '
    'montagem" (menu da música na lista) e exporte com Exportar.'
)

# (music_id, nome da música, [(media_id, nome)], preencher, duração da música em ms, janela)
#   -> (pedido, trecho) ou None
AskEdit = Callable[
    [str, str, list[tuple[str, str]], bool, int, QObject],
    tuple[MontageRequest, Excerpt] | None,
]


def ask_edit(music_id, song, clips, fill, song_ms, parent):
    from PySide6.QtWidgets import QDialog

    from app.ui.music.montage_dialog import MontageDialog

    dialog = MontageDialog(song, clips, fill, parent, song_ms=song_ms)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.request(music_id), dialog.excerpt()


class MusicEditsFlow(QObject):
    def __init__(
        self,
        start_screen: StartScreen,
        prompts: UserPrompts,
        workspace: Workspace,
        music: MusicController,
        montage: MontageController,
        panel: MediaPanel,
        *,
        frame_rate: Callable[[], FrameRate],
        import_paths: Callable[[list[Path], Callable[[ImportBatch], None]], bool],
        unavailable: Callable[[], str | None],
        ask: AskEdit = ask_edit,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._screen = start_screen
        self._prompts = prompts
        self._workspace = workspace
        self._music = music
        self._montage = montage
        self._panel = panel
        self._frame_rate = frame_rate
        self._import_paths = import_paths
        self._unavailable = unavailable
        self._ask = ask
        self._last_dir: Path | None = None
        self._waiting: tuple[ProjectDocument, str] | None = None  # análise em andamento
        self._queued: tuple[ProjectDocument, str] | None = None  # outra análise na frente
        start_screen.music_requested.connect(self.start)
        music.analyzed.connect(self._on_analyzed)
        music.ended.connect(self._on_analysis_ended)
        workspace.subscribe(self._on_document)
        self.refresh()

    def refresh(self) -> None:
        """Disponibilidade do cartão (ex.: FFmpeg ausente, exportação indisponível)."""
        self._screen.set_music(self._unavailable())

    def start(self) -> bool:
        if self._unavailable() is not None:
            return False
        songs = self._prompts.choose_media_files(self._last_dir, SONG_TITLE)
        if not songs:
            return False
        song = songs[0]
        self._last_dir = song.parent
        clips = [
            p for p in self._prompts.choose_media_files(self._last_dir, CLIPS_TITLE) if p != song
        ]
        if not clips:
            return False
        resolution = rules.VERTICAL if self._screen.music_vertical() else rules.HORIZONTAL
        if not self._workspace.new_project(
            rules.project_name_for(song), self._frame_rate(), resolution
        ):
            return False
        document = self._workspace.document

        def imported(_batch: ImportBatch) -> None:
            if self._workspace.document is document:
                self._imported(document, song)

        return self._import_paths([song, *clips], imported)

    def _imported(self, document: ProjectDocument, song: Path) -> None:
        project = document.project
        source = rules.media_at(project, song)
        if source is None or not montage_clips(project, source.media_id):
            self._panel.set_status(rules.NEEDS_SONG_AND_CLIPS)
            return
        if not source.info.audio:
            self._panel.set_status(rules.SONG_WITHOUT_SOUND)
            return
        if source.media_id in self._music.maps:  # do cache
            self._ask_later(document, source.media_id)
            return
        self._analyze(document, source.media_id)

    def _analyze(self, document: ProjectDocument, music_id: str) -> None:
        self._waiting = (document, music_id)
        if not self._music.analyze(music_id):  # outra análise em andamento: espera ela
            self._waiting = None
            self._queued = (document, music_id)
            self._panel.set_status(QUEUED)

    def _on_analyzed(self, media_id: str) -> None:
        waiting, self._waiting = self._waiting, None
        if waiting is not None and waiting[1] == media_id:
            self._ask_later(*waiting)

    def _on_analysis_ended(self) -> None:
        self._waiting = None  # falhou ou foi cancelada: o fluxo para (o aviso já apareceu)
        queued, self._queued = self._queued, None
        if queued is not None and queued[0] is self._workspace.document:
            QTimer.singleShot(0, lambda: self._analyze(*queued))

    def _on_document(self, document: ProjectDocument | None) -> None:
        if self._waiting is not None and self._waiting[0] is not document:
            self._waiting = None
        if self._queued is not None and self._queued[0] is not document:
            self._queued = None

    def _ask_later(self, document: ProjectDocument, music_id: str) -> None:
        # fora do retorno da tarefa: o diálogo é modal
        QTimer.singleShot(0, lambda: self._build(document, music_id))

    def _build(self, document: ProjectDocument, music_id: str) -> bool:
        if self._workspace.document is not document:
            return False
        project = document.project
        source = project.media_by_id.get(music_id)
        music = self._music.maps.get(music_id)
        if source is None or music is None:
            return False
        if not music.beats_ms:
            self._panel.set_status(rules.NO_BEATS_FOUND)
            return False
        clips = [(m, project.media_by_id[m].display_name) for m in montage_clips(project, music_id)]
        duration_ms = math.floor(source.info.duration * 1000)
        answer = self._ask(
            music_id,
            source.display_name,
            clips,
            fills_by_default(project),
            duration_ms,
            self._panel.window(),
        )
        if answer is None or self._workspace.document is not document:
            self._panel.set_status(CANCELLED)
            return False
        request, wanted = answer
        excerpt = rules.snap_excerpt(wanted, music, duration_ms)
        if not self._workspace.run_timeline(rules.place_song(source, excerpt, project.frame_rate)):
            return False

        def built(done: bool) -> None:
            if done and self._workspace.document is document:
                self._panel.set_status(f"{self._panel.status_label.text()} {READY}")

        return self._montage.run(request, built)
