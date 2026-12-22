"""Abrir e salvar projetos sem travar a janela (Etapa 7.5).

O disco (ler, gravar, backup de formato antigo) roda em background; escolher o arquivo,
gerar os bytes do projeto e trocar o documento aberto ficam na thread da interface. Um de
cada vez: enquanto abre ou salva, as ações de projeto ficam desligadas.

Ficam síncronos (podem travar num disco de rede parado): o Salvar escolhido na pergunta
antes de trocar ou fechar um projeto, e os fluxos que criam projetos.
"""

import time
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEventLoop, QObject, Signal
from PySide6.QtWidgets import QStatusBar

from app.application.ports import UserPrompts
from app.application.task_manager import TaskHandle
from app.application.use_cases import Workspace
from app.ui.tasks import TaskRunner


class ProjectIo(QObject):
    changed = Signal()  # começou ou terminou (as ações de projeto mudam)

    def __init__(
        self, workspace: Workspace, runner: TaskRunner, prompts: UserPrompts, status: QStatusBar
    ) -> None:
        super().__init__()
        self._workspace = workspace
        workspace.before_release = self.wait
        self._runner = runner
        self._prompts = prompts
        self._status = status
        self._task: TaskHandle | None = None
        self.saving = False

    @property
    def busy(self) -> bool:
        return self._task is not None

    def open(self, path: Path | None = None) -> None:
        if self.busy:
            return
        chosen = self._workspace.choose_open(path)
        if chosen is None:
            return
        workspace = self._workspace
        before = workspace.document  # um projeto aberto no meio (recuperação) vence
        state = before.project.state() if before is not None else None

        def done(result) -> None:
            self._end("")
            if workspace.document is not before:
                return
            # mexeu no projeto atual enquanto o outro era lido: pergunta de novo
            edited = before is not None and before.project.state() != state
            if edited and not workspace.release_current():
                self._status.showMessage("Abertura cancelada.")
                return
            workspace.finish_open(*result)

        def failed(message: str) -> None:
            self._end("")
            if workspace.document is before:
                self._prompts.show_error("Abrir projeto", message)

        self._start(f"Abrindo {chosen.name}…", "Abrir projeto", lambda: workspace.load(chosen),
                    done, failed)  # fmt: skip

    def save(self, as_new: bool = False) -> bool:
        """Devolve True se começou a salvar."""
        if self.busy:
            return False
        workspace = self._workspace
        document = workspace.document
        pending = workspace.choose_save(as_new)
        if document is None or pending is None:
            return False

        def done(backup) -> None:
            self._end(f"Projeto salvo: {pending.target}")
            workspace.finish_save(document, pending, backup)

        def failed(message: str) -> None:
            self._end("O projeto não foi salvo.")
            self._prompts.show_error("Salvar projeto", message)

        self.saving = True
        self._start("Salvando o projeto…", "Salvar projeto",
                    lambda: workspace.write_save(pending), done, failed)  # fmt: skip
        return True

    def wait(self, timeout: float = 120.0) -> None:
        """Antes de liberar o projeto (fechar, trocar, criar, recuperar): um salvamento em
        andamento termina primeiro e é marcado como salvo (dois salvamentos no mesmo arquivo
        ao mesmo tempo disputariam a troca do arquivo)."""
        deadline = time.monotonic() + timeout
        while self._task is not None and self.saving and time.monotonic() < deadline:
            self._task.wait(0.05)
            # entrega o "salvou" sem deixar cliques entrarem no meio
            QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents, 50)

    def _start(self, message, name, work, done, failed) -> None:
        self._status.showMessage(message)
        self._task = self._runner.run(name, work, done, failed)
        self.changed.emit()

    def _end(self, message: str) -> None:
        self._task = None
        self.saving = False
        self._status.showMessage(message)
        self.changed.emit()
