"""Campos de taxa de quadros e resolução, compartilhados pelos diálogos.

Valores fora das opções padrão (ex.: 48 fps vindo das configurações) são incluídos na
lista, para que abrir um diálogo nunca troque o valor atual sem o usuário pedir.
"""

from PySide6.QtWidgets import QComboBox, QWidget

from app.domain.project import FrameRate, Resolution
from app.ui.formatting import (
    FRAME_RATE_CHOICES,
    RESOLUTION_CHOICES,
    format_frame_rate,
    format_resolution,
)


class FrameRateCombo(QComboBox):
    def __init__(self, current: FrameRate, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        rates = list(FRAME_RATE_CHOICES)
        if current not in rates:
            rates.append(current)
        for rate in rates:
            self.addItem(format_frame_rate(rate), rate)
        self.setCurrentIndex(rates.index(current))

    def value(self) -> FrameRate:
        return self.currentData()


class ResolutionCombo(QComboBox):
    def __init__(self, current: Resolution, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        choices = list(RESOLUTION_CHOICES)
        if all(resolution != current for _, resolution in choices):
            choices.append(("Personalizada", current))
        for label, resolution in choices:
            self.addItem(f"{label} ({format_resolution(resolution)})", resolution)
        self.setCurrentIndex([resolution for _, resolution in choices].index(current))

    def value(self) -> Resolution:
        return self.currentData()
