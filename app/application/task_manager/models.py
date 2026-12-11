"""Tipos do gerenciador de tarefas (sem Qt): estado, progresso, cancelamento e eventos."""

import threading
from dataclasses import dataclass
from enum import StrEnum


class TaskStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @property
    def is_finished(self) -> bool:
        return self in (TaskStatus.SUCCEEDED, TaskStatus.FAILED, TaskStatus.CANCELLED)


class TaskCancelled(Exception):
    """Levantada pela própria tarefa quando percebe o pedido de cancelamento."""


class CancellationToken:
    """Cancelamento cooperativo: a tarefa consulta o token em pontos seguros."""

    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        self._event.set()

    @property
    def is_cancelled(self) -> bool:
        return self._event.is_set()

    def raise_if_cancelled(self) -> None:
        if self._event.is_set():
            raise TaskCancelled

    def wait(self, timeout: float) -> bool:
        """Dorme até ``timeout`` segundos, acordando cedo se cancelado. Devolve ``is_cancelled``."""
        return self._event.wait(timeout)


@dataclass(frozen=True)
class TaskProgress:
    fraction: float | None = None  # 0.0–1.0; None = indeterminado
    message: str = ""

    def __post_init__(self) -> None:
        if self.fraction is not None and not 0.0 <= self.fraction <= 1.0:
            raise ValueError(f"Progresso fora de 0–1: {self.fraction}")


class TaskEventKind(StrEnum):
    STARTED = "started"
    PROGRESS = "progress"
    FINISHED = "finished"


@dataclass(frozen=True)
class TaskSnapshot:
    """Cópia imutável do estado de uma tarefa num instante (segura entre threads)."""

    task_id: str
    name: str
    status: TaskStatus
    progress: TaskProgress
    error_message: str | None = None


@dataclass(frozen=True)
class TaskEvent:
    kind: TaskEventKind
    snapshot: TaskSnapshot
