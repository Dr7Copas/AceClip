"""Roda funções no ``TaskManager`` e entrega o resultado na thread da interface."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QObject, Slot

from app.application.task_manager import (
    TaskCancelled,
    TaskContext,
    TaskHandle,
    TaskManager,
    TaskProgress,
    TaskSnapshot,
)
from app.ui.tasks.qt_bridge import QtTaskBridge

# FINISHED chega aos ouvintes um instante antes de result() ficar disponível;
# o slot roda na thread da interface, então esperar um pouco é seguro.
RESULT_WAIT_SECONDS = 1.0


@dataclass
class _Pending:
    handle: TaskHandle[Any]
    on_success: Callable[[Any], None]
    on_error: Callable[[str], None]
    on_cancel: Callable[[], None] | None
    on_progress: Callable[[TaskProgress], None] | None


class TaskRunner(QObject):
    def __init__(self, manager: TaskManager, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._manager = manager
        self._bridge = QtTaskBridge(manager, self)
        self._bridge.task_finished.connect(self._on_finished)
        self._bridge.task_progress.connect(self._on_progress)
        self._pending: dict[str, _Pending] = {}

    def run(
        self,
        name: str,
        function: Callable[[], Any],
        on_success: Callable[[Any], None],
        on_error: Callable[[str], None],
    ) -> TaskHandle[Any]:
        """``function`` roda em background; os callbacks rodam na thread da interface.

        Tarefas canceladas não chamam ``on_success`` nem ``on_error``.
        """
        return self.run_with_context(name, lambda _ctx: function(), on_success, on_error)

    def run_with_context(
        self,
        name: str,
        function: Callable[[TaskContext], Any],
        on_success: Callable[[Any], None],
        on_error: Callable[[str], None],
        *,
        on_cancel: Callable[[], None] | None = None,
        on_progress: Callable[[TaskProgress], None] | None = None,
    ) -> TaskHandle[Any]:
        """Como ``run``, para funções que relatam progresso e consultam cancelamento."""
        handle = self._manager.submit(name, function)
        # Sem corrida: os sinais vêm de outra thread por conexão enfileirada, então os slots
        # só rodam depois que este método (na thread da interface) registrar a tarefa.
        self._pending[handle.task_id] = _Pending(
            handle, on_success, on_error, on_cancel, on_progress
        )
        return handle

    @property
    def pending_count(self) -> int:
        return len(self._pending)

    @Slot(object)
    def _on_progress(self, snapshot: TaskSnapshot) -> None:
        entry = self._pending.get(snapshot.task_id)
        if entry is not None and entry.on_progress is not None:
            entry.on_progress(snapshot.progress)

    @Slot(object)
    def _on_finished(self, snapshot: TaskSnapshot) -> None:
        entry = self._pending.pop(snapshot.task_id, None)
        if entry is None:
            return
        try:
            result = entry.handle.result(RESULT_WAIT_SECONDS)
        except TaskCancelled:
            if entry.on_cancel is not None:
                entry.on_cancel()
            return
        except Exception as error:
            entry.on_error(str(error) or type(error).__name__)
            return
        entry.on_success(result)
