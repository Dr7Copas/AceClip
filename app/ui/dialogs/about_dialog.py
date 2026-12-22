"""Ajuda › Sobre o AceClip: versão, licença e os avisos de terceiros (Etapa 8.2)."""

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QMessageBox, QWidget

from app import __version__

ShowAbout = Callable[[QWidget, Path | None], None]


def about_text(version: str = __version__) -> str:
    return (
        f"<b>AceClip {version}</b><br>Editor de vídeo para Windows.<br><br>"
        "Software proprietário. Usa componentes de terceiros sob as próprias licenças: "
        "FFmpeg (GPL), Qt / PySide6 (LGPL), Python (PSF), pydantic (MIT), a fonte "
        "Anton (OFL) e os sons, imagens, vídeos e fontes da Biblioteca (CC0, OFL, Apache 2.0 e, "
        "nas animações de CodeManu, CC BY 4.0). "
        "Os avisos, os créditos e os textos das licenças estão na pasta de licenças."
    )


def show_about_dialog(parent: QWidget, licenses: Path | None) -> None:
    box = QMessageBox(parent)
    box.setWindowTitle("Sobre o AceClip")
    box.setTextFormat(Qt.TextFormat.RichText)
    box.setText(about_text())
    open_button = None
    if licenses is not None and licenses.is_dir():
        open_button = box.addButton("Abrir licenças", QMessageBox.ButtonRole.ActionRole)
    box.addButton("Fechar", QMessageBox.ButtonRole.RejectRole)
    box.exec()
    if open_button is not None and box.clickedButton() is open_button:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(licenses)))
