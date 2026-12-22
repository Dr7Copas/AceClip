"""Amostra animada na janela de estilo: gerada em background depois que o usuário para de
mexer, uma por vez; a anterior é cancelada."""

from pathlib import Path

from PySide6.QtCore import QObject, QRect, Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from app.application.task_manager import TaskContext, TaskHandle
from app.application.use_cases import ExportService, Workspace
from app.application.use_cases.caption_sample import (
    SAMPLE_SIDE,
    caption_sample_plan,
    sample_pictures,
)
from app.domain.captions import CaptionStyle
from app.ui.style import MUTED_STYLE
from app.ui.tasks import TaskRunner

DEBOUNCE_MS = 300
REST_MS = 700  # parada no último quadro, antes de repetir
PREPARING = "Preparando a amostra…"
FAILED = "Não foi possível gerar a amostra. O estilo pode ser aplicado mesmo assim."


class SampleView(QWidget):
    """Mostra os quadros de uma imagem larga, um de cada vez."""

    def __init__(self) -> None:
        super().__init__()
        self.picture = QLabel()
        self.picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.picture.setMinimumSize(280, SAMPLE_SIDE)
        self.status = QLabel()
        self.status.setStyleSheet(MUTED_STYLE)
        self.status.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.picture, 1)
        layout.addWidget(self.status)
        self.index = 0
        self._strip: QPixmap | None = None
        self._count = 1
        self._interval = 100
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.advance)

    def show_strip(self, path: Path, count: int, interval_ms: int) -> bool:
        strip = QPixmap(str(path))
        if strip.isNull():
            return False
        self._strip, self._count, self._interval = strip, count, interval_ms
        self.index = count - 1
        width = strip.width() // count
        if self.picture.minimumWidth() != width or self.picture.minimumHeight() != strip.height():
            self.picture.setMinimumSize(width, strip.height())
            self.window().adjustSize()  # deitado ou em pé, a imagem aparece inteira
        self.advance()
        return True

    def advance(self) -> None:
        if self._strip is None:
            return
        self.index = (self.index + 1) % self._count
        width = self._strip.width() // self._count
        cell = QRect(self.index * width, 0, width, self._strip.height())
        self.picture.setPixmap(self._strip.copy(cell))
        last = self.index == self._count - 1
        self._timer.start(REST_MS if last else self._interval)


class CaptionSamples(QObject):
    def __init__(
        self,
        workspace: Workspace,
        export: ExportService,
        runner: TaskRunner,
        folder: Path,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._workspace = workspace
        self._export = export
        self._runner = runner
        self._folder = folder
        self._view: SampleView | None = None
        self._style: CaptionStyle | None = None
        self._task: TaskHandle | None = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(DEBOUNCE_MS)
        self._timer.timeout.connect(self._start)

    def begin(self, view: SampleView, style: CaptionStyle) -> None:
        self._view = view
        self.request(style)

    def request(self, style: CaptionStyle) -> None:
        if self._view is None:
            return
        self._cancel()
        self._style = style
        self._view.status.setText(PREPARING)
        self._timer.start()

    def end(self) -> None:
        self._cancel()
        self._view = self._style = None

    def _cancel(self) -> None:
        self._timer.stop()
        if self._task is not None:
            self._task.cancel()
            self._task = None

    def _start(self) -> None:
        document, view, style = self._workspace.document, self._view, self._style
        if document is None or view is None or style is None:
            return
        plan = caption_sample_plan(document.project, style)
        count = sample_pictures(plan)
        interval = round(1000 * plan.total_frames / count / plan.frame_rate.as_float())
        handle: TaskHandle | None = None

        def work(context: TaskContext) -> Path | None:
            return self._export.strip(plan, count, self._folder, context.raise_if_cancelled)

        def done(path: Path | None) -> None:
            if handle is None or handle is not self._task or view is not self._view:
                return  # o estilo mudou de novo, ou a janela fechou
            self._task = None
            shown = path is not None and view.show_strip(path, count, interval)
            view.status.setText("" if shown else FAILED)

        handle = self._task = self._runner.run_with_context(
            "Amostra das legendas", work, done, lambda _message: done(None)
        )
