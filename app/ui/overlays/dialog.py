"""Janela de uma sobreposição: quando aparece, onde, tamanho, opacidade e, num texto, o
texto, a fonte e a cor. Só monta um ``Overlay``."""

from dataclasses import replace
from fractions import Fraction
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QSpinBox,
    QWidget,
)

from app.domain.errors import DomainValidationError
from app.domain.overlays import MAX_OVERLAY_TEXT, Overlay, OverlayKind, OverlayPosition
from app.ui.captions.style_dialog import TEXT_COLORS, font_choice, font_key, font_label, select_data
from app.ui.style import MUTED_STYLE

FontChoice = tuple[str, Path | None]  # família e, se for do usuário, o arquivo
POSITIONS = (
    ("Em cima, à esquerda", OverlayPosition.TOP_LEFT), ("Em cima, no centro", OverlayPosition.TOP),
    ("Em cima, à direita", OverlayPosition.TOP_RIGHT),
    ("No meio, à esquerda", OverlayPosition.LEFT),
    ("No centro", OverlayPosition.CENTER), ("No meio, à direita", OverlayPosition.RIGHT),
    ("Embaixo, à esquerda", OverlayPosition.BOTTOM_LEFT),
    ("Embaixo, no centro", OverlayPosition.BOTTOM),
    ("Embaixo, à direita", OverlayPosition.BOTTOM_RIGHT),
)  # fmt: skip
NOTE = (
    "Durante o play, aparece assim que o trecho fica preparado. Fica nos quadros "
    "escolhidos mesmo se os clipes mudarem de lugar."
)


class OverlayDialog(QDialog):
    def __init__(
        self,
        overlay: Overlay,
        rate: Fraction,
        fonts: list[FontChoice],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        text = overlay.kind is OverlayKind.TEXT
        kind = {OverlayKind.IMAGE: "Imagem", OverlayKind.VIDEO: "Vídeo"}.get(overlay.kind, "Texto")
        self.setWindowTitle(f"{kind} por cima")
        self.setMinimumWidth(420)
        self._overlay, self._rate = overlay, rate
        form = QFormLayout(self)
        self.text_edit = QLineEdit(overlay.text)
        self.text_edit.setMaxLength(MAX_OVERLAY_TEXT)
        self.font_combo = QComboBox()
        for choice in fonts:
            self.font_combo.addItem(font_label(*choice), font_key(*choice))
        self.color_combo = QComboBox()
        for name, value in (*TEXT_COLORS, ("Preto", "#000000")):
            self.color_combo.addItem(name, value)
        if not text:
            self.name_label = QLabel(overlay.name)
            self.name_label.setTextFormat(Qt.TextFormat.PlainText)
            self.name_label.setToolTip(str(overlay.image or ""))
            form.addRow(kind, self.name_label)
        else:
            form.addRow("Texto", self.text_edit)
            form.addRow("Fonte", self.font_combo)
            form.addRow("Cor", self.color_combo)
            current = (overlay.font, overlay.font_path)
            select_data(self.font_combo, font_key(*current), lambda _k: f"{overlay.font} (arquivo)")
            select_data(self.color_combo, overlay.color, lambda v: f"Outra ({v})")
        self.start_spin = self._seconds(overlay.start)
        self.end_spin = self._seconds(overlay.end)
        self.position_combo = QComboBox()
        for name, value in POSITIONS:
            self.position_combo.addItem(name, value)
        self.position_combo.setCurrentIndex(self.position_combo.findData(overlay.position))
        self.size_spin = QSpinBox()
        self.size_spin.setRange(1, 100)
        self.size_spin.setSuffix(" % da tela")
        self.size_spin.setValue(overlay.size)
        self.opacity_spin = QSpinBox()
        self.opacity_spin.setRange(5, 100)
        self.opacity_spin.setSuffix(" %")
        self.opacity_spin.setValue(max(5, overlay.opacity))
        form.addRow("Começa em (s)", self.start_spin)
        form.addRow("Termina em (s)", self.end_spin)
        form.addRow("Posição", self.position_combo)
        form.addRow("Tamanho da letra" if text else "Altura", self.size_spin)
        form.addRow("Opacidade", self.opacity_spin)
        note = QLabel(NOTE)
        note.setStyleSheet(MUTED_STYLE)
        note.setWordWrap(True)
        form.addRow(note)
        self.error_label = QLabel()
        self.error_label.setWordWrap(True)
        form.addRow(self.error_label)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.apply_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.apply_button.setText("Aplicar")
        self.apply_button.setObjectName("primary")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def _seconds(self, frame: int) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setDecimals(2)
        spin.setRange(0, 24 * 3600)
        spin.setSingleStep(0.5)
        spin.setValue(float(frame / self._rate))
        return spin

    def _frame(self, spin: QDoubleSpinBox) -> int:
        return round(Fraction(str(round(spin.value(), 2))) * self._rate)

    def overlay(self) -> Overlay:
        """Levanta ``DomainValidationError`` se algum campo não servir."""
        changes = dict(
            start=self._frame(self.start_spin), end=self._frame(self.end_spin),
            position=OverlayPosition(self.position_combo.currentData()),
            size=self.size_spin.value(),
            opacity=self.opacity_spin.value(),
        )  # fmt: skip
        if self._overlay.kind is OverlayKind.TEXT:
            family, path = font_choice(self.font_combo.currentData())
            changes.update(
                text=self.text_edit.text(), font=family, font_path=path,
                color=self.color_combo.currentData(),
            )  # fmt: skip
        return replace(self._overlay, **changes)

    def _accept(self) -> None:
        try:
            self.overlay()
        except DomainValidationError as error:
            self.error_label.setText(str(error))
            return
        self.accept()


def ask_overlay_with_dialog(
    overlay: Overlay, rate: Fraction, fonts: list[FontChoice], parent: QWidget
) -> Overlay | None:
    dialog = OverlayDialog(overlay, rate, fonts, parent)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.overlay()
