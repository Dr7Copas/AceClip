"""Configurações: padrões de novos projetos e limite de projetos recentes.

Só coleta valores; quem valida e grava é ``SettingsUseCases``. Contém apenas
preferências que o AceClip usa de fato.
"""

from dataclasses import dataclass

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QSpinBox,
    QWidget,
)

from app.domain.preferences import (
    MAX_RECENT_PROJECTS_LIMIT,
    MIN_RECENT_PROJECTS_LIMIT,
    AppSettings,
)
from app.domain.project import FrameRate, Resolution
from app.ui.dialogs.format_fields import FrameRateCombo, ResolutionCombo
from app.ui.style import MUTED_STYLE


@dataclass(frozen=True)
class SettingsChoice:
    new_project_frame_rate: FrameRate
    new_project_resolution: Resolution
    recent_projects_limit: int


class SettingsDialog(QDialog):
    def __init__(self, current: AppSettings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Configurações")
        self.setMinimumWidth(440)

        self.frame_rate_combo = FrameRateCombo(current.new_project_frame_rate)
        self.resolution_combo = ResolutionCombo(current.new_project_resolution)
        self.recent_limit_spin = QSpinBox()
        self.recent_limit_spin.setRange(MIN_RECENT_PROJECTS_LIMIT, MAX_RECENT_PROJECTS_LIMIT)
        self.recent_limit_spin.setValue(current.recent_projects_limit)

        form = QFormLayout(self)
        form.addRow("Taxa de quadros padrão", self.frame_rate_combo)
        form.addRow("Resolução padrão", self.resolution_combo)
        form.addRow("Projetos recentes na lista", self.recent_limit_spin)
        note = QLabel("Os padrões valem para novos projetos; os existentes não mudam.")
        note.setStyleSheet(MUTED_STYLE)
        note.setWordWrap(True)
        form.addRow(note)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        save = buttons.button(QDialogButtonBox.StandardButton.Ok)
        save.setText("Salvar")
        save.setObjectName("primary")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def choice(self) -> SettingsChoice:
        return SettingsChoice(
            new_project_frame_rate=self.frame_rate_combo.value(),
            new_project_resolution=self.resolution_combo.value(),
            recent_projects_limit=self.recent_limit_spin.value(),
        )
