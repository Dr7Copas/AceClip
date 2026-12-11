import logging
import threading

import pytest

from app.application.task_manager import (
    CancellationToken,
    TaskCancelled,
    TaskEventKind,
    TaskManager,
    TaskManagerClosedError,
    TaskProgress,
    TaskStatus,
)

TIMEOUT = 5.0


@pytest.fixture
def manager():
    task_manager = TaskManager(max_workers=1)
    yield task_manager
    assert task_manager.shutdown(wait=True, timeout=TIMEOUT)


@pytest.fixture
def events(manager):
    received = []
    lock = threading.Lock()

    def listener(event):
        with lock:
            received.append(event)

    manager.add_listener(listener)
    return received


def kinds_for(events, task_id):
    return [e.kind for e in events if e.snapshot.task_id == task_id]


def test_task_succeeds_and_returns_result(manager, events):
    handle = manager.submit("soma", lambda ctx: 2 + 3)

    assert handle.result(TIMEOUT) == 5
    assert handle.status is TaskStatus.SUCCEEDED
    assert handle.snapshot().progress.fraction == 1.0
    assert kinds_for(events, handle.task_id) == [TaskEventKind.STARTED, TaskEventKind.FINISHED]
    assert events[-1].snapshot.status is TaskStatus.SUCCEEDED


def test_progress_events_carry_fraction_and_message(manager, events):
    def work(ctx):
        ctx.report_progress(0.25, "lendo")
        ctx.report_progress(None, "indeterminado")
        ctx.report_progress(0.75, "gravando")

    handle = manager.submit("progresso", work)
    handle.result(TIMEOUT)

    progress = [e.snapshot.progress for e in events if e.kind is TaskEventKind.PROGRESS]
    assert progress == [
        TaskProgress(0.25, "lendo"),
        TaskProgress(None, "indeterminado"),
        TaskProgress(0.75, "gravando"),
    ]


@pytest.mark.parametrize("fraction", [-0.1, 1.5])
def test_progress_out_of_range_is_rejected(fraction):
    with pytest.raises(ValueError):
        TaskProgress(fraction)


def test_invalid_progress_fails_task(manager):
    handle = manager.submit("ruim", lambda ctx: ctx.report_progress(2.0))

    with pytest.raises(ValueError):
        handle.result(TIMEOUT)
    assert handle.status is TaskStatus.FAILED


def test_cooperative_cancellation(manager, events):
    started = threading.Event()

    def work(ctx):
        started.set()
        while not ctx.cancellation.wait(0.01):
            pass
        ctx.raise_if_cancelled()

    handle = manager.submit("longa", work)
    assert started.wait(TIMEOUT)
    handle.cancel()

    with pytest.raises(TaskCancelled):
        handle.result(TIMEOUT)
    assert handle.status is TaskStatus.CANCELLED
    assert kinds_for(events, handle.task_id)[-1] is TaskEventKind.FINISHED


def test_cancel_before_start_never_runs(manager, events):
    release = threading.Event()
    ran = threading.Event()
    blocker = manager.submit("bloqueia", lambda ctx: release.wait(TIMEOUT))
    queued = manager.submit("na fila", lambda ctx: ran.set())

    queued.cancel()
    release.set()
    blocker.result(TIMEOUT)

    with pytest.raises(TaskCancelled):
        queued.result(TIMEOUT)
    assert not ran.is_set()
    assert kinds_for(events, queued.task_id) == [TaskEventKind.FINISHED]


def test_failure_is_logged_and_reraised(manager, events, caplog):
    def work(ctx):
        raise RuntimeError("disco cheio")

    with caplog.at_level(logging.ERROR, logger="app.application.task_manager.manager"):
        handle = manager.submit("falha", work)
        with pytest.raises(RuntimeError, match="disco cheio"):
            handle.result(TIMEOUT)

    assert handle.status is TaskStatus.FAILED
    assert handle.snapshot().error_message == "disco cheio"
    assert events[-1].snapshot.error_message == "disco cheio"
    assert any("falha" in r.getMessage() and r.exc_info for r in caplog.records)


def test_broken_listener_does_not_break_task_or_others(manager, events):
    def broken(event):
        raise RuntimeError("ouvinte quebrado")

    manager.add_listener(broken)
    handle = manager.submit("ok", lambda ctx: "feito")

    assert handle.result(TIMEOUT) == "feito"
    assert kinds_for(events, handle.task_id) == [TaskEventKind.STARTED, TaskEventKind.FINISHED]


def test_removed_listener_stops_receiving(manager):
    received = []
    remove = manager.add_listener(received.append)
    remove()
    remove()  # idempotente

    manager.submit("x", lambda ctx: None).result(TIMEOUT)

    assert received == []


def test_result_timeout(manager):
    release = threading.Event()
    handle = manager.submit("lenta", lambda ctx: release.wait(TIMEOUT))

    with pytest.raises(TimeoutError):
        handle.result(0.01)
    release.set()
    handle.result(TIMEOUT)


def test_finished_tasks_leave_active_list(manager):
    handle = manager.submit("rapida", lambda ctx: None)
    handle.result(TIMEOUT)

    # O callback de limpeza roda logo após o término; espera curta para evitar corrida.
    for _ in range(100):
        if not manager.active_tasks():
            break
        threading.Event().wait(0.01)
    assert manager.active_tasks() == []


def test_shutdown_cancels_running_and_pending_tasks():
    manager = TaskManager(max_workers=1)
    finished = []
    manager.add_listener(
        lambda e: finished.append(e.snapshot) if e.kind is TaskEventKind.FINISHED else None
    )
    started = threading.Event()

    def work(ctx):
        started.set()
        while not ctx.cancellation.wait(0.01):
            pass
        ctx.raise_if_cancelled()

    running = manager.submit("rodando", work)
    pending = manager.submit("pendente", lambda ctx: None)
    assert started.wait(TIMEOUT)

    assert manager.shutdown(wait=True, timeout=TIMEOUT)

    assert running.status is TaskStatus.CANCELLED
    assert pending.status is TaskStatus.CANCELLED
    ids = [s.task_id for s in finished]
    assert sorted(ids) == sorted([running.task_id, pending.task_id])  # sem FINISHED duplicado


def test_shutdown_reports_task_that_ignores_cancellation():
    manager = TaskManager(max_workers=1)
    release = threading.Event()
    started = threading.Event()

    def stubborn(ctx):
        started.set()
        release.wait(TIMEOUT)

    handle = manager.submit("teimosa", stubborn)
    assert started.wait(TIMEOUT)

    assert manager.shutdown(wait=True, timeout=0.05) is False
    release.set()
    assert handle.wait(TIMEOUT)


def test_submit_after_shutdown_raises():
    manager = TaskManager()
    manager.shutdown()

    with pytest.raises(TaskManagerClosedError):
        manager.submit("tarde", lambda ctx: None)


def test_cancellation_token():
    token = CancellationToken()
    token.raise_if_cancelled()
    assert token.wait(0.0) is False

    token.cancel()

    assert token.is_cancelled
    assert token.wait(0.0) is True
    with pytest.raises(TaskCancelled):
        token.raise_if_cancelled()


def test_status_is_finished():
    finished = {s for s in TaskStatus if s.is_finished}
    assert finished == {TaskStatus.SUCCEEDED, TaskStatus.FAILED, TaskStatus.CANCELLED}


def test_finished_event_delivered_before_result_returns(manager):
    seen = []

    def slow_listener(event):
        if event.kind is TaskEventKind.FINISHED:
            threading.Event().wait(0.05)
            seen.append(event.snapshot.task_id)

    manager.add_listener(slow_listener)
    handle = manager.submit("ordem", lambda ctx: None)

    handle.result(TIMEOUT)

    assert seen == [handle.task_id]
