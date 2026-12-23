"""Liga o painel de legendas à geração (em background), ao projeto e à timeline."""

from collections.abc import Callable
from fractions import Fraction
from functools import partial
from pathlib import Path

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QWidget

from app.application.ports import UserPrompts
from app.application.task_manager import TaskContext, TaskHandle
from app.application.use_cases import (
    CaptionGenerator,
    Workspace,
    caption_requests,
    placed_captions,
)
from app.domain.captions import Caption, CaptionStyle, PlacedCaption
from app.domain.errors import DomainValidationError
from app.ui.captions.panel import HINT, CaptionsPanel
from app.ui.captions.samples import CaptionSamples
from app.ui.captions.style_dialog import ask_caption_style_with_dialog
from app.ui.tasks import TaskRunner
from app.ui.timeline.widget import TimelineWidget

AskCaptionStyle = Callable[[CaptionStyle, QWidget, list], CaptionStyle | None]


class CaptionsController(QObject):
    def __init__(
        self,
        panel: CaptionsPanel,
        generator: CaptionGenerator,
        runner: TaskRunner,
        workspace: Workspace,
        view: TimelineWidget,
        prompts: UserPrompts,
        parent: QObject | None = None,
        *,
        model_missing: Callable[[], bool] = lambda: False,
        ask_style: AskCaptionStyle = ask_caption_style_with_dialog,
        user_fonts: Callable[[], list[tuple[str, Path]]] = list,
    ) -> None:
        super().__init__(parent)
        self.panel = panel
        self._generator = generator
        self._runner = runner
        self._workspace = workspace
        self._view = view
        self._prompts = prompts
        self._model_missing = model_missing
        self._ask_style = ask_style
        self.user_fonts = user_fonts
        self._pause: Callable[[], object] = lambda: None
        self._task: TaskHandle | None = None
        self._outside: tuple[str, ...] = ()
        panel.remove_outside_requested.connect(self.remove_outside)
        panel.generate_requested.connect(self.generate)
        panel.cancel_requested.connect(self.cancel)
        panel.seek_requested.connect(self.seek)
        panel.text_requested.connect(self.edit_text)
        panel.retime_requested.connect(self.retime)
        panel.remove_requested.connect(self.remove)
        panel.emphasis_requested.connect(self.emphasize)
        panel.style_requested.connect(self.choose_style)

    def use_samples(self, samples: CaptionSamples, pause: Callable[[], object]) -> None:
        """A janela de estilo passa a mostrar a amostra animada; o vídeo pausa ao abri-la."""
        self._pause = pause
        if self._ask_style is ask_caption_style_with_dialog:
            self._ask_style = partial(ask_caption_style_with_dialog, samples=samples)

    def choose_style(self) -> bool:
        """Estilo das legendas do projeto (um passo de desfazer); nada muda sem "Aplicar"."""
        document = self._workspace.document
        if document is None:
            return False
        self._pause()
        chosen = self._ask_style(document.project.caption_style, self.panel, self.user_fonts())
        if chosen is None or not self._workspace.set_caption_style(chosen):
            return False
        self.panel.set_status("Estilo das legendas aplicado.")
        return True

    @property
    def busy(self) -> bool:
        return self._task is not None

    def refresh(self) -> None:
        """O projeto mudou: refaz a lista (as legendas seguem os clipes)."""
        document = self._workspace.document
        if document is None:
            self._outside = ()
            self.panel.clear()
            self.panel.set_outside(0)
        else:
            project = document.project
            placed = placed_captions(project)
            self.panel.show_captions(placed, project.frame_rate)
            shown = {p.caption.caption_id for p in placed}
            self._outside = tuple(
                c.caption_id for c in project.captions if c.caption_id not in shown
            )
            self.panel.set_outside(len(self._outside))
        if self._task is None:
            self.update_availability()

    def update_availability(self) -> None:
        unavailable = self._generator.unavailable_reason
        self.panel.set_available(unavailable, bool(unavailable) and self._model_missing())

    def reset(self) -> None:
        self.cancel()
        self.panel.set_status(HINT)
        self.refresh()

    def generate(self, on_finished: Callable[[], None] | None = None) -> bool:
        """Devolve se a geração começou. ``on_finished`` roda quando ela termina com sucesso
        ou erro, com o mesmo projeto aberto (o fluxo Gameplay Clips segue para a
        exportação); cancelar não o chama."""
        finish = on_finished or (lambda: None)
        document = self._workspace.document
        if document is None or self._task is not None or not self._generator.available:
            return False
        project = document.project
        requests = caption_requests(project)
        if not requests:
            self.panel.set_status("Coloque na timeline uma gravação com fala antes de gerar.")
            return False
        media_ids = {r.source.media_id for r in requests}
        existing = sum(1 for c in project.captions if c.media_id in media_ids)
        if existing and not self._prompts.confirm(
            "Gerar legendas",
            f"Substituir as {existing} legendas atuais dessas gravações pelas geradas da fala? "
            "Dá para desfazer.",
        ):
            return False
        generator = self._generator

        def work(context: TaskContext) -> tuple[Caption, ...]:
            def report(fraction: float) -> None:
                context.report_progress(fraction, _progress_text(fraction))

            return generator.generate(requests, report, context.raise_if_cancelled)

        def done(captions: tuple[Caption, ...]) -> None:
            self._end()
            if self._workspace.document is not document:
                return  # outro projeto aberto no meio
            if self._workspace.replace_captions(media_ids, captions):
                self.panel.set_status(
                    f"{len(captions)} legendas geradas. Confira o texto: o reconhecimento erra "
                    "nomes e gírias."
                    if captions
                    else "Nenhuma fala encontrada nos trechos da timeline."
                )
            finish()

        def failed(message: str) -> None:
            self._end()
            self.panel.set_status(f"Não foi possível gerar: {message}")
            if self._workspace.document is document:
                finish()

        def cancelled() -> None:
            self._end()
            self.panel.set_status("Geração de legendas cancelada.")

        self.panel.set_busy(True, _progress_text(0))
        self._task = self._runner.run_with_context(
            "Gerar legendas",
            work,
            done,
            failed,
            on_cancel=cancelled,
            on_progress=lambda progress: self.panel.set_status(progress.message),
        )
        return True

    def cancel(self) -> None:
        if self._task is not None:
            self._task.cancel()

    def seek(self, placed: PlacedCaption) -> None:
        self._view.set_playhead(placed.start)

    def edit_text(self, placed: PlacedCaption, text: str) -> None:
        self._workspace.edit_caption_text(placed.caption.caption_id, text)

    def retime(self, placed: PlacedCaption, start: float, end: float) -> None:
        """Tempos de tela (s da timeline) → tempos da gravação, pelo clipe onde ela aparece."""
        document = self._workspace.document
        if document is None:
            return
        project = document.project
        try:
            _, clip = project.timeline.find(placed.clip_id)
        except DomainValidationError:
            return
        rate = project.frame_rate

        def source_ms(seconds: float) -> int:
            frame = Fraction(seconds).limit_denominator(1000) * rate.as_fraction()
            return max(0, round(clip.source_at(frame, rate) * 1000))

        self._workspace.retime_caption(placed.caption.caption_id, source_ms(start), source_ms(end))

    def emphasize(self, placed: PlacedCaption, words: tuple[int, ...]) -> None:
        self._workspace.set_caption_emphasis(placed.caption.caption_id, words)

    def remove(self, placed: PlacedCaption) -> None:
        self._workspace.remove_caption(placed.caption.caption_id)

    def remove_outside(self) -> None:
        """Legendas de trechos que saíram da timeline: não aparecem, mas guardam a conversa."""
        if self._outside and self._workspace.remove_captions(set(self._outside)):
            self.panel.set_status("Legendas fora da timeline removidas.")

    def _end(self) -> None:
        self._task = None
        self.panel.set_busy(False)
        self.update_availability()


def _progress_text(fraction: float) -> str:
    return (
        f"Transcrevendo a fala… {round(fraction * 100)}%. Uma gravação nova é transcrita "
        "inteira: minutos com a placa de vídeo, mais de uma hora sem ela. Uma já analisada nos "
        "Destaques sai na hora. Se houver uma análise em andamento, esta espera a vez."
    )
