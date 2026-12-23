"""Modo vertical (antes "Gameplay Clips"): tela inicial → gravação → análise → escolha → exportação.

Só encadeia o que o editor já faz (as regras ficam em ``use_cases.gameplay_clips``). Cada
passo confere se o projeto ainda é o mesmo: trocar de projeto no meio encerra o fluxo.
"""

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject

from app.application.ports import UserPrompts
from app.application.use_cases import ImportBatch, Workspace, gameplay_clips
from app.domain.project import FrameRate
from app.ui.captions import CaptionsController
from app.ui.highlights.controller import HighlightsController
from app.ui.screens.start_screen import StartScreen


class GameplayFlow(QObject):
    def __init__(
        self,
        start_screen: StartScreen,
        prompts: UserPrompts,
        workspace: Workspace,
        highlights: HighlightsController,
        captions: CaptionsController,
        *,
        frame_rate: Callable[[], FrameRate],
        import_paths: Callable[[list[Path], Callable[[ImportBatch], None]], bool],
        open_highlights: Callable[[str], None],
        export: Callable[[Path], None],
        unavailable: Callable[[], str | None],
        model_missing: Callable[[], bool],
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._screen = start_screen
        self._prompts = prompts
        self._workspace = workspace
        self._highlights = highlights
        self._captions = captions
        self._frame_rate = frame_rate
        self._import_paths = import_paths
        self._open_highlights = open_highlights
        self._export = export
        self._unavailable = unavailable
        self._model_missing = model_missing
        self._last_dir: Path | None = None
        start_screen.gameplay_requested.connect(self.start)
        highlights.clip_created.connect(self.finish_clip)
        self.refresh()

    def refresh(self) -> None:
        """Disponibilidade do cartão (ex.: depois de instalar o modelo)."""
        reason = self._unavailable()
        self._screen.set_gameplay(reason, reason is not None and self._model_missing())

    def start(self) -> bool:
        if self._unavailable() is not None:
            return False
        paths = self._prompts.choose_media_files(self._last_dir)
        if not paths:
            return False
        recording = paths[0]  # o fluxo é de uma gravação; as outras podem vir depois
        self._last_dir = recording.parent
        name = gameplay_clips.project_name_for(recording)
        resolution = gameplay_clips.GAMEPLAY_RESOLUTION
        if not self._workspace.new_project(name, self._frame_rate(), resolution):
            return False
        document = self._workspace.document

        def imported(_batch: ImportBatch) -> None:
            if self._workspace.document is not document:
                return
            source = gameplay_clips.recording_in(document.project, recording)
            if source is not None and source.info.is_photo:  # "Todos os arquivos" deixa escolher
                self._prompts.show_error(
                    "Modo vertical", f"{source.display_name} é uma foto: escolha um vídeo."
                )
            elif source is not None:  # se a leitura falhou, o erro já foi mostrado
                self._open_highlights(source.media_id)
                self._highlights.analyze()

        return self._import_paths([recording], imported)

    def finish_clip(self, media_id: str) -> None:
        """Os marcados viraram o clipe: legendas da fala (se der) e a exportação."""
        document = self._workspace.document
        if document is None or media_id not in document.project.media_by_id:
            return
        target = gameplay_clips.clip_output(document.project.media_by_id[media_id])

        def export() -> None:
            if self._workspace.document is document:
                self._export(target)

        if not self._captions.generate(on_finished=export):
            # sem modelo, sem fala nos trechos ou "não" a substituir as legendas atuais
            self._highlights.panel.set_status(
                "Clipe criado sem legendas novas (veja a aba Legendas). Abrindo a exportação."
            )
            export()
