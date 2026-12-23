"""Implementação Qt de ``UserPrompts`` (diálogos modais nativos)."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog, QInputDialog, QLineEdit, QMessageBox, QWidget

from app.application.ports import CloseDecision

PROJECT_FILE_FILTER = "Projetos AceClip (*.aceclip)"
MEDIA_FILE_FILTER = (
    "Vídeo e áudio (*.mp4 *.mov *.mkv *.webm *.avi *.mp3 *.wav *.m4a *.aac *.flac *.ogg);;"
    "Todos os arquivos (*)"
)
IMPORT_FILE_FILTER = (
    "Vídeo, áudio e fotos (*.mp4 *.mov *.mkv *.webm *.avi *.mp3 *.wav *.m4a *.aac *.flac *.ogg"
    " *.jpg *.jpeg *.png *.webp *.bmp);;Todos os arquivos (*)"
)
PRESET_FILE_FILTER = "Presets do AceClip (*.acepreset)"
FILE_FILTERS = {
    "import": IMPORT_FILE_FILTER,
    "media": MEDIA_FILE_FILTER,
    "image": "Imagens (*.png *.jpg *.jpeg *.webp);;Todos os arquivos (*)",
    "font": "Fontes (*.ttf *.otf);;Todos os arquivos (*)",
    "video": "Vídeos (*.mp4 *.mov *.webm *.mkv *.avi *.m4v);;Todos os arquivos (*)",
    "preset": PRESET_FILE_FILTER,
    "lut": "Tabelas de cores (*.cube)",
}


class QtUserPrompts:
    def __init__(self, parent: QWidget) -> None:
        self._parent = parent

    def ask_unsaved_changes(self, project_name: str) -> CloseDecision:
        box = QMessageBox(self._parent)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setTextFormat(Qt.TextFormat.PlainText)  # o nome é texto do usuário
        box.setWindowTitle("Alterações não salvas")
        box.setText(f"Salvar as alterações em “{project_name}”?")
        box.setInformativeText("Se você não salvar, as alterações serão perdidas.")
        save = box.addButton("Salvar", QMessageBox.ButtonRole.AcceptRole)
        discard = box.addButton("Não salvar", QMessageBox.ButtonRole.DestructiveRole)
        cancel = box.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(save)
        box.setEscapeButton(cancel)
        box.exec()
        clicked = box.clickedButton()
        if clicked is save:
            return CloseDecision.SAVE
        if clicked is discard:
            return CloseDecision.DISCARD
        return CloseDecision.CANCEL

    def choose_project_to_open(self, start_dir: Path | None) -> Path | None:
        path, _ = QFileDialog.getOpenFileName(
            self._parent,
            "Abrir projeto",
            str(start_dir or Path.home()),
            PROJECT_FILE_FILTER,
        )
        return Path(path) if path else None

    def choose_media_files(
        self, start_dir: Path | None, title: str = "Importar mídia", kind: str = "media"
    ) -> list[Path]:
        paths, _ = QFileDialog.getOpenFileNames(
            self._parent, title, str(start_dir or Path.home()), FILE_FILTERS[kind]
        )
        return [Path(path) for path in paths]

    def choose_folder(self, start_dir: Path | None, title: str) -> Path | None:
        path = QFileDialog.getExistingDirectory(self._parent, title, str(start_dir or Path.home()))
        return Path(path) if path else None

    def ask_text(self, title: str, label: str, current: str) -> str | None:
        text, accepted = QInputDialog.getText(
            self._parent, title, label, QLineEdit.EchoMode.Normal, current
        )
        return text if accepted else None

    def choose_export_path(self, suggested: Path) -> Path | None:
        path, _ = QFileDialog.getSaveFileName(
            self._parent, "Exportar vídeo", str(suggested), "Vídeo MP4 (*.mp4)"
        )
        return Path(path) if path else None

    def choose_save_path(self, suggested: Path) -> Path | None:
        path, _ = QFileDialog.getSaveFileName(
            self._parent, "Salvar projeto como", str(suggested), PROJECT_FILE_FILTER
        )
        return Path(path) if path else None

    def choose_preset_path(self, suggested: Path) -> Path | None:
        path, _ = QFileDialog.getSaveFileName(
            self._parent, "Exportar preset", str(suggested), PRESET_FILE_FILTER
        )
        return Path(path) if path else None

    def confirm(self, title: str, message: str) -> bool:
        buttons = QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        box = self._box(QMessageBox.Icon.Question, title, message, buttons)
        return box.exec() == QMessageBox.StandardButton.Yes

    def show_error(self, title: str, message: str) -> None:
        self._box(QMessageBox.Icon.Warning, title, message, QMessageBox.StandardButton.Ok).exec()

    def _box(self, icon, title: str, message: str, buttons) -> QMessageBox:
        """Texto puro: nomes de arquivos e de presets vêm de fora e não podem virar HTML."""
        box = QMessageBox(icon, title, "", buttons, self._parent)
        box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(message)
        return box
