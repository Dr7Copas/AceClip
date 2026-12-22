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


def test_project_from_command_line_takes_the_first_aceclip_argument():
    from pathlib import Path

    from app.core.application import project_from_command_line

    assert project_from_command_line(["AceClip.exe"]) is None
    assert project_from_command_line(["AceClip.exe", "-style", "fusion"]) is None
    assert project_from_command_line(["AceClip.exe", r"C:\x\Meu Clipe.ACECLIP", "b.aceclip"]) == (
        Path(r"C:\x\Meu Clipe.ACECLIP")
    )


def test_run_opens_the_project_given_by_windows(
    qapp, tmp_path, isolated_logging, monkeypatch, no_quit_on_last_window
):
    import app.core.application as application
    from app.domain.frame_rate import FrameRate
    from app.domain.project import Resolution

    home = {APP_HOME_ENV: str(tmp_path / "home")}
    context = application.bootstrap_runtime(home)
    document = context.projects.create("Dois cliques", FrameRate.FPS_30, Resolution.HD_720)
    target = tmp_path / "dois cliques.aceclip"
    context.projects.save_as(document, target)
    application.shutdown_services(context)
    seen = {}
    original = application.create_main_window

    def capture(ctx):
        window = original(ctx)
        seen["window"] = window
        return window

    monkeypatch.setattr(application, "create_main_window", capture)

    def check():
        document = seen["window"].workspace.document
        if document is None:
            QTimer.singleShot(20, check)
            return
        seen["path"] = document.path
        qapp.quit()

    QTimer.singleShot(0, check)
    QTimer.singleShot(10_000, qapp.quit)
    assert run(["AceClip.exe", str(target)], home) == 0
    assert seen.get("path") == target


def test_bundled_ffmpeg_folder_sits_next_to_the_frozen_executable(monkeypatch, tmp_path):
    import sys

    from app.core import bootstrap

    assert bootstrap.bundled_ffmpeg_dir() is None  # rodando do código-fonte
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "AceClip" / "AceClip.exe"))
    assert bootstrap.bundled_ffmpeg_dir() == tmp_path / "AceClip" / "ffmpeg"
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path / "AceClip" / "_internal"), raising=False)
    assert bootstrap.fonts_folder() == (
        tmp_path / "AceClip" / "_internal" / "resources" / "subtitles" / "fonts"
    )
