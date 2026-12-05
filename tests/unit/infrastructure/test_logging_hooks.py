import logging
import sys
import threading

from app.infrastructure.logging import install_exception_hooks


def _raise(exc):
    try:
        raise exc
    except BaseException as caught:
        return type(caught), caught, caught.__traceback__


def test_unhandled_exception_is_logged(caplog, isolated_logging):
    install_exception_hooks()

    with caplog.at_level(logging.CRITICAL, logger="app.unhandled"):
        sys.excepthook(*_raise(ValueError("falhou")))

    record = caplog.records[-1]
    assert record.levelno == logging.CRITICAL
    assert record.exc_info[0] is ValueError


def test_keyboard_interrupt_goes_to_previous_hook(isolated_logging):
    calls = []
    sys.excepthook = lambda *args: calls.append(args[0])
    install_exception_hooks()

    sys.excepthook(*_raise(KeyboardInterrupt()))

    assert calls == [KeyboardInterrupt]


def test_thread_exception_is_logged(caplog, isolated_logging):
    install_exception_hooks()

    def boom():
        raise RuntimeError("na thread")

    with caplog.at_level(logging.CRITICAL, logger="app.unhandled"):
        worker = threading.Thread(target=boom, name="worker-teste")
        worker.start()
        worker.join()

    assert any("worker-teste" in r.getMessage() for r in caplog.records)
    assert caplog.records[-1].exc_info[0] is RuntimeError


def test_uninstall_restores_previous_hooks(isolated_logging):
    before = (sys.excepthook, threading.excepthook)
    installed = install_exception_hooks()
    assert sys.excepthook is not before[0]

    installed.uninstall()

    assert (sys.excepthook, threading.excepthook) == before
