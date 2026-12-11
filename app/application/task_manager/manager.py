"""Execução de tarefas longas em threads, com progresso, cancelamento, logs e erros.

Eventos são entregues aos ouvintes **na thread da tarefa**; a interface deve usar
o adaptador Qt (``app/ui/tasks``), que leva os eventos para a thread da interface.
``FINISHED`` é entregue antes de ``wait()``/``result()`` retornarem; por isso um ouvinte
nunca deve chamar ``wait()``/``result()`` da própria tarefa (travaria).
Trabalho pesado de CPU ou externo (ex.: FFmpeg) deve rodar em subprocesso dentro da tarefa.
"""

import logging
import threading
import time
import uuid
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any, Generic, TypeVar

from app.application.task_manager.models import (
    CancellationToken,
    TaskCancelled,
    TaskEvent,
    TaskEventKind,
    TaskProgress,
    TaskSnapshot,
    TaskStatus,
)

T = TypeVar("T")
TaskListener = Callable[[TaskEvent], None]

DEFAULT_MAX_WORKERS = 2

_logger = logging.getLogger(__name__)


class TaskManagerClosedError(RuntimeError):
    pass


class TaskContext:
    """Entregue à função da tarefa: relatar progresso e consultar cancelamento."""

    def __init__(self, handle: "TaskHandle[Any]") -> None:
        self._handle = handle
        self.cancellation = handle.cancellation
        self.logger = logging.getLogger(f"app.tasks.{handle.name}")

    def report_progress(self, fraction: float | None = None, message: str = "") -> None:
        self._handle._set_progress(TaskProgress(fraction, message))

    def raise_if_cancelled(self) -> None:
        self.cancellation.raise_if_cancelled()


class TaskHandle(Generic[T]):
    def __init__(self, name: str, notify: Callable[[TaskEvent], None]) -> None:
        self.task_id = str(uuid.uuid4())
        self.name = name
        self.cancellation = CancellationToken()
        self._notify = notify
        self._lock = threading.Lock()
        self._status = TaskStatus.PENDING
        self._progress = TaskProgress()
        self._result: T | None = None
        self._error: BaseException | None = None
        self._done = threading.Event()

    # --- consulta (qualquer thread) ---
    @property
    def status(self) -> TaskStatus:
        with self._lock:
            return self._status

    @property
    def error(self) -> BaseException | None:
        with self._lock:
            return self._error

    def snapshot(self) -> TaskSnapshot:
        with self._lock:
            return TaskSnapshot(
                task_id=self.task_id,
                name=self.name,
                status=self._status,
                progress=self._progress,
                error_message=str(self._error) if self._error else None,
            )

    def cancel(self) -> None:
        self.cancellation.cancel()

    def wait(self, timeout: float | None = None) -> bool:
        return self._done.wait(timeout)

    def result(self, timeout: float | None = None) -> T:
        """Resultado da tarefa; relança o erro dela ou ``TaskCancelled``."""
        if not self._done.wait(timeout):
            raise TimeoutError(f"Tarefa '{self.name}' não terminou em {timeout}s")
        with self._lock:
            if self._status is TaskStatus.CANCELLED:
                raise TaskCancelled
            if self._error is not None:
                raise self._error
            return self._result  # type: ignore[return-value]

    # --- uso interno do gerenciador ---
    def _try_start(self) -> bool:
        """PENDING -> RUNNING de forma atômica; False se cancelada ou já finalizada."""
        with self._lock:
            if self._status is not TaskStatus.PENDING or self.cancellation.is_cancelled:
                return False
            self._status = TaskStatus.RUNNING
            return True

    def _set_progress(self, progress: TaskProgress) -> None:
        with self._lock:
            if self._status is not TaskStatus.RUNNING:
                return
            self._progress = progress
        self._notify(TaskEvent(TaskEventKind.PROGRESS, self.snapshot()))

    def _finish(
        self,
        status: TaskStatus,
        result: T | None,
        error: BaseException | None,
        *,
        only_if_pending: bool = False,
    ) -> bool:
        """Finaliza uma única vez (chamadas seguintes são ignoradas). Devolve se finalizou."""
        with self._lock:
            if self._status.is_finished:
                return False
            if only_if_pending and self._status is not TaskStatus.PENDING:
                return False
            self._status = status
            self._result = result
            self._error = error
            if status is TaskStatus.SUCCEEDED:
                self._progress = TaskProgress(1.0, self._progress.message)
        # Notificar antes de liberar quem espera: quando result()/wait()/shutdown()
        # retornam, todos os ouvintes já viram FINISHED.
        self._notify(TaskEvent(TaskEventKind.FINISHED, self.snapshot()))
        self._done.set()
        return True


class TaskManager:
    def __init__(self, max_workers: int = DEFAULT_MAX_WORKERS) -> None:
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="aceclip")
        self._listeners: list[TaskListener] = []
        self._tasks: dict[str, TaskHandle[Any]] = {}
        self._lock = threading.Lock()
        self._closed = False

    def add_listener(self, listener: TaskListener) -> Callable[[], None]:
        """Registra um ouvinte de eventos; devolve função para removê-lo."""
        with self._lock:
            self._listeners.append(listener)

        def remove() -> None:
            with self._lock:
                if listener in self._listeners:
                    self._listeners.remove(listener)

        return remove

    def submit(self, name: str, function: Callable[[TaskContext], T]) -> TaskHandle[T]:
        handle: TaskHandle[T] = TaskHandle(name, self._emit)
        with self._lock:
            if self._closed:
                raise TaskManagerClosedError("O gerenciador de tarefas já foi encerrado")
            self._tasks[handle.task_id] = handle
            future: Future[None] = self._executor.submit(self._run, handle, function)
        future.add_done_callback(lambda _f: self._forget(handle.task_id))
        _logger.info("Tarefa '%s' (%s) enfileirada", name, handle.task_id)
        return handle

    def active_tasks(self) -> list[TaskSnapshot]:
        with self._lock:
            handles = list(self._tasks.values())
        return [handle.snapshot() for handle in handles]

    def shutdown(self, wait: bool = True, timeout: float | None = None) -> bool:
        """Cancela tudo e encerra. Devolve ``False`` se tarefas ainda rodavam após ``timeout``."""
        with self._lock:
            self._closed = True
            handles = list(self._tasks.values())
        for handle in handles:
            handle.cancel()
        self._executor.shutdown(wait=False, cancel_futures=True)
        # Tarefas que nunca começaram não passam por _run: finalizar como canceladas.
        for handle in handles:
            handle._finish(TaskStatus.CANCELLED, None, None, only_if_pending=True)
        if not wait:
            return True
        deadline = None if timeout is None else time.monotonic() + timeout
        for handle in handles:
            remaining = None if deadline is None else max(0.0, deadline - time.monotonic())
            if not handle.wait(remaining):
                _logger.warning("Tarefa '%s' não terminou no encerramento", handle.name)
                return False
        return True

    # --- interno ---
    def _run(self, handle: TaskHandle[T], function: Callable[[TaskContext], T]) -> None:
        if not handle._try_start():
            if handle._finish(TaskStatus.CANCELLED, None, None, only_if_pending=True):
                _logger.info("Tarefa '%s' cancelada antes de começar", handle.name)
            return

        self._emit(TaskEvent(TaskEventKind.STARTED, handle.snapshot()))
        started = time.monotonic()
        try:
            result = function(TaskContext(handle))
        except TaskCancelled:
            handle._finish(TaskStatus.CANCELLED, None, None)
            _logger.info("Tarefa '%s' cancelada", handle.name)
        except Exception as error:
            _logger.exception("Tarefa '%s' falhou", handle.name)
            handle._finish(TaskStatus.FAILED, None, error)
        else:
            handle._finish(TaskStatus.SUCCEEDED, result, None)
            _logger.info("Tarefa '%s' concluída em %.2fs", handle.name, time.monotonic() - started)

    def _emit(self, event: TaskEvent) -> None:
        with self._lock:
            listeners = list(self._listeners)
        for listener in listeners:
            try:
                listener(event)
            except Exception:
                # Um ouvinte com defeito não pode derrubar a tarefa nem os outros ouvintes.
                _logger.exception("Ouvinte de tarefas falhou ao tratar %s", event.kind)

    def _forget(self, task_id: str) -> None:
        with self._lock:
            self._tasks.pop(task_id, None)
