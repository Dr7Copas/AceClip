"""Ajuda › Sobre o AceClip: a janela de verdade, com o botão Abrir licenças (Etapa 8.2)."""

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

from app import __version__
from app.ui.dialogs import about_dialog


def click_when_open(label: str, seen: list) -> None:
    def attempt():
        box = QApplication.activeModalWidget()
        if not isinstance(box, QMessageBox):
            QTimer.singleShot(10, attempt)
            return
        seen.extend(button.text() for button in box.buttons())
        seen.append(box.text())
        next(b for b in box.buttons() if b.text() == label).click()

    QTimer.singleShot(0, attempt)


def test_open_licenses_opens_the_folder(qtbot, tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(about_dialog.QDesktopServices, "openUrl", opened.append)
    parent = QWidget()
    qtbot.addWidget(parent)
    seen = []
    click_when_open("Abrir licenças", seen)
    about_dialog.show_about_dialog(parent, tmp_path)
    assert opened == [QUrl.fromLocalFile(str(tmp_path))]
    assert f"AceClip {__version__}" in seen[-1]


def test_without_a_licenses_folder_there_is_no_open_button(qtbot, monkeypatch):
    opened = []
    monkeypatch.setattr(about_dialog.QDesktopServices, "openUrl", opened.append)
    parent = QWidget()
    qtbot.addWidget(parent)
    seen = []
    click_when_open("Fechar", seen)
    about_dialog.show_about_dialog(parent, None)
    assert "Abrir licenças" not in seen and opened == []
