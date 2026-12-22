"""Exportação na janela: verificação na abertura, pergunta do destino, progresso na barra de
status e cancelamento. As regras ficam no ``ExportService``; aqui só a interação."""

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QProgressBar, QPushButton, QStatusBar

from app.application.ports import UserPrompts
from app.application.task_manager import TaskContext, TaskHandle, TaskProgress
from app.application.use_cases import ExportResult, ExportService, Workspace, safe_file_name
from app.domain.export.plan import RenderError
from app.domain.preferences import path_key
from app.ui.tasks import TaskRunner


class ExportController(QObject):
    changed = Signal()  # começou, terminou ou ficou indisponível: atualizar ações

    def __init__(
        self,
        service: ExportService,
        runner: TaskRunner,
        prompts: UserPrompts,
        workspace: Workspace,
        status_bar: QStatusBar,
        *,
        before_export: Callable[[], None] = lambda: None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.service = service
        self._runner = runner
        self._prompts = prompts
        self._workspace = workspace
        self._status = status_bar
        self._before_export = before_export
        self.task: TaskHandle | None = None
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setFixedWidth(220)
        self.cancel_button = QPushButton("Cancelar exportação")
        self.cancel_button.clicked.connect(self.cancel)
        for widget in (self.progress, self.cancel_button):
            widget.hide()
            status_bar.addPermanentWidget(widget)

    @property
    def busy(self) -> bool:
        return self.task is not None

    def check(self) -> None:
        """Detecta já na abertura se o FFmpeg consegue exportar, sem travar a janela."""
        if not self.service.available:
            return
        service = self.service

        def check(context: TaskContext) -> None:
            service.check(context.raise_if_cancelled)

        def failed(message: str) -> None:
            service.disable(message)
            self._status.showMessage(f"Exportação desabilitada: {message}")
            self.changed.emit()

        self._runner.run_with_context("Verificar exportação", check, lambda _r: None, failed)

    def export(self, suggested: Path | None = None) -> None:
        document = self._workspace.document
        if document is None or self.task is not None or not self.service.available:
            return
        if suggested is None:
            name = f"{safe_file_name(document.display_name)}.mp4"
            media = document.project.media
            # projeto ainda não salvo (ex.: fluxo Gameplay Clips): ao lado das mídias
            folder = (
                document.path.parent
                if document.path
                else (media[0].path.parent if media else Path.home())
            )
            suggested = folder / name
            originals = {path_key(source.path) for source in media}
            if path_key(suggested) in originals:  # nunca sugerir o próprio original
                suggested = suggested.with_name(f"{suggested.stem} (exportado).mp4")
        output = self._prompts.choose_export_path(suggested)
        if output is None or self._workspace.document is not document:
            return
        try:
            plan, output = self.service.prepare(document.project, output)
        except RenderError as error:
            self._prompts.show_error("Exportar vídeo", str(error))
            return
        self._before_export()
        service = self.service

        def render(context: TaskContext) -> ExportResult:
            def report(frames: int) -> None:
                fraction = frames / plan.total_frames
                context.report_progress(fraction, f"Exportando… {fraction:.0%}")

            return service.run(plan, output, report, context.raise_if_cancelled)

        def progress(value: TaskProgress) -> None:
            self.progress.setValue(int((value.fraction or 0) * 100))
            self._status.showMessage(value.message)

        def finished(result: ExportResult) -> None:
            how = f" {result.encoder}" if result.encoder else ""
            self._end(f"Vídeo exportado{how}: {result.path}")

        def failed(message: str) -> None:
            self._end("A exportação falhou.")
            self._prompts.show_error("Exportar vídeo", message)

        def cancelled() -> None:
            self._end("Exportação cancelada.")

        self.progress.setValue(0)
        self.progress.show()
        self.cancel_button.show()
        self._status.showMessage("Exportando…")
        self.task = self._runner.run_with_context(
            "Exportação", render, finished, failed, on_cancel=cancelled, on_progress=progress
        )
        self.changed.emit()

    def cancel(self) -> None:
        if self.task is not None:
            self.task.cancel()

    def _end(self, message: str) -> None:
        self.task = None
        self.progress.hide()
        self.cancel_button.hide()
        self._status.showMessage(message)
        self.changed.emit()
