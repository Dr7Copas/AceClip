"""Montagem nas batidas pela lista de mídia: pergunta, planeja pela aplicação e aplica num
passo de desfazer. Lembra a última montagem (na sessão) para trocá-la por outra variação."""

from collections.abc import Callable
from dataclasses import replace

from PySide6.QtCore import QObject

from app.application.use_cases import (
    MontageRequest,
    ProjectDocument,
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
NO_STRENGTH = " Sem fades: com andamento fixo não há volume medido das batidas."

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
        # montagens desta sessão no documento aberto: (pedido, clipes que ela pôs na timeline)
        self._document: ProjectDocument | None = None
        self._montages: list[tuple[MontageRequest, frozenset[str]]] = []
        panel.montage_requested.connect(self.montage)
        panel.variation_requested.connect(self.variation)
        workspace.subscribe(self._on_changed)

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
        return self._run(document, request, "Montagem")

    def run(self, request: MontageRequest) -> bool:
        """Monta um pedido pronto (o fluxo Music Edits já perguntou)."""
        document = self._workspace.document
        return document is not None and self._run(document, request, "Montagem")

    def variation(self) -> bool:
        """A mesma montagem com outra ordem dos clipes, no lugar da anterior."""
        last = self._intact()
        if last is None:
            return False
        request, _ = last
        document = self._workspace.document
        return self._run(document, replace(request, seed=request.seed + 1), "Variação")

    def _run(self, document: ProjectDocument, request: MontageRequest, what: str) -> bool:
        last = self._intact()
        # só troca a montagem da mesma música: outra música é outra montagem
        same = last is not None and last[0].music_id == request.music_id
        replaces = last[1] if same else frozenset()
        try:
            plan = plan_montage(document.project, request, self._music.maps, replaces)
        except MontageError as error:
            self._panel.set_status(error.message)
            return False
        before = {clip.clip_id for clip in document.project.timeline.clips()}
        if not self._workspace.run_timeline(plan.command):
            return False
        added = {clip.clip_id for clip in document.project.timeline.clips()} - before
        self._montages.append((replace(request, seed=plan.seed), frozenset(added)))
        self._on_changed(document)
        message = f"{what} com {plan.cuts} cortes nas batidas."
        if plan.repeated:
            message += REPEATED
        if plan.no_strength:
            message += NO_STRENGTH
        self._panel.set_status(message)
        return True

    def _intact(self) -> tuple[MontageRequest, frozenset[str]] | None:
        """A montagem mais recente que ainda está inteira na timeline (desfazer uma variação
        traz a anterior de volta)."""
        document = self._workspace.document
        if document is None or document is not self._document:
            return None
        present = {clip.clip_id for clip in document.project.timeline.clips()}
        return next((m for m in reversed(self._montages) if m[1] <= present), None)

    def _on_changed(self, document: ProjectDocument | None) -> None:
        if document is not self._document:
            self._document = document
            self._montages.clear()
        self._panel.variation_action.setEnabled(self._intact() is not None)
