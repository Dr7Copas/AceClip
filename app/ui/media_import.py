"""Importação de mídia na janela: escolher arquivos, ler em background (com progresso e
cancelamento) e adicionar ao projeto aberto. As regras ficam no ``MediaImporter`` e no
``Workspace``; aqui só a interação."""

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from app.application.ports import UserPrompts
from app.application.task_manager import TaskContext, TaskHandle
from app.application.use_cases import ImportBatch, MediaImporter, Workspace
from app.ui.screens.media_panel import MediaPanel
from app.ui.tasks import TaskRunner


def import_summary(added: int, skipped: int, failed: int) -> str:
    parts = [f"{added} arquivo(s) importado(s)"]
    if skipped:
        parts.append(f"{skipped} já estava(m) no projeto")
    if failed:
        parts.append(f"{failed} com erro")
    return "; ".join(parts) + "."


class MediaImportController(QObject):
    changed = Signal()  # começou ou terminou: atualizar os botões de importar

    def __init__(
        self,
        importer: MediaImporter,
        runner: TaskRunner,
        prompts: UserPrompts,
        workspace: Workspace,
        panel: MediaPanel,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.importer = importer
        self._runner = runner
        self._prompts = prompts
        self._workspace = workspace
        self._panel = panel
        self.task: TaskHandle[ImportBatch] | None = None
        self._last_dir: Path | None = None

    @property
    def can_import(self) -> bool:
        return (
            self._workspace.document is not None and self.importer.available and self.task is None
        )

    def choose_and_import(self) -> None:
        document = self._workspace.document
        if not self.can_import or document is None:
            return
        project_dir = document.path.parent if document.path else None
        paths = self._prompts.choose_media_files(
            self._last_dir or project_dir, "Importar mídia", "import"
        )
        if not paths or self._workspace.document is not document:
            return
        self.import_paths(paths)

    def import_paths(
        self, paths: list[Path], on_done: Callable[[ImportBatch], None] | None = None
    ) -> bool:
        """Lê ``paths`` em background e adiciona ao projeto aberto. ``on_done`` roda depois,
        se o projeto ainda for o mesmo. Devolve se a leitura começou."""
        document = self._workspace.document
        if not self.can_import or document is None:
            return False
        self._last_dir = paths[0].parent
        panel = self._panel
        importer = self.importer

        def read(context: TaskContext) -> ImportBatch:
            def report(done: int, total: int, name: str) -> None:
                context.report_progress(done / total, f"Lendo {done + 1} de {total}: {name}")

            return importer.read(paths, report, context.raise_if_cancelled)

        def finished(batch: ImportBatch) -> None:
            self._end()
            added, skipped = self._workspace.add_media(document, batch.sources)
            if self._workspace.document is document:
                panel.set_status(import_summary(added, skipped, len(batch.failures)))
                if batch.failures:
                    details = "\n".join(f"{f.path.name}: {f.message}" for f in batch.failures)
                    self._prompts.show_error("Importar mídia", details)
                if on_done is not None:
                    on_done(batch)

        def failed(message: str) -> None:
            self._end()
            self._prompts.show_error("Importar mídia", message)

        def cancelled() -> None:
            self._end()
            if self._workspace.document is document:
                panel.set_status("Importação cancelada.")

        panel.set_busy(True, "Lendo arquivos…")
        self.task = self._runner.run_with_context(
            "Importar mídia",
            read,
            finished,
            failed,
            on_cancel=cancelled,
            on_progress=lambda progress: panel.set_status(progress.message),
        )
        self.changed.emit()
        return True

    def cancel(self) -> None:
        if self.task is not None:
            self.task.cancel()

    def _end(self) -> None:
        self.task = None
        self._panel.set_busy(False)
        self.changed.emit()
