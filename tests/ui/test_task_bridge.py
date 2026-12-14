import threading

import pytest
from PySide6.QtCore import QThread

from app.application.task_manager import TaskManager, TaskStatus
from app.ui.tasks import QtTaskBridge

pytestmark = pytest.mark.ui

TIMEOUT_MS = 5000


@pytest.fixture
def manager():
    task_manager = TaskManager(max_workers=1)
    yield task_manager
    task_manager.shutdown(wait=True, timeout=5.0)


def test_bridge_delivers_events_on_gui_thread(qtbot, manager):
    bridge = QtTaskBridge(manager)
    gui_thread = QThread.currentThread()
    seen = []

    def record(name):
        return lambda snapshot: seen.append((name, snapshot, QThread.currentThread()))

    bridge.task_started.connect(record("started"))
    bridge.task_progress.connect(record("progress"))
    bridge.task_finished.connect(record("finished"))

    def work(ctx):
        ctx.report_progress(0.5, "metade")
        return threading.current_thread().name

    with qtbot.waitSignal(bridge.task_finished, timeout=TIMEOUT_MS):
        handle = manager.submit("ponte", work)

    assert handle.result(1).startswith("aceclip")  # rodou fora da thread da interface
    assert [name for name, _, _ in seen] == ["started", "progress", "finished"]
    assert all(thread is gui_thread for _, _, thread in seen)
    assert seen[1][1].progress.message == "metade"
    assert seen[-1][1].status is TaskStatus.SUCCEEDED
    bridge.detach()


def test_detached_bridge_emits_nothing(qtbot, manager):
    bridge = QtTaskBridge(manager)
    bridge.detach()
    bridge.detach()  # idempotente

    with qtbot.assertNotEmitted(bridge.task_finished, wait=100):
        manager.submit("silenciosa", lambda ctx: None).result(5)


def test_task_runner_delivers_result_and_errors_on_gui_thread(qtbot, manager):
    from app.ui.tasks import TaskRunner

    runner = TaskRunner(manager)
    gui_thread = QThread.currentThread()
    results, errors = [], []

    def ok():
        return threading.current_thread().name

    def boom():
        raise RuntimeError("falhou")

    runner.run("ok", ok, lambda r: results.append((r, QThread.currentThread())), errors.append)
    runner.run("erro", boom, results.append, lambda m: errors.append((m, QThread.currentThread())))
    qtbot.waitUntil(lambda: runner.pending_count == 0, timeout=TIMEOUT_MS)

    assert results[0][0].startswith("aceclip") and results[0][1] is gui_thread
    assert errors == [("falhou", gui_thread)]


def test_task_runner_ignores_cancelled_tasks(qtbot, manager):
    from app.ui.tasks import TaskRunner

    runner = TaskRunner(manager)
    release = threading.Event()
    called = []
    manager.submit("bloqueia", lambda ctx: release.wait(5))
    handle = runner.run("na fila", lambda: 1, called.append, called.append)
    handle.cancel()
    release.set()

    qtbot.waitUntil(lambda: runner.pending_count == 0, timeout=TIMEOUT_MS)
    assert called == []
