import logging
from logging.handlers import RotatingFileHandler

import pytest

from app.infrastructure.logging import LOG_FILE_NAME, LoggingSetupError, configure_logging
from app.infrastructure.logging.config import LOG_BACKUP_COUNT, MAX_LOG_BYTES


def _aceclip_handlers(root):
    return [h for h in root.handlers if getattr(h, "_aceclip_handler", False)]


def test_configure_creates_dir_and_writes_utf8(tmp_path, isolated_logging):
    log_dir = tmp_path / "nested" / "logs"
    log_file = configure_logging(log_dir, logging.DEBUG, console=False)

    logging.getLogger("app.test").info("ação concluída — ok")
    for handler in _aceclip_handlers(isolated_logging):
        handler.flush()

    assert log_file == log_dir / LOG_FILE_NAME
    content = log_file.read_text(encoding="utf-8")
    assert "ação concluída — ok" in content
    assert "INFO" in content
    assert "app.test" in content


def test_level_filters_messages(tmp_path, isolated_logging):
    log_file = configure_logging(tmp_path, logging.WARNING, console=False)
    logging.getLogger("app.test").info("nao deve aparecer")
    logging.getLogger("app.test").warning("deve aparecer")
    for handler in _aceclip_handlers(isolated_logging):
        handler.flush()

    content = log_file.read_text(encoding="utf-8")
    assert "deve aparecer" in content
    assert "nao deve aparecer" not in content


def test_reconfigure_does_not_duplicate_handlers(tmp_path, isolated_logging):
    configure_logging(tmp_path, console=True)
    configure_logging(tmp_path, console=True)

    handlers = _aceclip_handlers(isolated_logging)
    assert len(handlers) == 2
    file_handlers = [h for h in handlers if isinstance(h, RotatingFileHandler)]
    assert len(file_handlers) == 1
    assert file_handlers[0].maxBytes == MAX_LOG_BYTES
    assert file_handlers[0].backupCount == LOG_BACKUP_COUNT


def test_keeps_foreign_handlers(tmp_path, isolated_logging):
    foreign = logging.NullHandler()
    isolated_logging.addHandler(foreign)
    try:
        configure_logging(tmp_path, console=False)
        assert foreign in isolated_logging.handlers
    finally:
        isolated_logging.removeHandler(foreign)


def test_unusable_log_dir_raises_setup_error(tmp_path, isolated_logging):
    blocker = tmp_path / "arquivo"
    blocker.write_text("x", encoding="utf-8")

    with pytest.raises(LoggingSetupError):
        configure_logging(blocker / "logs", console=False)
