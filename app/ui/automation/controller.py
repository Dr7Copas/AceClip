"""O que as janelas que calculam uma timeline nova têm em comum: ler o áudio que falta, refazer
a conta a cada mudança, mostrar a prévia e aplicar num passo de desfazer."""

from collections.abc import Callable, Sequence
from dataclasses import replace

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QWidget

from app.application.ports import UserPrompts, WaveformProvider
from app.application.use_cases import Workspace
from app.application.use_cases.silence_cut import level_keys
from app.domain.errors import DomainValidationError
from app.domain.project import AceClipProject, ProjectState
from app.domain.timeline import Timeline
from app.ui.automation.levels import READING, BackgroundCache, LevelLoader
from app.ui.tasks import TaskRunner
from app.ui.timeline.widget import TimelineWidget

UNAVAILABLE = "Leitura de áudio indisponível (o FFmpeg não foi encontrado)."
PREVIEW_COLOR = QColor(240, 170, 40, 70)


class TimelineAutomation(QObject):
    """Cada janela define ``_create``, ``_calculate`` e ``_fixed``. O resultado tem ``timeline``."""

    applied = Signal(str)  # mensagem do que foi feito
    READ_TITLE = ""
    LABEL = ""  # nomes no Desfazer
    REMOVE_LABEL = ""
    NOTHING_TO_REMOVE = "Nenhum clipe dessas trilhas tem keyframes para tirar."

    def __init__(
        self,
        waveforms: WaveformProvider | None,
        runner: TaskRunner,
        workspace: Workspace,
        view: TimelineWidget,
        prompts: UserPrompts,
        window: QWidget,
    ) -> None:
        super().__init__(window)
        self.loader = self._make_loader(waveforms, runner)
        self.beat_frames: Callable[[], Sequence[int]] = tuple  # batidas à mostra na timeline
        self._workspace = workspace
        self._view = view
        self._prompts = prompts
        self._window = window
        self._result = None
        self._message = ""
        self.dialog = None

    def open(self) -> bool:
        document = self._workspace.document
        if document is None or self.dialog is not None:
            return False
        self.dialog = self._create(document.project)
        if self.dialog is None:
            return False
        self.dialog.changed.connect(self.refresh)
        self.dialog.remove_requested.connect(self._remove)
        self.dialog.finished.connect(self._closed)
        self.dialog.open()
        self.refresh()
        return True

    def refresh(self) -> None:
        """Refaz a conta com as escolhas atuais; lê antes o áudio que ainda faltar."""
        document, dialog = self._workspace.document, self.dialog
        if document is None or dialog is None or self.loader.busy:
            return  # quando a leitura em curso terminar, chama de novo
        self._show(None)
        try:
            self._calculate(document.project, dialog.settings())
        except DomainValidationError as error:
            dialog.show_result(str(error), False)

    # --- cada janela ---
    def _make_loader(self, waveforms, runner: TaskRunner) -> BackgroundCache:
        return LevelLoader(waveforms, runner, self.READ_TITLE)

    def _create(self, project: AceClipProject):
        """A janela, ou ``None`` se não há o que fazer (já avisado)."""
        raise NotImplementedError

    def _calculate(self, project: AceClipProject, settings) -> None:
        raise NotImplementedError

    def _fixed(self, project: AceClipProject, settings) -> tuple[Timeline, str]:
        """A timeline sem os keyframes e a mensagem do que foi feito."""
        raise NotImplementedError

    def _change(self, result) -> Callable[[ProjectState], ProjectState]:
        return lambda state: replace(state, timeline=result.timeline)

    # --- comum ---
    def _levels_ready(self, project: AceClipProject, track_ids: set[str]) -> bool:
        """``False`` se começou a ler o que falta (a conta é refeita no fim)."""
        missing = level_keys(project.timeline, track_ids) - self.loader.levels.keys()
        if not missing:
            return True
        if self.loader.waveforms is None:
            self.dialog.show_result(UNAVAILABLE, False)
            return False
        self.dialog.show_busy(READING)
        self.loader.load(project, missing, self._loaded)
        return False

    def _loaded(self, error: str | None) -> None:
        if error is not None and self.dialog is not None:
            self.dialog.show_result(error, False)
        else:
            self.refresh()

    def _show(self, result, ranges: Sequence[tuple[int, int]] = (), message: str = "") -> None:
        """Guarda o que Aplicar vai usar e pinta os trechos; ``None`` limpa."""
        self._result, self._message = result, message
        self._view.set_cut_preview(tuple(ranges), PREVIEW_COLOR)

    def _remove(self) -> None:
        document, dialog = self._workspace.document, self.dialog
        if document is None or dialog is None:
            return
        try:
            timeline, message = self._fixed(document.project, dialog.settings())
        except DomainValidationError as error:
            dialog.show_result(str(error), False)
            return
        if timeline == document.project.timeline:
            dialog.show_result(self.NOTHING_TO_REMOVE, False)
            return
        dialog.reject()
        self._apply(lambda state: replace(state, timeline=timeline), self.REMOVE_LABEL, message)

    def _closed(self, accepted: int) -> None:
        dialog, result, message = self.dialog, self._result, self._message
        self.dialog = None
        self._show(None)
        self.loader.reset()
        if dialog is not None:
            dialog.deleteLater()
        if accepted and result is not None:
            self._apply(self._change(result), self.LABEL, message)

    def _apply(
        self, change: Callable[[ProjectState], ProjectState], label: str, message: str
    ) -> None:
        if self._workspace.apply_edit(label, change):
            self.applied.emit(f"{message} Desfazer (Ctrl+Z) volta tudo de uma vez.")


def clip_count(count: int) -> str:
    return "1 clipe" if count == 1 else f"{count} clipes"
