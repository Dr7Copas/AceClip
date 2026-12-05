import logging
import sys

from PySide6.QtWidgets import QApplication

from app.core.logging_bootstrap import setup_logging
from app.infrastructure.filesystem import resolve_app_paths_with_fallback
from app.infrastructure.logging.qt_messages import install_qt_message_handler
from app.ui.main_window import MainWindow

_logger = logging.getLogger(__name__)


def create_application() -> QApplication:
    paths, paths_warning = resolve_app_paths_with_fallback()
    setup_logging(paths.logs_dir)
    if paths_warning:
        _logger.warning(paths_warning)
    _logger.info(
        "Pastas: config=%s dados=%s cache=%s", paths.config_dir, paths.data_dir, paths.cache_dir
    )
    install_qt_message_handler()
    app = QApplication(sys.argv)
    app.setApplicationName("AceClip")
    app.setOrganizationName("AceClip")
    app.setStyle("Fusion")
    window = MainWindow()
    window.show()
    app._aceclip_main_window = window
    return app
