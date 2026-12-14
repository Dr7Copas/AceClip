import pytest
from PySide6.QtCore import QTimer

from app.core.application import (
    APP_NAME,
    configure_qt_application,
    get_or_create_qt_application,
    run,
)
from app.infrastructure.filesystem import APP_HOME_ENV

pytestmark = pytest.mark.ui


@pytest.fixture
def no_quit_on_last_window(qapp):
    """``run()`` destrói a janela depois do ``exec()``; com ``quitOnLastWindowClosed``
    isso deixa um pedido de saída pendente que encerra na hora o próximo loop de
    eventos (ex.: ``qtbot.waitSignal`` em outro teste)."""
    previous = qapp.quitOnLastWindowClosed()
    qapp.setQuitOnLastWindowClosed(False)
    yield
    qapp.setQuitOnLastWindowClosed(previous)


def test_configure_qt_application_sets_identity(qapp):
    configure_qt_application(qapp)

    assert qapp.applicationName() == APP_NAME
    assert qapp.organizationName() == APP_NAME
    assert qapp.style().name().lower() == "fusion"


def test_existing_qt_application_is_reused(qapp):
    assert get_or_create_qt_application(["AceClip"]) is qapp


def test_run_opens_window_and_returns_exit_code(
    qapp, tmp_path, isolated_logging, no_quit_on_last_window
):
    QTimer.singleShot(0, qapp.quit)

    exit_code = run(["AceClip"], {APP_HOME_ENV: str(tmp_path)})

    assert exit_code == 0
    log_text = (tmp_path / "logs" / "aceclip.log").read_text(encoding="utf-8")
    assert "Janela principal aberta" in log_text
    assert "AceClip encerrado (código 0)" in log_text


def test_run_shuts_down_task_manager(
    qapp, tmp_path, isolated_logging, monkeypatch, no_quit_on_last_window
):
    import app.core.application as application
    from app.application.task_manager import TaskManagerClosedError

    captured = {}
    original = application.shutdown_services

    def spy(context):
        captured["context"] = context
        original(context)

    monkeypatch.setattr(application, "shutdown_services", spy)
    QTimer.singleShot(0, qapp.quit)

    assert run(["AceClip"], {APP_HOME_ENV: str(tmp_path)}) == 0

    tasks = captured["context"].tasks
    with pytest.raises(TaskManagerClosedError):
        tasks.submit("depois", lambda ctx: None)
    with pytest.raises(TaskManagerClosedError):
        captured["context"].thumbnail_tasks.submit("depois", lambda ctx: None)
    with pytest.raises(TaskManagerClosedError):
        captured["context"].export_tasks.submit("depois", lambda ctx: None)
