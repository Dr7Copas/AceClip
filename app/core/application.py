import sys

from PySide6.QtWidgets import QApplication

from app.core.logging_bootstrap import setup_logging
from app.infrastructure.logging.qt_messages import install_qt_message_handler
from app.ui.main_window import MainWindow


def create_application() -> QApplication:
    setup_logging()
    install_qt_message_handler()
    app = QApplication(sys.argv)
    app.setApplicationName("AceClip")
    app.setOrganizationName("AceClip")
    app.setStyle("Fusion")
    window = MainWindow()
    window.show()
    app._aceclip_main_window = window
    return app
