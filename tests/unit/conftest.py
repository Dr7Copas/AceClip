import logging
import sys
import threading

import pytest

from app.infrastructure.logging.config import remove_aceclip_handlers


@pytest.fixture
def isolated_logging():
    """Restaura o logger raiz e os hooks de exceção após testes que os alteram."""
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
