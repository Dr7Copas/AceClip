"""Formas de onda e quadros dos clipes, pedidos em background e guardados em memória.

O desenho da timeline pergunta; se ainda não há dado, recebe None, desenha o fundo e um
pedido entra na fila. Quando chega, ``changed`` faz a timeline redesenhar.
"""

from collections import OrderedDict
from collections.abc import Callable
from fractions import Fraction
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QPixmap

from app.application.ports import ThumbnailProvider, WaveformProvider
from app.application.task_manager import TaskContext, TaskHandle
from app.domain.media import MediaSource
from app.ui.tasks import TaskRunner

MAX_PENDING = 48  # o resto é pedido de novo no próximo desenho
MAX_FRAMES = 400  # ~6 MB de quadros 160x90 em memória; os mais antigos saem


class ClipVisuals(QObject):
    changed = Signal()

    def __init__(
        self,
        thumbnails: ThumbnailProvider | None,
        waveforms: WaveformProvider | None,
        runner: TaskRunner,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._thumbnails = thumbnails
        self._waveforms = waveforms
        self._runner = runner
        self._peaks: dict[tuple[str, int], bytes] = {}
        self._frames: OrderedDict[tuple[str, int], QPixmap] = OrderedDict()
        self._failed: set[tuple[Any, ...]] = set()
        self._pending: dict[tuple[Any, ...], TaskHandle] = {}

    def peaks(self, source: MediaSource, stream_index: int) -> bytes | None:
        key = (source.media_id, stream_index)
        if key in self._peaks or self._waveforms is None:
            return self._peaks.get(key)
        provider = self._waveforms
        self._request(
            ("onda", *key),
            lambda check: provider.peaks(source, stream_index, check),
            lambda data: self._peaks.__setitem__(key, data),
        )
        return None

    def frame(self, source: MediaSource, second: int) -> QPixmap | None:
        key = (source.media_id, second)
        if key in self._frames:
            self._frames.move_to_end(key)
            return self._frames[key]
        if self._thumbnails is None:
            return None
        provider = self._thumbnails

        def store(path: Path) -> None:
            pixmap = QPixmap(str(path))
            if not pixmap.isNull():
                self._frames[key] = pixmap
                while len(self._frames) > MAX_FRAMES:
                    self._frames.popitem(last=False)  # volta do disco se precisar

        self._request(
            ("quadro", *key),
            lambda check: provider.frame_at(source, Fraction(second), check),
            store,
        )
        return None

    def reset(self) -> None:
        """Outro projeto: cancela pedidos e esquece o que estava em memória."""
        for handle in self._pending.values():
            handle.cancel()
        self._pending.clear()
        self._peaks.clear()
        self._frames.clear()
        self._failed.clear()

    @property
    def pending_count(self) -> int:
        return len(self._pending)

    def _request(
        self,
        key: tuple[Any, ...],
        produce: Callable[[Callable[[], None]], Any],
        store: Callable[[Any], None],
    ) -> None:
        if key in self._pending or key in self._failed or len(self._pending) >= MAX_PENDING:
            return

        def work(context: TaskContext) -> Any:
            return produce(context.raise_if_cancelled)

        def done(result: Any) -> None:
            if self._pending.pop(key, None) is None:
                return
            if result is None:
                self._failed.add(key)  # arquivo ausente: não insistir
                return
            store(result)
            self.changed.emit()

        def failed(_message: str) -> None:
            if self._pending.pop(key, None) is not None:
                self._failed.add(key)

        self._pending[key] = self._runner.run_with_context(
            "Visual do clipe", work, done, failed, on_cancel=lambda: self._pending.pop(key, None)
        )
