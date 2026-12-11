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
