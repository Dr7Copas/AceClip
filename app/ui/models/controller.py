"""Liga a janela "Modelos de IA" ao ``ModelManager``: consentimento, tarefas e erros."""

from collections.abc import Callable
from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QWidget

from app.application.ports import UserPrompts
from app.application.task_manager import TaskContext, TaskHandle, TaskProgress
from app.application.use_cases import ModelManager
from app.domain.models import ModelError, ModelSpec
from app.ui.models.dialog import ModelsDialog, describe_size
from app.ui.tasks import TaskRunner

ChooseFile = Callable[[QWidget, ModelSpec], Path | None]


def choose_model_file(parent: QWidget, spec: ModelSpec) -> Path | None:
    path, _ = QFileDialog.getOpenFileName(
        parent, f"Instalar {spec.name}", "", f"Modelo ({spec.file_name});;Todos (*)"
    )
    return Path(path) if path else None


def consent_message(spec: ModelSpec, destination: Path | None) -> str:
    return (
        f"Baixar o modelo {spec.name}?\n\n"
        f"Arquivo: {spec.file_name}\n"
        f"Origem: {spec.host}\n{spec.url}\n"
        f"Tamanho: {describe_size(spec.size)}\n"
        f"Licença: {spec.license_name} ({spec.license_url})\n"
        f"Destino: {destination}\n\n"
        "O arquivo só é usado depois de conferido (tamanho e SHA-256)."
    )


class ModelsController:
    def __init__(
        self,
        dialog: ModelsDialog,
        manager: ModelManager,
        runner: TaskRunner,
        prompts: UserPrompts,
        *,
        on_changed: Callable[[], None] = lambda: None,
        in_use: Callable[[], bool] = lambda: False,
        choose_file: ChooseFile = choose_model_file,
    ) -> None:
        self.dialog = dialog
        self._manager = manager
        self._runner = runner
        self._prompts = prompts
        self._on_changed = on_changed
        self._in_use = in_use
        self._choose_file = choose_file
        self._tasks: dict[str, TaskHandle] = {}
        for card in dialog.cards.values():
            card.download_requested.connect(self.download)
            card.install_file_requested.connect(self.install_file)
            card.remove_requested.connect(self.remove)
            card.cancel_requested.connect(self.cancel)
        self.refresh()

    @property
    def busy(self) -> bool:
        return bool(self._tasks)

    def refresh(self) -> None:
        for model_id, card in self.dialog.cards.items():
            spec = card.spec
            card.show_state(
                self._manager.state(spec),
                self._manager.location(spec),
                self._manager.can_install,
                model_id in self._tasks,
            )

    def download(self, spec: ModelSpec) -> None:
        if spec.model_id in self._tasks:
            return
        message = consent_message(spec, self._manager.location(spec))
        if not self._prompts.confirm("Baixar modelo", message):
            return  # sem consentimento, nada é baixado
        manager = self._manager

        def work(context: TaskContext) -> Path:
            def report(fraction: float) -> None:
                done = describe_size(round(fraction * spec.size))
                context.report_progress(fraction, f"Baixando… {done} de {describe_size(spec.size)}")

            return manager.download(spec, report, context.raise_if_cancelled)

        self._start(spec, "Baixar modelo", work)

    def install_file(self, spec: ModelSpec) -> None:
        if spec.model_id in self._tasks:
            return
        source = self._choose_file(self.dialog, spec)
        if source is None:
            return
        manager = self._manager

        def work(context: TaskContext) -> Path:
            def report(fraction: float) -> None:
                context.report_progress(fraction, f"Conferindo o arquivo… {fraction:.0%}")

            return manager.install_file(spec, source, report, context.raise_if_cancelled)

        self._start(spec, "Instalar modelo", work)

    def remove(self, spec: ModelSpec) -> None:
        if self._in_use():
            self._prompts.show_error(
                "Remover modelo", "Uma análise está usando o modelo: espere terminar."
            )
            return
        size = describe_size(spec.size)
        if not self._prompts.confirm(
            "Remover modelo",
            f"Remover o {spec.name} ({size})?\n\nPara usar de novo, será preciso instalar.",
        ):
            return
        try:
            self._manager.remove(spec)
        except ModelError as error:
            self._prompts.show_error("Remover modelo", str(error))
        self._changed()

    def cancel(self, spec: ModelSpec) -> None:
        handle = self._tasks.get(spec.model_id)
        if handle is not None:
            handle.cancel()

    def cancel_all(self) -> None:
        for handle in list(self._tasks.values()):
            handle.cancel()

    def _start(self, spec: ModelSpec, title: str, work: Callable[[TaskContext], Path]) -> None:
        card = self.dialog.cards[spec.model_id]

        def finished(_path: Path) -> None:
            self._tasks.pop(spec.model_id, None)
            self._changed()

        def failed(message: str) -> None:
            self._tasks.pop(spec.model_id, None)
            self._changed()
            self._prompts.show_error(title, message)

        def cancelled() -> None:
            self._tasks.pop(spec.model_id, None)
            self._changed()

        def progress(value: TaskProgress) -> None:
            card.show_progress(value.fraction or 0.0, value.message)

        self._tasks[spec.model_id] = self._runner.run_with_context(
            title, work, finished, failed, on_cancel=cancelled, on_progress=progress
        )
        self.refresh()

    def _changed(self) -> None:
        self.refresh()
        self._on_changed()
