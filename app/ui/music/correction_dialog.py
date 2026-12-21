"""Diálogo "Ajustar batidas": deslocar e corrigir o andamento de uma música.

Só coleta a correção; as contas são do domínio (``app.domain.music``) e quem aplica (com
desfazer) é ``Workspace.set_beat_correction``.
"""

from fractions import Fraction

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QWidget,
)

from app.domain.music import (
    MAX_BPM_MILLI,
    MAX_OFFSET_MS,
    MIN_BPM_MILLI,
    BeatCorrection,
    MusicMap,
    current_bpm,
    detected_tempo,
    half_beat,
    scaled_tempo,
    shifted,
    with_tempo,
)
from app.ui.style import MUTED_STYLE

HINT = (
    "As batidas só ajudam a editar (desenho e encaixe na timeline); a exportação não muda. "
    "Deslocamento positivo atrasa as batidas."
)


class BeatCorrectionDialog(QDialog):
    def __init__(
        self,
        media_id: str,
        name: str,
        music: MusicMap | None,
        correction: BeatCorrection | None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Ajustar batidas — {name}")
        self.setMinimumWidth(460)
        self._media_id = media_id
        self._music = music
        self._value = correction or BeatCorrection(media_id)
        self._updating = False
        detected = (
            f"~{music.bpm:.1f} BPM, {len(music.beats_ms)} batidas"
            if music is not None and music.beats_ms
            else "sem análise (use um andamento fixo)"
        )
        self.detected_label = QLabel(detected)
        self.mode_label = QLabel()
        self.mode_label.setStyleSheet(MUTED_STYLE)
        self.offset_spin = QSpinBox()
        self.offset_spin.setRange(-MAX_OFFSET_MS, MAX_OFFSET_MS)
        self.offset_spin.setSingleStep(10)
        self.offset_spin.setSuffix(" ms")
        self.half_button = QPushButton("Meia batida")
        self.half_button.setToolTip("Para batidas que caíram no contratempo")
        self.bpm_spin = QDoubleSpinBox()
        self.bpm_spin.setRange(MIN_BPM_MILLI / 1000, MAX_BPM_MILLI / 1000)
        self.bpm_spin.setDecimals(1)
        self.bpm_spin.setSuffix(" BPM")
        self.bpm_spin.setKeyboardTracking(False)
        self.double_button = QPushButton("×2")
        self.half_tempo_button = QPushButton("÷2")
        self.detected_button = QPushButton("Voltar ao detectado")
        offset_row = QHBoxLayout()
        offset_row.addWidget(self.offset_spin, 1)
        offset_row.addWidget(self.half_button)
        tempo_row = QHBoxLayout()
        tempo_row.addWidget(self.bpm_spin, 1)
        tempo_row.addWidget(self.double_button)
        tempo_row.addWidget(self.half_tempo_button)
        tempo_row.addWidget(self.detected_button)
        hint = QLabel(HINT)
        hint.setStyleSheet(MUTED_STYLE)
        hint.setWordWrap(True)
        form = QFormLayout(self)
        form.addRow("Análise", self.detected_label)
        form.addRow("Deslocamento", offset_row)
        form.addRow("Andamento", tempo_row)
        form.addRow(self.mode_label)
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
        self.offset_spin.valueChanged.connect(
            lambda value: self._change(shifted(self._value, media_id, value))
        )
        self.half_button.clicked.connect(
            lambda: self._change(half_beat(self._value, media_id, self._music))
        )
        self.bpm_spin.valueChanged.connect(
            lambda value: self._change(
                with_tempo(self._value, media_id, self._music, round(value * 1000))
            )
        )
        self.double_button.clicked.connect(lambda: self._scale(Fraction(2)))
        self.half_tempo_button.clicked.connect(lambda: self._scale(Fraction(1, 2)))
        self.detected_button.clicked.connect(
            lambda: self._change(detected_tempo(self._value, media_id))
        )
        self._show()

    def correction(self) -> BeatCorrection:
        return self._value

    def _scale(self, factor: Fraction) -> None:
        self._change(scaled_tempo(self._value, self._media_id, self._music, factor))

    def _change(self, value: BeatCorrection) -> None:
        if self._updating:
            return
        self._value = value
        self._show()

    def _show(self) -> None:
        self._updating = True
        try:
            value, music = self._value, self._music
            has_map = music is not None and bool(music.beats_ms)
            bpm = current_bpm(value, music)
            self.offset_spin.setValue(value.offset_ms)
            self.bpm_spin.setValue(bpm if bpm is not None else 120.0)
            has_tempo = bpm is not None
            for button in (self.half_button, self.double_button, self.half_tempo_button):
                button.setEnabled(has_tempo)
            self.offset_spin.setEnabled(has_tempo)
            self.detected_button.setEnabled(value.bpm_milli is not None and has_map)
            if value.bpm_milli is not None:
                self.mode_label.setText("Andamento fixo: batidas a intervalos iguais.")
            elif has_map:
                self.mode_label.setText("Batidas detectadas na análise.")
            else:
                self.mode_label.setText("Escolha um andamento para criar as batidas.")
        finally:
            self._updating = False
