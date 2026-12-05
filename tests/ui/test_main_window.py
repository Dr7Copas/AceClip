import pytest
from PySide6.QtWidgets import QPushButton

from app.ui.main_window import MainWindow

pytestmark = pytest.mark.ui


def test_main_window_title_and_minimum_size(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)

    assert window.windowTitle() == "AceClip"
    assert window.minimumSize().width() >= 960
    assert window.minimumSize().height() >= 600


def test_mode_buttons_are_disabled_until_implemented(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)

    buttons = window.findChildren(QPushButton)
    assert len(buttons) == 3
    assert all(not button.isEnabled() for button in buttons)
