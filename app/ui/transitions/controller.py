"""Abre a janela de amostras, gera uma amostra por vez em background e aplica a escolhida
pelos mesmos pedidos da seção Transição (um passo de desfazer)."""

from pathlib import Path

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QWidget

from app.application.task_manager import TaskContext, TaskHandle
from app.application.use_cases import ExportService, Workspace
from app.application.use_cases.transition_samples import SAMPLE_PICTURES, sample_plan
from app.domain.project import AceClipProject
from app.domain.timeline import TransitionKind
from app.ui.screens.transition_section import TransitionSection
from app.ui.tasks import TaskRunner
from app.ui.transitions.gallery import TransitionGallery


class TransitionSamples(QObject):
    def __init__(
        self,
        section: TransitionSection,
        workspace: Workspace,
        export: ExportService,
        runner: TaskRunner,
        folder: Path,
        window: QWidget,
    ) -> None:
        super().__init__(window)
        self.gallery: TransitionGallery | None = None
        self._section = section
        self._workspace = workspace
        self._export = export
        self._runner = runner
        self._folder = folder
        self._window = window
        self._queue: list[TransitionKind] = []
        self._total = 0
        self._task: TaskHandle | None = None
        section.samples_requested.connect(self.open)

    def open(self, clip_id: str) -> None:
        document = self._workspace.document
        if document is None or self.gallery is not None:
            return
        chosen = self._section.chosen()
        gallery = TransitionGallery(
            chosen.kind if chosen else None,
            self._section.chosen_direction(),
            SAMPLE_PICTURES,
            self._window,
        )
        self.gallery = gallery
        project = document.project
        gallery.direction_changed.connect(
            lambda _d: self._prepare(
                project, clip_id, [k for k in gallery.buttons if k.directional]
            )
        )
        gallery.use_requested.connect(
            lambda *choice: self._section.changed.emit(clip_id, self._section.built(*choice))
        )
        gallery.use_everywhere_requested.connect(
            lambda *choice: self._section.apply_all_requested.emit(
                clip_id, self._section.built(*choice)
            )
        )
        gallery.finished.connect(self._closed)
        gallery.show_chosen()
        gallery.open()  # trava a janela principal: o corte não muda com as amostras abertas
        self._prepare(project, clip_id, list(gallery.buttons))

    def _prepare(self, project: AceClipProject, clip_id: str, kinds: list[TransitionKind]) -> None:
        """O que faltava da vez anterior continua na fila (a direção pode mudar no meio)."""
        assert self.gallery is not None
        for kind in kinds:
            self.gallery.clear_sample(kind)
        self._queue = list(dict.fromkeys([*kinds, *self._queue]))
        self._total = len(self._queue)
        if self._task is not None:
            self._task.cancel()
            self._task = None
        self._next(project, clip_id)

    def _next(self, project: AceClipProject, clip_id: str) -> None:
        gallery = self.gallery
        if gallery is None:
            return
        gallery.set_progress(self._total - len(self._queue), self._total)
        if not self._queue:
            return
        kind = self._queue[0]
        plan = sample_plan(project, clip_id, kind, gallery.direction())
        handle: TaskHandle | None = None

        def work(context: TaskContext) -> Path | None:
            if plan is None:
                return None
            return self._export.strip(
                plan, SAMPLE_PICTURES, self._folder, context.raise_if_cancelled
            )

        def done(path: Path | None) -> None:
            if handle is None or handle is not self._task or self.gallery is not gallery:
                return  # trocada por outra direção, ou janela fechada
            self._task = None
            self._queue.pop(0)
            gallery.show_sample(kind, path)
            self._next(project, clip_id)

        handle = self._task = self._runner.run_with_context(
            "Amostra de transição", work, done, lambda _message: done(None)
        )

    def _closed(self) -> None:
        if self._task is not None:
            self._task.cancel()
            self._task = None
        self._queue = []
        gallery, self.gallery = self.gallery, None
        if gallery is not None:
            gallery.deleteLater()
