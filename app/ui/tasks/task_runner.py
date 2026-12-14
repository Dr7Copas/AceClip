"""Roda funções no ``TaskManager`` e entrega o resultado na thread da interface."""

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, Slot

from app.application.task_manager import TaskCancelled, TaskHandle, TaskManager, TaskSnapshot
from app.ui.tasks.qt_bridge import QtTaskBridge

# FINISHED chega aos ouvintes um instante antes de result() ficar disponível;
# o slot roda na thread da interface, então esperar um pouco é seguro.
RESULT_WAIT_SECONDS = 1.0

_Pending = tuple[TaskHandle[Any], Callable[[Any], None], Callable[[str], None]]


class TaskRunner(QObject):
    def __init__(self, manager: TaskManager, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._manager = manager
        self._bridge = QtTaskBridge(manager, self)
        self._bridge.task_finished.connect(self._on_finished)
        self._pending: dict[str, _Pending] = {}

    def run(
        self,
        name: str,
        function: Callable[[], Any],
        on_success: Callable[[Any], None],
        on_error: Callable[[str], None],
    ) -> TaskHandle[Any]:
        """``function`` roda em background; os callbacks rodam na thread da interface.

        Tarefas canceladas não chamam nenhum callback.
        """
        handle = self._manager.submit(name, lambda _ctx: function())
        # Sem corrida: FINISHED vem de outra thread por conexão enfileirada, então o slot
        # só roda depois que este método (na thread da interface) registrar a tarefa.
        self._pending[handle.task_id] = (handle, on_success, on_error)
        return handle

    @property
    def pending_count(self) -> int:
        return len(self._pending)

    @Slot(object)
    def _on_finished(self, snapshot: TaskSnapshot) -> None:
        entry = self._pending.pop(snapshot.task_id, None)
        if entry is None:
            return
        handle, on_success, on_error = entry
        try:
            result = handle.result(RESULT_WAIT_SECONDS)
        except TaskCancelled:
            return
        except Exception as error:
            on_error(str(error) or type(error).__name__)
            return
        on_success(result)
