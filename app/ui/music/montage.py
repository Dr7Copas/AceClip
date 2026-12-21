"""Montagem nas batidas pela lista de mídia: pergunta, planeja pela aplicação e aplica num
passo de desfazer. Lembra a última montagem (na sessão) para trocá-la por outra variação."""

from collections.abc import Callable
from dataclasses import replace

from PySide6.QtCore import QObject

from app.application.task_manager import TaskContext, TaskHandle, TaskProgress
from app.application.use_cases import (
    FootageAnalysis,
    MontageRequest,
    ProjectDocument,
    Workspace,
    fills_by_default,
    montage_clips,
    plan_montage,
    song_beats,
)
from app.domain.footage import FootageMap
from app.domain.music import MontageError
from app.ui.music.controller import MusicController
from app.ui.screens.media_panel import MediaPanel
from app.ui.tasks import TaskRunner

NO_CLIPS = "Importe clipes de vídeo para montar nas batidas."
NO_AUDIO = "Escolha na lista uma música (um arquivo com som) para montar nas batidas."
REPEATED = " Os clipes não bastaram: alguns trechos se repetem."
NO_STRENGTH = " Sem fades: com andamento fixo não há volume medido das batidas."
READING = "Lendo os clipes para evitar telas escuras…"
READ_CANCELLED = "Leitura dos clipes cancelada: nada foi montado."
NO_READING = " A leitura dos clipes não está disponível: nenhum trecho foi evitado."

Done = Callable[[bool], None]  # a montagem foi feita (ou não)


def avoided_message(dark: int, still: int) -> str:
    parts = []
    if dark:
        parts.append(f"{dark} trecho{'s' if dark > 1 else ''} escuro{'s' if dark > 1 else ''}")
    if still:
        parts.append(f"menus e telas paradas em {still} clipe{'s' if still > 1 else ''}")
    return f" Evitados: {' e '.join(parts)}." if parts else " Nenhuma tela escura nos clipes."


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
        footage: FootageAnalysis | None = None,
        footage_runner: TaskRunner | None = None,
    ) -> None:
        super().__init__(parent)
        self._music = music
        self._workspace = workspace
        self._panel = panel
        self._ask = ask
        self._footage = footage or FootageAnalysis(None)
        self._footage_runner = footage_runner
        self.footage_maps: dict[str, FootageMap] = {}  # mapas de trechos lidos nesta sessão
        self.reading: TaskHandle | None = None
        # montagens desta sessão no documento aberto: (pedido, clipes que ela pôs na timeline)
        self._document: ProjectDocument | None = None
        self._montages: list[tuple[MontageRequest, frozenset[str]]] = []
        panel.montage_requested.connect(self.montage)
        panel.variation_requested.connect(self.variation)
        panel.cancel_music_requested.connect(self.cancel_reading)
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

    def run(self, request: MontageRequest, then: Done | None = None) -> bool:
        """Monta um pedido pronto (o fluxo Music Edits já perguntou). ``then`` recebe se a
        montagem foi feita, agora ou depois da leitura dos clipes."""
        document = self._workspace.document
        return document is not None and self._run(document, request, "Montagem", then)

    def variation(self) -> bool:
        """A mesma montagem com outra ordem dos clipes, no lugar da anterior."""
        last = self._intact()
        if last is None:
            return False
        request, _ = last
        document = self._workspace.document
        return self._run(document, replace(request, seed=request.seed + 1), "Variação")

    def cancel_reading(self) -> None:
        if self.reading is not None:
            self.reading.cancel()

    def _run(
        self,
        document: ProjectDocument,
        request: MontageRequest,
        what: str,
        then: Done | None = None,
    ) -> bool:
        """Devolve se a montagem foi feita ou começou (a leitura dos clipes vem antes)."""
        done = then or (lambda built: None)
        if self.reading is not None:
            self._panel.set_status("Espere a leitura dos clipes terminar.")
            done(False)
            return False
        note = ""
        if request.avoid_bad:
            missing = self._missing(document, request)
            if missing and self._footage.available and self._footage_runner is not None:
                self._read(document, request, what, missing, done)
                return True
            if missing:
                note = NO_READING
        built = self._build(document, request, what, note)
        done(built)
        return built

    def _missing(self, document: ProjectDocument, request: MontageRequest) -> list[str]:
        """Clipes ainda sem mapa de trechos (os que estão no cache entram já)."""
        media = document.project.media_by_id
        missing = []
        for media_id in request.media_ids:
            if media_id in self.footage_maps or media_id not in media:
                continue
            found = self._footage.cached(media[media_id])
            if found is None:
                missing.append(media_id)
            else:
                self.footage_maps[media_id] = found
        return missing

    def _read(self, document, request, what: str, missing: list[str], done: Done) -> None:
        sources = [document.project.media_by_id[m] for m in missing]
        footage = self._footage

        def run(context: TaskContext) -> dict[str, FootageMap]:
            found: dict[str, FootageMap] = {}
            for number, source in enumerate(sources):

                def report(fraction: float, number: int = number) -> None:
                    total = (number + fraction) / len(sources)
                    context.report_progress(
                        total,
                        f"{READING} clipe {number + 1} de {len(sources)} · {round(total * 100)}%",
                    )

                found[source.media_id] = footage.analyze(source, report, context.raise_if_cancelled)
            return found

        def current() -> bool:
            return self._workspace.document is document

        def finished(found: dict[str, FootageMap]) -> None:
            self._end_reading(None)
            if not current():
                done(False)
                return
            self.footage_maps.update(found)
            built = self._build(document, request, what, "")
            done(built)

        def failed(message: str) -> None:
            self._end_reading(f"A leitura dos clipes falhou: {message}" if current() else None)
            done(False)

        def cancelled() -> None:
            self._end_reading(READ_CANCELLED if current() else None)
            done(False)

        def progress(value: TaskProgress) -> None:
            if current():
                self._panel.set_status(value.message)

        assert self._footage_runner is not None
        self._panel.set_music_busy(True, READING)
        self.reading = self._footage_runner.run_with_context(
            "Ler trechos dos clipes",
            run,
            finished,
            failed,
            on_cancel=cancelled,
            on_progress=progress,
        )

    def _end_reading(self, message: str | None) -> None:
        self.reading = None
        self._panel.set_music_busy(False, message)

    def _build(
        self, document: ProjectDocument, request: MontageRequest, what: str, note: str
    ) -> bool:
        last = self._intact()
        # só troca a montagem da mesma música: outra música é outra montagem
        same = last is not None and last[0].music_id == request.music_id
        replaces = last[1] if same else frozenset()
        try:
            plan = plan_montage(
                document.project, request, self._music.maps, replaces, self.footage_maps
            )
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
        if request.avoid_bad and not note:
            message += avoided_message(plan.dark_avoided, plan.still_avoided)
        self._panel.set_status(message + note)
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
            self.footage_maps.clear()
            self.cancel_reading()
        self._panel.variation_action.setEnabled(self._intact() is not None)
