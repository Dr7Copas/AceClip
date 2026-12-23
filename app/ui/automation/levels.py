"""Leituras em background para as janelas de automação (uma por vez)."""

from collections.abc import Callable, Iterable

from app.application.ports import WaveformProvider
from app.application.task_manager import TaskContext, TaskHandle, TaskProgress
from app.application.use_cases.silence_cut import LevelKey
from app.domain.media import ThumbnailError
from app.domain.project import AceClipProject
from app.ui.tasks import TaskRunner

READING = "Lendo o áudio… (a primeira vez de uma gravação longa demora mais)"


class BackgroundCache:
    """Guarda o que foi lido enquanto a janela está aberta; ``reset`` ao fechá-la."""

    def __init__(self, runner: TaskRunner, title: str) -> None:
        self.found: dict = {}
        self._runner = runner
        self._title = title
        self._task: TaskHandle | None = None
        self._session = 0

    @property
    def busy(self) -> bool:
        return self._task is not None

    def run(
        self,
        work: Callable[[TaskContext], dict],
        finished: Callable[[str | None], None],
        progressed: Callable[[float], None] | None = None,
    ) -> None:
        """``finished`` recebe a mensagem de erro, ou ``None`` para refazer a conta (também se
        a janela foi fechada e reaberta durante a leitura)."""
        session = self._session

        def done(found: dict) -> None:
            self._task = None
            if session == self._session:
                self.found |= found
            finished(None)

        def failed(message: str) -> None:
            self._task = None
            finished(message if session == self._session else None)

        def cancelled() -> None:
            self._task = None
            if session != self._session:
                finished(None)

        def moved(progress: TaskProgress) -> None:
            if progressed and progress.fraction is not None and session == self._session:
                progressed(progress.fraction)

        self._task = self._runner.run_with_context(
            self._title, work, done, failed, on_cancel=cancelled, on_progress=moved
        )

    def reset(self) -> None:
        self._session += 1
        self.found = {}
        if self._task is not None:
            self._task.cancel()


class LevelLoader(BackgroundCache):
    """Níveis de volume das faixas de áudio."""

    def __init__(self, waveforms: WaveformProvider | None, runner: TaskRunner, title: str) -> None:
        super().__init__(runner, title)
        self.waveforms = waveforms

    @property
    def levels(self) -> dict[LevelKey, bytes]:
        return self.found

    def load(
        self,
        project: AceClipProject,
        keys: Iterable[LevelKey],
        finished: Callable[[str | None], None],
    ) -> None:
        provider = self.waveforms
        wanted = [(project.media_by_id[media], index) for media, index in sorted(keys)]

        def work(context: TaskContext) -> dict[LevelKey, bytes]:
            result = {}
            for source, index in wanted:
                levels = provider.peaks(source, index, context.raise_if_cancelled)
                if levels is None:
                    raise ThumbnailError(f"Arquivo não encontrado: {source.display_name}")
                result[(source.media_id, index)] = levels
            return result

        self.run(work, finished)
