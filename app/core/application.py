import sys

from PySide6.QtWidgets import QApplication

from app.ui.main_window import MainWindow


def create_application() -> QApplication:
    app = QApplication(sys.argv)
    app.setApplicationName("AceClip")
    app.setOrganizationName("AceClip")
    app.setStyle("Fusion")
    window = MainWindow()
    window.show()
    app._aceclip_main_window = window
    return app
