"""Quadro exato com o vídeo pausado: o player não mostra cor nem fade, então a imagem é
gerada pelo mesmo caminho da exportação, em background, e coberta sobre o vídeo."""

from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from app.application.task_manager import TaskContext, TaskHandle
from app.application.use_cases import ExportService, build_still_plan
from app.domain.export.plan import RenderPlan
from app.domain.project import AceClipProject
from app.ui.tasks import TaskRunner

DEBOUNCE_MS = 150  # espera o cursor/controle parar antes de chamar o FFmpeg


class ExactFrames(QObject):
    image_ready = Signal(object)  # Path da imagem
    cleared = Signal()  # voltar ao vídeo do player

    def __init__(
        self,
        export: ExportService,
        runner: TaskRunner,
        folder: Path,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._export = export
        self._runner = runner
        self._folder = folder
        self._wanted: RenderPlan | None = None
        self._task: TaskHandle | None = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(DEBOUNCE_MS)
        self._timer.timeout.connect(self._start)

    def update(self, project: AceClipProject | None, frame: int, playing: bool) -> None:
        """Decide se o quadro atual precisa da imagem exata."""
        plan = None
        if project is not None and not playing and self._export.available:
            plan = build_still_plan(project, min(frame, max(0, project.timeline.duration - 1)))
        if plan == self._wanted:
            return
        self._cancel()
        self._wanted = plan
        self.cleared.emit()  # nunca deixar na tela a imagem de outro estado
        if plan is not None:
            self._timer.start()

    def _cancel(self) -> None:
        self._timer.stop()
        if self._task is not None:
            self._task.cancel()
            self._task = None

    def _start(self) -> None:
        plan = self._wanted
        if plan is None:
            return

        def render(context: TaskContext) -> Path | None:
            return self._export.still(plan, self._folder, context.raise_if_cancelled)

        def done(path: Path | None) -> None:
            if plan is self._wanted and path is not None:
                self._task = None
                self.image_ready.emit(path)

        def failed(_message: str) -> None:
            self._task = None  # fica o vídeo do player; o detalhe está no log

        self._task = self._runner.run_with_context("Quadro do preview", render, done, failed)
