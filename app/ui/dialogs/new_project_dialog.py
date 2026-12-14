"""Formulário de novo projeto: nome, taxa de quadros e resolução.

Só coleta valores; a validação é do domínio (erros chegam via ``Workspace``).
"""

from dataclasses import dataclass

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QFormLayout, QLineEdit, QWidget

from app.domain.preferences import AppSettings
from app.domain.project import DEFAULT_PROJECT_NAME, MAX_NAME_LENGTH, FrameRate, Resolution
from app.ui.dialogs.format_fields import FrameRateCombo, ResolutionCombo


@dataclass(frozen=True)
class NewProjectRequest:
    name: str
    frame_rate: FrameRate
    resolution: Resolution


class NewProjectDialog(QDialog):
    def __init__(self, defaults: AppSettings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Novo projeto")
        self.setMinimumWidth(420)

        self.name_edit = QLineEdit(DEFAULT_PROJECT_NAME)
        self.name_edit.setMaxLength(MAX_NAME_LENGTH)
        self.name_edit.selectAll()
        self.frame_rate_combo = FrameRateCombo(defaults.new_project_frame_rate)
        self.resolution_combo = ResolutionCombo(defaults.new_project_resolution)

        form = QFormLayout(self)
        form.addRow("Nome", self.name_edit)
        form.addRow("Taxa de quadros", self.frame_rate_combo)
        form.addRow("Resolução", self.resolution_combo)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.create_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.create_button.setText("Criar")
        self.create_button.setObjectName("primary")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        self.name_edit.textChanged.connect(self._update_create_button)

    def _update_create_button(self, name: str) -> None:
        self.create_button.setEnabled(bool(name.strip()))

    def request(self) -> NewProjectRequest:
        return NewProjectRequest(
            name=self.name_edit.text(),
            frame_rate=self.frame_rate_combo.value(),
            resolution=self.resolution_combo.value(),
        )
