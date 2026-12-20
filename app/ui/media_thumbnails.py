"""Miniaturas da lista de mídia: uma por arquivo, em background, sem repetir as prontas."""

from pathlib import Path

from PySide6.QtCore import QObject

from app.application.ports import ThumbnailProvider
from app.application.task_manager import TaskContext, TaskHandle
from app.application.use_cases import ProjectDocument
from app.domain.media import MediaSource
from app.ui.screens.media_panel import MediaPanel
from app.ui.tasks import TaskRunner


class MediaThumbnails(QObject):
    def __init__(
        self,
        provider: ThumbnailProvider | None,
        runner: TaskRunner,
        panel: MediaPanel,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._provider = provider
        self.runner = runner
        self._panel = panel
        self.tasks: dict[str, TaskHandle] = {}
        self._done: set[str] = set()  # prontas ou sem miniatura: não repetir

    def refresh(self, document: ProjectDocument) -> None:
        if self._provider is None:
            return
        sources = {source.media_id: source for source in document.project.media}
        for media_id in list(self.tasks):
            if media_id not in sources:  # mídia removida
                self.tasks.pop(media_id).cancel()
        for media_id, source in sources.items():
            if media_id not in self._done and media_id not in self.tasks:
                self._request(source)

    def reset(self) -> None:
        for handle in self.tasks.values():
            handle.cancel()
        self.tasks.clear()
        self._done.clear()

    def _request(self, source: MediaSource) -> None:
        provider = self._provider
        media_id = source.media_id

        def create(context: TaskContext) -> Path | None:
            return provider.thumbnail(source, context.raise_if_cancelled)

        def done(path: Path | None) -> None:
            if self.tasks.pop(media_id, None) is None:
                return  # pedido cancelado: o projeto mudou
            self._done.add(media_id)
            if path is not None:
                self._panel.set_thumbnail(media_id, path)

        def failed(_message: str) -> None:
            if self.tasks.pop(media_id, None) is not None:
                self._done.add(media_id)  # fica o espaço reservado; detalhe no log

        self.tasks[media_id] = self.runner.run_with_context("Miniatura", create, done, failed)
