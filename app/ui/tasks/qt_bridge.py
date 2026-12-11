"""Leva eventos do gerenciador de tarefas para a thread da interface via sinais Qt.

O gerenciador chama os ouvintes na thread da tarefa. Este objeto vive na thread
da interface; sinais emitidos de outra thread chegam aos slots conectados por
conexão enfileirada (``AutoConnection``), então widgets podem atualizar-se com
segurança. Em widgets, prefira conectar a métodos de QObject (o receptor
define a thread de entrega e a conexão cai junto com ele).
Nenhuma regra de negócio aqui: apenas transporte de ``TaskSnapshot``.
"""

from PySide6.QtCore import QObject, Signal

from app.application.task_manager import TaskEvent, TaskEventKind, TaskManager


class QtTaskBridge(QObject):
    task_started = Signal(object)  # TaskSnapshot
    task_progress = Signal(object)  # TaskSnapshot
    task_finished = Signal(object)  # TaskSnapshot

    def __init__(self, manager: TaskManager, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._remove_listener = manager.add_listener(self._on_event)
        self.destroyed.connect(self._remove_listener)

    def detach(self) -> None:
        """Para de receber eventos (idempotente)."""
        self._remove_listener()

    def _on_event(self, event: TaskEvent) -> None:
        signal = {
            TaskEventKind.STARTED: self.task_started,
            TaskEventKind.PROGRESS: self.task_progress,
            TaskEventKind.FINISHED: self.task_finished,
        }[event.kind]
        signal.emit(event.snapshot)
