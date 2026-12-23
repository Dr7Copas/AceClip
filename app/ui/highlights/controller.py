"""Liga o painel de destaques à análise (em background) e à timeline.

As sugestões ficam só em memória, por mídia, enquanto o projeto estiver aberto: nada vai
para o ``.aceclip``. Aceitar vira clipes por comando (com desfazer).
"""

from collections.abc import Callable

from PySide6.QtCore import QObject, Signal

from app.application.commands.timeline import AddHighlights
from app.application.task_manager import TaskContext, TaskHandle
from app.application.use_cases import (
    HighlightFinder,
    Workspace,
    gameplay_clips,
    locate_in_timeline,
)
from app.domain.highlights import Highlight
from app.domain.media import MediaSource
from app.domain.timeline import Layout
from app.ui.highlights.panel import HighlightsPanel
from app.ui.tasks import TaskRunner
from app.ui.timeline.widget import TimelineWidget

DURATION_NOTE = (
    "Uma hora de gravação leva cerca de 1 a 2 minutos com a placa de vídeo e quase uma "
    "hora sem ela."
)


class HighlightsController(QObject):
    clip_created = Signal(str)  # media_id: os marcados viraram o clipe (falta legendar e exportar)

    def __init__(
        self,
        panel: HighlightsPanel,
        finder: HighlightFinder,
        runner: TaskRunner,
        workspace: Workspace,
        view: TimelineWidget,
        parent: QObject | None = None,
        *,
        model_missing: Callable[[], bool] = lambda: False,
    ) -> None:
        super().__init__(parent)
        self._model_missing = model_missing
        self.panel = panel
        self._finder = finder
        self._runner = runner
        self._workspace = workspace
        self._view = view
        self._results: dict[str, tuple[Highlight, ...]] = {}
        self._media_id: str | None = None
        self._layout_for: Callable[[str], Layout | None] = lambda _media_id: None
        self._task: TaskHandle | None = None
        self._task_media: str | None = None
        panel.analyze_requested.connect(self.analyze)
        panel.cancel_requested.connect(self.cancel)
        panel.add_requested.connect(self.add)
        panel.clip_requested.connect(self.make_clip)
        panel.show_requested.connect(self.show)
        panel.mark_requested.connect(self.mark)
        panel.discard_requested.connect(self.discard)
        panel.set_locator(self.locate)

    @property
    def busy(self) -> bool:
        return self._task is not None

    def use_layouts(self, layout_for: Callable[[str], Layout | None]) -> None:
        """De onde vem o enquadramento escolhido para os clipes de uma gravação."""
        self._layout_for = layout_for

    def select_media(self, media_id: str | None) -> None:
        self._media_id = media_id
        source = self._source(media_id)
        unavailable = None if self._finder.available else self._finder.unavailable_reason
        self.panel.set_media(source, unavailable, bool(unavailable) and self._model_missing())
        if self._task is not None:
            self.panel.analyze_button.setEnabled(False)  # uma análise por vez
        if media_id == self._task_media:  # esta mídia está sendo analisada
            self.panel.show_highlights(())
            self.panel.set_status("Transcrevendo a fala…")
            return
        self.panel.show_highlights(self._results.get(media_id) if media_id else None)
        if unavailable:
            self.panel.set_status(unavailable)

    def reset(self) -> None:
        """Outro projeto: cancela a análise e esquece as sugestões."""
        self.cancel()
        self._results.clear()
        self.select_media(None)

    def refresh(self) -> None:
        """A timeline mudou: “Ver” pode ter ficado disponível (ou não)."""
        self.panel.set_locator(self.locate)

    def analyze(self) -> None:
        source = self._source(self._media_id)
        if source is None or self._task is not None or not self._finder.available:
            return
        media_id = source.media_id
        finder = self._finder

        def work(context: TaskContext) -> tuple[Highlight, ...]:
            def report(fraction: float) -> None:
                context.report_progress(
                    fraction, f"Transcrevendo a fala… {round(fraction * 100)}%. {DURATION_NOTE}"
                )

            return finder.find(
                source, on_progress=report, check_cancelled=context.raise_if_cancelled
            )

        def done(found: tuple[Highlight, ...]) -> None:
            self._end()
            self._results[media_id] = found
            if self._media_id == media_id:
                self.panel.show_highlights(found)
            self.select_media(self._media_id)

        def failed(message: str) -> None:
            self._end()
            self.select_media(self._media_id)
            self.panel.set_status(f"A análise falhou: {message}")

        def cancelled() -> None:
            self._end()
            self.select_media(self._media_id)
            self.panel.set_status("Análise cancelada.")

        self.panel.show_highlights(())
        self.panel.set_busy(True, f"Transcrevendo a fala… 0%. {DURATION_NOTE}")
        self._task_media = media_id
        self._task = self._runner.run_with_context(
            "Analisar destaques",
            work,
            done,
            failed,
            on_cancel=cancelled,
            on_progress=lambda progress: self.panel.set_status(progress.message),
        )

    def cancel(self) -> None:
        if self._task is not None:
            self._task.cancel()

    def add(self, highlights: list[Highlight]) -> None:
        document = self._workspace.document
        if document is None or self._media_id is None or not highlights:
            return
        first_frame = document.project.timeline.duration
        command = AddHighlights(
            self._media_id,
            tuple((h.start, h.end) for h in highlights),
            layout=self._layout_for(self._media_id),
        )
        if self._workspace.run_timeline(command):
            self._view.set_playhead(first_frame)
            self.panel.set_status(f"{len(highlights)} destaque(s) no fim da timeline.")
            self.refresh()

    def make_clip(self, highlights: list[Highlight]) -> None:
        """Os marcados, em ordem, cobrindo a tela: o resto (legendas, exportação) segue."""
        document = self._workspace.document
        if document is None or self._media_id is None or not highlights:
            return
        first_frame = document.project.timeline.duration
        media_id = self._media_id
        if self._workspace.run_timeline(
            gameplay_clips.clip_command(media_id, highlights, self._layout_for(media_id))
        ):
            self._view.set_playhead(first_frame)
            self.panel.set_status(f"Clipe com {len(highlights)} destaque(s) no fim da timeline.")
            self.refresh()
            self.clip_created.emit(media_id)

    def locate(self, highlight: Highlight) -> bool:
        return self._frame_of(highlight) is not None

    def show(self, highlight: Highlight) -> None:
        located = self._frame_of(highlight)
        if located is None:
            self.panel.set_status("Esse trecho ainda não está na timeline: adicione-o primeiro.")
            return
        clip_id, frame = located
        self._view.select(clip_id)
        self._view.set_playhead(frame)

    def mark(self, highlight: Highlight) -> None:
        """Marcador no pico do trecho, se a mídia já estiver na timeline."""
        document = self._workspace.document
        if document is None or self._media_id is None:
            return
        located = locate_in_timeline(document.project, self._media_id, highlight.peak)
        if located is None:
            self.panel.set_status("Esse trecho ainda não está na timeline: adicione-o primeiro.")
            return
        if self._workspace.add_marker(located[1], f"Destaque {highlight.score}"):
            self.panel.set_status("Marcador criado no pico do destaque.")

    def discard(self, highlight: Highlight) -> None:
        if self._media_id in self._results:
            kept = tuple(h for h in self._results[self._media_id] if h != highlight)
            self._results[self._media_id] = kept

    def _frame_of(self, highlight: Highlight) -> tuple[str, int] | None:
        document = self._workspace.document
        if document is None or self._media_id is None:
            return None
        return locate_in_timeline(document.project, self._media_id, highlight.start)

    def _source(self, media_id: str | None) -> MediaSource | None:
        document = self._workspace.document
        if document is None or media_id is None:
            return None
        source = document.project.media_by_id.get(media_id)
        return None if source is None or source.info.is_photo else source

    def _end(self) -> None:
        self._task = None
        self._task_media = None
        self.panel.set_busy(False)
