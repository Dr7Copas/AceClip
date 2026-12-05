import logging

from PySide6.QtCore import QMessageLogContext, QtMsgType

from app.infrastructure.logging.qt_messages import (
    install_qt_message_handler,
    qt_message_to_log,
    uninstall_qt_message_handler,
)


def test_maps_qt_levels(caplog):
    context = QMessageLogContext()
    with caplog.at_level(logging.DEBUG, logger="app.qt"):
        qt_message_to_log(QtMsgType.QtWarningMsg, context, "aviso do qt")
        qt_message_to_log(QtMsgType.QtCriticalMsg, context, "erro do qt")

    levels = [(r.levelno, r.getMessage()) for r in caplog.records]
    assert (logging.WARNING, "[default] aviso do qt") in levels
    assert (logging.ERROR, "[default] erro do qt") in levels


def test_installed_handler_receives_qwarning(caplog):
    from PySide6.QtCore import qWarning

    install_qt_message_handler()
    try:
        with caplog.at_level(logging.WARNING, logger="app.qt"):
            qWarning("mensagem real do qt")
    finally:
        uninstall_qt_message_handler()

    assert any("mensagem real do qt" in r.getMessage() for r in caplog.records)
