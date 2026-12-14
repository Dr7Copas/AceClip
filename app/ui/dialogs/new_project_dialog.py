"""Formulário de novo projeto: nome, taxa de quadros e resolução.

Só coleta valores; a validação é do domínio (erros chegam via ``Workspace``).
"""

from dataclasses import dataclass

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLineEdit,
    QWidget,
)

from app.domain.preferences import AppSettings
from app.domain.project import DEFAULT_PROJECT_NAME, MAX_NAME_LENGTH, FrameRate, Resolution
from app.ui.formatting import (
    FRAME_RATE_CHOICES,
    RESOLUTION_CHOICES,
    format_frame_rate,
    format_resolution,
)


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

        self.frame_rate_combo = QComboBox()
        rates = list(FRAME_RATE_CHOICES)
        if defaults.new_project_frame_rate not in rates:
            rates.append(defaults.new_project_frame_rate)
        for rate in rates:
            self.frame_rate_combo.addItem(format_frame_rate(rate), rate)
        self.frame_rate_combo.setCurrentIndex(rates.index(defaults.new_project_frame_rate))

        self.resolution_combo = QComboBox()
        choices = list(RESOLUTION_CHOICES)
        if all(res != defaults.new_project_resolution for _, res in choices):
            choices.append(("Personalizada", defaults.new_project_resolution))
        for label, resolution in choices:
            self.resolution_combo.addItem(f"{label} ({format_resolution(resolution)})", resolution)
        self.resolution_combo.setCurrentIndex(
            [res for _, res in choices].index(defaults.new_project_resolution)
        )

        form = QFormLayout(self)
        form.addRow("Nome", self.name_edit)
        form.addRow("Taxa de quadros", self.frame_rate_combo)
        form.addRow("Resolução", self.resolution_combo)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Criar")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def request(self) -> NewProjectRequest:
        return NewProjectRequest(
            name=self.name_edit.text(),
            frame_rate=self.frame_rate_combo.currentData(),
            resolution=self.resolution_combo.currentData(),
        )
