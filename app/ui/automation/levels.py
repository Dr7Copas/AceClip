"""Leitura do áudio em background para as janelas de automação (uma leitura por vez)."""

from collections.abc import Callable, Iterable

from app.application.ports import WaveformProvider
from app.application.task_manager import TaskContext, TaskHandle
from app.application.use_cases.silence_cut import LevelKey
from app.domain.media import ThumbnailError
from app.domain.project import AceClipProject
from app.ui.tasks import TaskRunner

READING = "Lendo o áudio… (a primeira vez de uma gravação longa demora mais)"


class LevelLoader:
    """Guarda os níveis lidos enquanto a janela está aberta; ``reset`` ao fechá-la."""

    def __init__(self, waveforms: WaveformProvider | None, runner: TaskRunner, title: str) -> None:
        self.waveforms = waveforms
        self.levels: dict[LevelKey, bytes] = {}
        self._runner = runner
        self._title = title
        self._task: TaskHandle | None = None
        self._session = 0

    @property
    def busy(self) -> bool:
        return self._task is not None

    def load(
        self,
        project: AceClipProject,
        keys: Iterable[LevelKey],
        finished: Callable[[str | None], None],
    ) -> None:
        """``finished`` recebe a mensagem de erro, ou ``None`` para refazer a conta (também se
        a janela foi fechada e reaberta durante a leitura)."""
        provider, session = self.waveforms, self._session
        wanted = [(project.media_by_id[media], index) for media, index in sorted(keys)]

        def work(context: TaskContext) -> dict[LevelKey, bytes]:
            result = {}
            for source, index in wanted:
                levels = provider.peaks(source, index, context.raise_if_cancelled)
                if levels is None:
                    raise ThumbnailError(f"Arquivo não encontrado: {source.display_name}")
                result[(source.media_id, index)] = levels
            return result

        def done(levels: dict[LevelKey, bytes]) -> None:
            self._task = None
            if session == self._session:
                self.levels |= levels
            finished(None)

        def failed(message: str) -> None:
            self._task = None
            finished(message if session == self._session else None)

        def cancelled() -> None:
            self._task = None
            if session != self._session:
                finished(None)

        self._task = self._runner.run_with_context(
            self._title, work, done, failed, on_cancel=cancelled
        )

    def reset(self) -> None:
        self._session += 1
        self.levels = {}
        if self._task is not None:
            self._task.cancel()
