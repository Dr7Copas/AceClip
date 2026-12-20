"""Diálogo "Formato do projeto": trocar a resolução (ex.: para vertical) de um projeto aberto.

Só coleta valores; quem aplica e valida é ``Workspace.change_format``.
"""

from dataclasses import dataclass

from PySide6.QtWidgets import QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QWidget

from app.domain.project import Resolution
from app.ui.dialogs.format_fields import ResolutionCombo
from app.ui.style import MUTED_STYLE


@dataclass(frozen=True)
class FormatChoice:
    resolution: Resolution
    fill: bool


class FormatDialog(QDialog):
    def __init__(self, current: Resolution, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Formato do projeto")
        self.setMinimumWidth(440)
        self._current = current
        self.resolution_combo = ResolutionCombo(current)
        self.fill_check = QCheckBox("Preencher a tela nos clipes sem enquadramento")
        self.fill_check.setToolTip(
            "Clipes que mostram a imagem inteira passam a cobrir a nova tela (sem bordas "
            "pretas). Zoom escolhido à mão ou animado fica como está."
        )
        self._touched = False
        self.fill_check.clicked.connect(self._mark_touched)
        hint = QLabel("Ajuste depois o foco de cada clipe na seção Enquadramento do inspetor.")
        hint.setStyleSheet(MUTED_STYLE)
        hint.setWordWrap(True)
        form = QFormLayout(self)
        form.addRow("Resolução", self.resolution_combo)
        form.addRow(self.fill_check)
        form.addRow(hint)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.apply_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.apply_button.setText("Aplicar")
        self.apply_button.setObjectName("primary")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        self.resolution_combo.currentIndexChanged.connect(lambda _i: self._update())
        self._update()

    def _mark_touched(self) -> None:
        self._touched = True

    def _update(self) -> None:
        chosen = self.resolution_combo.value()
        self.apply_button.setEnabled(chosen != self._current)
        if not self._touched:  # marcado por padrão quando a proporção muda
            self.fill_check.setChecked(chosen.aspect_ratio != self._current.aspect_ratio)

    def choice(self) -> FormatChoice:
        return FormatChoice(self.resolution_combo.value(), self.fill_check.isChecked())
