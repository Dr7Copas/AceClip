"""Encaminha mensagens internas do Qt (qWarning, qCritical...) para o ``logging``."""

import logging

from PySide6.QtCore import QMessageLogContext, QtMsgType, qInstallMessageHandler

_logger = logging.getLogger("app.qt")

_QT_TO_LOGGING = {
    QtMsgType.QtDebugMsg: logging.DEBUG,
    QtMsgType.QtInfoMsg: logging.INFO,
    QtMsgType.QtWarningMsg: logging.WARNING,
    QtMsgType.QtCriticalMsg: logging.ERROR,
    QtMsgType.QtFatalMsg: logging.CRITICAL,
}


def qt_message_to_log(
    msg_type: QtMsgType, context: QMessageLogContext, message: str, logger: logging.Logger = _logger
) -> None:
    level = _QT_TO_LOGGING.get(msg_type, logging.WARNING)
    category = getattr(context, "category", None) or "default"
    logger.log(level, "[%s] %s", category, message)


def install_qt_message_handler() -> None:
    qInstallMessageHandler(qt_message_to_log)


def uninstall_qt_message_handler() -> None:
    qInstallMessageHandler(None)
