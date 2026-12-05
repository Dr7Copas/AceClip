"""Registra exceções não tratadas (thread principal e threads) no log."""

import logging
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from types import TracebackType

_logger = logging.getLogger("app.unhandled")


@dataclass
class InstalledExceptionHooks:
    """Hooks anteriores, para restauração (testes ou encerramento)."""

    previous_excepthook: Callable[..., object]
    previous_threading_excepthook: Callable[..., object]

    def uninstall(self) -> None:
        sys.excepthook = self.previous_excepthook
        threading.excepthook = self.previous_threading_excepthook


def install_exception_hooks(logger: logging.Logger = _logger) -> InstalledExceptionHooks:
    installed = InstalledExceptionHooks(sys.excepthook, threading.excepthook)

    def handle_exception(
        exc_type: type[BaseException],
        exc_value: BaseException,
        exc_traceback: TracebackType | None,
    ) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            installed.previous_excepthook(exc_type, exc_value, exc_traceback)
            return
        logger.critical("Exceção não tratada", exc_info=(exc_type, exc_value, exc_traceback))

    def handle_thread_exception(args: threading.ExceptHookArgs) -> None:
        if args.exc_type is SystemExit:
            return
        thread_name = args.thread.name if args.thread is not None else "desconhecida"
        logger.critical(
            "Exceção não tratada na thread %s",
            thread_name,
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
        )

    sys.excepthook = handle_exception
    threading.excepthook = handle_thread_exception
    return installed
