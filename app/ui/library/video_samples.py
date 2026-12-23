"""Uma imagem de um vídeo do usuário, em background e só do que está escolhido."""

from collections.abc import Callable
from pathlib import Path

from app.application.ports import ThumbnailProvider
from app.application.task_manager import TaskContext, TaskHandle
from app.application.use_cases import MediaImporter
from app.ui.tasks import TaskRunner


class VideoSamples:
    def __init__(
        self,
        importer: MediaImporter | None,
        thumbnails: ThumbnailProvider | None,
        runner: TaskRunner,
    ) -> None:
        self._importer = importer
        self._thumbnails = thumbnails
        self._runner = runner
        self._task: TaskHandle | None = None

    def request(self, path: Path, show: Callable[[Path], None]) -> None:
        """Cancela o pedido anterior. Sem FFmpeg ou com o arquivo ruim, não mostra nada."""
        self.cancel()
        importer, thumbnails = self._importer, self._thumbnails
        if importer is None or not importer.available or thumbnails is None:
            return

        def work(context: TaskContext) -> Path | None:
            check = context.raise_if_cancelled
            batch = importer.read([path], check_cancelled=check)
            return thumbnails.thumbnail(batch.sources[0], check) if batch.sources else None

        def done(image: Path | None) -> None:
            if image is not None:
                show(image)

        self._task = self._runner.run_with_context(
            "Amostra da Biblioteca", work, done, lambda _message: None
        )

    def cancel(self) -> None:
        if self._task is not None:
            self._task.cancel()
            self._task = None
