"""Montagem nas batidas pela lista de mídia: pergunta, planeja pela aplicação e aplica num
passo de desfazer."""

from collections.abc import Callable

from PySide6.QtCore import QObject

from app.application.use_cases import (
    MontageRequest,
    Workspace,
    fills_by_default,
    montage_clips,
    plan_montage,
    song_beats,
)
from app.domain.music import MontageError
from app.ui.music.controller import MusicController
from app.ui.screens.media_panel import MediaPanel

NO_CLIPS = "Importe clipes de vídeo para montar nas batidas."
NO_AUDIO = "Escolha na lista uma música (um arquivo com som) para montar nas batidas."
REPEATED = " Os clipes não bastaram: alguns trechos se repetem."

# (music_id, nome da música, [(media_id, nome)], preencher, janela) -> pedido ou None
AskMontage = Callable[[str, str, list[tuple[str, str]], bool, QObject], MontageRequest | None]


def ask_montage(music_id, song, clips, fill, parent) -> MontageRequest | None:
    from PySide6.QtWidgets import QDialog

    from app.ui.music.montage_dialog import MontageDialog

    dialog = MontageDialog(song, clips, fill, parent)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.request(music_id)


class MontageController(QObject):
    def __init__(
        self,
        music: MusicController,
        workspace: Workspace,
        panel: MediaPanel,
        ask: AskMontage = ask_montage,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._music = music
        self._workspace = workspace
        self._panel = panel
        self._ask = ask
        panel.montage_requested.connect(self.montage)

    def montage(self, music_id: str) -> bool:
        document = self._workspace.document
        if document is None:
            return False
        project = document.project
        song = project.media_by_id.get(music_id)
        if song is None or not song.info.audio:
            self._panel.set_status(NO_AUDIO)
            return False
        clips = [(m, project.media_by_id[m].display_name) for m in montage_clips(project, music_id)]
        if not clips:
            self._panel.set_status(NO_CLIPS)
            return False
        try:
            song_beats(project, music_id, self._music.maps)  # antes de perguntar
        except MontageError as error:
            self._panel.set_status(error.message)
            return False
        request = self._ask(
            music_id, song.display_name, clips, fills_by_default(project), self._panel.window()
        )
        if request is None or self._workspace.document is not document:
            return False
        try:
            plan = plan_montage(document.project, request, self._music.maps)
        except MontageError as error:
            self._panel.set_status(error.message)
            return False
        if not self._workspace.run_timeline(plan.command):
            return False
        message = f"Montagem com {plan.cuts} cortes nas batidas."
        self._panel.set_status(message + (REPEATED if plan.repeated else ""))
        return True
