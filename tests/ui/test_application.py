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


def test_configure_qt_application_sets_identity(qapp):
    configure_qt_application(qapp)

    assert qapp.applicationName() == APP_NAME
    assert qapp.organizationName() == APP_NAME
    assert qapp.style().name().lower() == "fusion"


def test_existing_qt_application_is_reused(qapp):
    assert get_or_create_qt_application(["AceClip"]) is qapp


def test_run_opens_window_and_returns_exit_code(qapp, tmp_path, isolated_logging):
    QTimer.singleShot(0, qapp.quit)

    exit_code = run(["AceClip"], {APP_HOME_ENV: str(tmp_path)})

    assert exit_code == 0
    log_text = (tmp_path / "logs" / "aceclip.log").read_text(encoding="utf-8")
    assert "Janela principal aberta" in log_text
    assert "AceClip encerrado (código 0)" in log_text
