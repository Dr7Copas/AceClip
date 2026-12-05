"""Infraestrutura de logs do AceClip.

O módulo de mensagens Qt (``qt_messages``) não é importado aqui para que o restante
possa ser usado sem carregar o Qt.
"""

from app.infrastructure.logging.config import (
    LOG_FILE_NAME,
    LoggingSetupError,
    configure_logging,
)
from app.infrastructure.logging.hooks import InstalledExceptionHooks, install_exception_hooks
from app.infrastructure.logging.levels import is_valid_log_level, parse_log_level

__all__ = [
    "LOG_FILE_NAME",
    "InstalledExceptionHooks",
    "LoggingSetupError",
    "configure_logging",
    "install_exception_hooks",
    "is_valid_log_level",
    "parse_log_level",
]
