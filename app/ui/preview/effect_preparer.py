"""Prepara em background, um por vez, os trechos com efeitos logo à frente do cursor."""

import time
from bisect import bisect_right
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from app.application.task_manager import TaskContext, TaskHandle
from app.application.use_cases import ExportService
from app.application.use_cases.effect_preview import EffectChunk, chunk_plan, effect_chunks
from app.domain.export.plan import RenderPlan
from app.domain.project import AceClipProject
from app.ui.tasks import TaskRunner

DEBOUNCE_MS = 400  # espera a edição ou o cursor parar
AHEAD_SECONDS = 30  # só o que está perto: nunca a timeline inteira
MAX_REMEMBERED = 600
PREPARING = "Preparando efeitos…"


class EffectPreparer(QObject):
    ready = Signal()
    status_changed = Signal(str)  # vazio = nada em andamento

    def __init__(
        self,
        export: ExportService,
        runner: TaskRunner,
        folder: Path,
        suspended: Callable[[], bool] = lambda: False,
        parent: QObject | None = None,
        now: Callable[[], float] = time.monotonic,
    ) -> None:
        super().__init__(parent)
        self._export = export
        self._runner = runner
        self._folder = folder
        self._suspended = suspended
        self._now = now
        self.chunks: tuple[EffectChunk, ...] = ()
        self._starts: list[int] = []
        self._key: tuple | None = None
        self._project: AceClipProject | None = None
        self._plans: dict[int, RenderPlan] = {}  # só os pedaços já consultados
        self._paths: dict[int, Path] = {}
        self._done: dict[RenderPlan, Path] = {}  # vale entre edições: a chave é o conteúdo
        self._failed: set[RenderPlan] = set()
        self._frame = 0
        self._playing = False
        self._looked = 0  # cursor na última vez em que a fila foi conferida
        self._enabled = True
        self._task: TaskHandle | None = None
        self._making: RenderPlan | None = None
        self._began = 0.0
        self._cost = 0.6  # segundos de preparo por segundo de vídeo (medido a cada trecho)
        self._status = ""
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(DEBOUNCE_MS)
        self._timer.timeout.connect(self.pump)

    # --- consulta ---
    def index_at(self, frame: int) -> int | None:
        index = bisect_right(self._starts, frame) - 1
        return index if index >= 0 and frame < self.chunks[index].end else None

    def next_index(self, frame: int) -> int | None:
        index = bisect_right(self._starts, frame)
        return index if index < len(self.chunks) else None

    def path(self, index: int | None) -> Path | None:
        if index is None:
            return None
        self._plan(index)
        return self._paths.get(index)

    # --- estado externo ---
    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        self.pump()

    def update(self, project: AceClipProject, frame: int, playing: bool) -> None:
        # as partes do projeto são trocadas, nunca alteradas: comparar é barato
        key = (id(project), project.timeline, project.captions, project.caption_style,
               project.overlays, project.frame_rate, project.resolution, project.media)  # fmt: skip
        # tocando, basta olhar de novo uma vez por segundo
        step = project.frame_rate.as_float() if playing and self._playing else 1
        moved = abs(frame - self._looked) >= step or playing != self._playing
        self._project, self._frame, self._playing = project, frame, playing
        if key != self._key:
            self._key = key
            self.chunks = effect_chunks(project)
            self._starts = [chunk.start for chunk in self.chunks]
            self._plans.clear()
            self._paths.clear()
            self._looked = frame
            self._timer.start()
        elif moved and playing:
            self._looked = frame
            self.pump()
        elif moved:
            self._looked = frame
            self._timer.start()

    def forget(self, path: Path) -> None:
        """O arquivo sumiu ou não abre: fazer de novo."""
        self._done = {plan: found for plan, found in self._done.items() if found != path}
        self._paths = {index: found for index, found in self._paths.items() if found != path}
        self._timer.start()

    def clear(self) -> None:
        self._project = self._key = None
        self.chunks, self._starts = (), []
        for kept in (self._plans, self._paths, self._done, self._failed):
            kept.clear()
        self._timer.stop()
        self._cancel()

    # --- fila ---
    def pump(self) -> None:
        """Começa o próximo trecho que falta, se houver e se puder."""
        if not self._enabled or self._suspended() or not self._export.available:
            self._cancel()
            return
        wanted = [] if self._project is None else self._wanted()
        if self._task is not None:
            if any(self._plans[index] == self._making for index in wanted):
                return
            self._cancel()  # a edição ou o cursor deixou este para trás
        if wanted:
            self._start(self._plans[wanted[0]])
        else:
            self._report("")

    def _wanted(self) -> list[int]:
        fps = self._project.frame_rate.as_float()
        found = []
        first = self.index_at(self._frame)
        index = first if first is not None else self.next_index(self._frame)
        while index is not None and index < len(self.chunks):
            chunk = self.chunks[index]
            if chunk.start > self._frame + AHEAD_SECONDS * fps:
                break
            plan = self._plan(index)
            if self._task is not None and plan == self._making:
                # já começou: vale enquanto sobrar um pedaço dele para mostrar
                late = self._playing and chunk.end - fps <= self._frame
            else:
                # tocando, não vale começar o que o cursor alcança antes de ficar pronto
                needed = (chunk.end - chunk.start) * self._cost
                late = self._playing and chunk.start < self._frame + needed
            if index not in self._paths and plan not in self._failed and not late:
                found.append(index)
            index += 1
        return found

    def _plan(self, index: int) -> RenderPlan:
        plan = self._plans.get(index)
        if plan is None:
            plan = self._plans[index] = chunk_plan(self._project, self.chunks[index])
            if plan in self._done:
                self._paths[index] = self._done[plan]
        return plan

    def _start(self, plan: RenderPlan) -> None:
        began = self._began = self._now()
        export, folder = self._export, self._folder

        def render(context: TaskContext) -> Path | None:
            return export.preview(plan, folder, context.raise_if_cancelled)

        def done(path: Path | None) -> None:
            if self._making is not plan:
                return  # cancelado enquanto terminava
            self._task = self._making = None
            if path is None:
                self._failed.add(plan)
            else:
                self._remember(plan, path)
                self._cost = (self._cost + self._spent(plan, began)) / 2
            self.pump()

        def failed(_message: str) -> None:
            if self._making is plan:
                self._task = self._making = None
                self._failed.add(plan)  # fica o original; o detalhe está no log
                self.pump()

        self._making = plan
        self._report(PREPARING)
        self._task = self._runner.run_with_context("Efeitos do preview", render, done, failed)

    def _remember(self, plan: RenderPlan, path: Path) -> None:
        while len(self._done) >= MAX_REMEMBERED:
            self._done.pop(next(iter(self._done)))
        self._done[plan] = path
        for index, known in self._plans.items():
            if known == plan:
                self._paths[index] = path
        self.ready.emit()

    def _spent(self, plan: RenderPlan, began: float) -> float:
        return (self._now() - began) / (plan.total_frames / plan.frame_rate.as_float())

    def _cancel(self) -> None:
        if self._task is not None:
            self._task.cancel()
            # não terminou, mas já custou isto: o próximo não pode ser estimado abaixo
            self._cost = max(self._cost, self._spent(self._making, self._began))
        self._task = self._making = None
        self._report("")

    def _report(self, text: str) -> None:
        if text != self._status:
            self._status = text
            self.status_changed.emit(text)
