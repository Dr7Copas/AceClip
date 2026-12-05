"""Configuração global dos testes do AceClip."""

import logging
import os
import sys
import threading

import pytest

# Precisa ser definido antes de qualquer import do Qt: permite rodar testes de UI
# sem abrir janelas (CI, terminal sem desktop). Pode ser sobrescrito pelo ambiente.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture
def isolated_logging():
    """Restaura logger raiz, hooks de exceção e handler do Qt após testes que os alteram."""
    from app.infrastructure.logging.config import remove_aceclip_handlers
    from app.infrastructure.logging.qt_messages import uninstall_qt_message_handler

    root = logging.getLogger()
    previous_level = root.level
    previous_excepthook = sys.excepthook
    previous_threading_excepthook = threading.excepthook
    yield root
    remove_aceclip_handlers(root)
    root.setLevel(previous_level)
    logging.captureWarnings(False)
    sys.excepthook = previous_excepthook
    threading.excepthook = previous_threading_excepthook
    uninstall_qt_message_handler()
