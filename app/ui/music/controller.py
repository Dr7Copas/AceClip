"""Análise de música na lista de mídia: em background, com progresso e cancelamento.

Guarda o último mapa de cada mídia para as próximas etapas (batidas na timeline, 5.4). As
sugestões de drops e de início do compasso não aparecem: ainda não foram conferidas."""

from PySide6.QtCore import QObject, Signal

from app.application.task_manager import TaskContext, TaskHandle, TaskProgress
from app.application.use_cases import MusicAnalysis, Workspace
from app.domain.music import MusicMap
from app.ui.screens.media_panel import MediaPanel
from app.ui.tasks import TaskRunner


def describe(name: str, music: MusicMap) -> str:
    if not music.beats_ms:
        return f"{name}: nenhuma batida encontrada."
    return f"{name}: ~{music.bpm:.0f} BPM · {len(music.beats_ms)} batidas."


class MusicController(QObject):
    analyzed = Signal(str)  # media_id com mapa novo
    ended = Signal()  # a análise terminou (depois de ``analyzed``, se deu certo)

    def __init__(
        self,
        panel: MediaPanel,
        analysis: MusicAnalysis,
        runner: TaskRunner,
        workspace: Workspace,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.panel = panel
        self._analysis = analysis
        self._runner = runner
        self._workspace = workspace
        self.task: TaskHandle | None = None
        self.maps: dict[str, MusicMap] = {}
        panel.set_music_unavailable(analysis.unavailable_reason)
        panel.analyze_music_requested.connect(self.analyze)
        panel.cancel_music_requested.connect(self.cancel)

    def analyze(self, media_id: str) -> bool:
        """Devolve se a análise começou."""
        document = self._workspace.document
        if document is None or self.task is not None or not self._analysis.available:
            return False
        source = document.project.media_by_id.get(media_id)
        if source is None:
            return False
        analysis, name = self._analysis, source.display_name

        def run(context: TaskContext) -> MusicMap:
            return analysis.analyze(
                source,
                lambda fraction: context.report_progress(
                    fraction, f"Analisando a música… {round(fraction * 100)}%"
                ),
                context.raise_if_cancelled,
            )

        def current() -> bool:
            return self._workspace.document is document

        def finished(music: MusicMap) -> None:
            if not current():  # outro projeto: o resultado não vale mais
                self._end(None)
                self.ended.emit()
                return
            self._end(describe(name, music))
            self.maps[media_id] = music
            self.analyzed.emit(media_id)
            self.ended.emit()

        def failed(message: str) -> None:
            self._end(f"A análise da música falhou: {message}" if current() else None)
            self.ended.emit()

        def cancelled() -> None:
            self._end("Análise da música cancelada." if current() else None)
            self.ended.emit()

        def progress(value: TaskProgress) -> None:
            if current():
                self.panel.set_status(value.message)

        self.panel.set_music_busy(True, "Analisando a música…")
        self.task = self._runner.run_with_context(
            "Analisar música", run, finished, failed, on_cancel=cancelled, on_progress=progress
        )
        return True

    @property
    def unavailable_reason(self) -> str | None:
        return self._analysis.unavailable_reason

    def cancel(self) -> None:
        if self.task is not None:
            self.task.cancel()

    def forget(self) -> None:
        """Outro projeto: mapas de mídias que podem não existir mais."""
        self.maps.clear()

    def _end(self, message: str | None) -> None:
        """``None``: o projeto mudou, a linha de status já é de outro projeto."""
        self.task = None
        if message is None:
            self.panel.set_music_busy(False)
        else:
            self.panel.set_music_busy(False, message)
