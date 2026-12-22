"""Janela "Cortar silêncios": só coleta as escolhas e mostra o resultado calculado."""

from dataclasses import dataclass

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QProgressBar,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app.application.use_cases.silence_cut import AudioTrackOption
from app.domain.silence import (
    MAX_MARGIN_MS,
    MAX_SILENCE_MS,
    MAX_THRESHOLD_DB,
    MIN_SILENCE_MS,
    MIN_THRESHOLD_DB,
    SilenceSettings,
)
from app.ui.style import MUTED_STYLE

HINT = (
    "Tira as pausas e junta o resto. Com o jogo e o microfone em faixas separadas, deixe "
    "marcada só a da sua voz: o jogo quase nunca fica em silêncio. Os trechos em vermelho "
    "na timeline são os que saem."
)
RECALCULATE_MS = 150


@dataclass(frozen=True)
class SilenceChoice:
    track_ids: tuple[str, ...]
    settings: SilenceSettings
    only_selected: bool
    cut_other_audio: bool
    soften: bool


class SilenceDialog(QDialog):
    changed = Signal()

    def __init__(
        self, tracks: list[AudioTrackOption], has_selection: bool, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Cortar silêncios")
        self.setMinimumWidth(460)
        layout = QVBoxLayout(self)
        layout.addWidget(muted_label(HINT))
        form = QFormLayout()
        layout.addLayout(form)

        self.track_checks: dict[str, QCheckBox] = {}
        box = QVBoxLayout()
        recordings = any(t.from_recording and not t.muted for t in tracks)
        for track in tracks:
            kind = "som da gravação" if track.from_recording else "áudio solto"
            check = QCheckBox(f"{track.name} ({kind}{', silenciada' if track.muted else ''})")
            check.setChecked(not track.muted and (track.from_recording or not recordings))
            check.toggled.connect(self._schedule)
            self.track_checks[track.track_id] = check
            box.addWidget(check)
        form.addRow("Ouvir", box)

        defaults = SilenceSettings()
        self.threshold = QSpinBox()
        self.threshold.setRange(MIN_THRESHOLD_DB, MAX_THRESHOLD_DB)
        self.threshold.setSuffix(" dB")
        self.threshold.setValue(defaults.threshold_db)
        self.threshold.setToolTip(
            "Abaixo disso é silêncio (valor aproximado, do som original do arquivo). Mais "
            "perto de zero corta mais."
        )
        form.addRow("Limite de volume", self.threshold)
        self.min_silence = seconds_spin(MIN_SILENCE_MS, MAX_SILENCE_MS, defaults.min_silence_ms)
        self.min_silence.setToolTip("Pausas mais curtas que isso ficam.")
        form.addRow("Cortar pausas a partir de", self.min_silence)
        self.margin = seconds_spin(0, MAX_MARGIN_MS, defaults.margin_ms)
        self.margin.setToolTip("Quanto de silêncio deixar antes e depois de cada fala.")
        form.addRow("Folga em cada lado", self.margin)
        self.only_selected = QCheckBox("Só no clipe selecionado")
        self.only_selected.setVisible(has_selection)
        form.addRow(self.only_selected)
        self.cut_other_audio = QCheckBox("Cortar também os áudios soltos que não estão marcados")
        self.cut_other_audio.setToolTip(
            "Marque se houver um áudio gravado junto (ex.: outro microfone), para manter a "
            "sincronia. Desmarcado, músicas e efeitos seguem inteiros."
        )
        self.cut_other_audio.setVisible(any(not t.from_recording for t in tracks))
        form.addRow(self.cut_other_audio)

        self.soften = QCheckBox("Suavizar o som nas emendas")
        self.soften.setToolTip(
            "Um fade de um quadro no áudio de cada emenda, para o som do jogo não estalar."
        )
        self.soften.setChecked(True)
        form.addRow(self.soften)

        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        layout.addWidget(self.progress)
        self.result = QLabel()
        self.result.setWordWrap(True)
        layout.addWidget(self.result)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.apply_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.apply_button.setText("Cortar")
        self.apply_button.setObjectName("primary")
        self.apply_button.setEnabled(False)
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(RECALCULATE_MS)
        self._timer.timeout.connect(self.changed)
        for spin in (self.threshold, self.min_silence, self.margin):
            spin.valueChanged.connect(self._schedule)
        for check in (self.only_selected, self.cut_other_audio, self.soften):
            check.toggled.connect(self._schedule)

    def choice(self) -> SilenceChoice:
        return SilenceChoice(
            tuple(key for key, check in self.track_checks.items() if check.isChecked()),
            SilenceSettings(
                self.threshold.value(),
                round(self.min_silence.value() * 1000),
                round(self.margin.value() * 1000),
            ),
            self.only_selected.isChecked(),
            self.cut_other_audio.isChecked(),
            self.soften.isChecked(),
        )

    def show_busy(self, text: str) -> None:
        self.progress.setVisible(True)
        self.result.setText(text)
        self.apply_button.setEnabled(False)

    def show_result(self, text: str, can_apply: bool) -> None:
        self.progress.setVisible(False)
        self.result.setText(text)
        self.apply_button.setEnabled(can_apply)

    def _schedule(self, *_args) -> None:
        self.apply_button.setEnabled(False)  # o resultado na tela ficou velho
        self._timer.start()


def muted_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setStyleSheet(MUTED_STYLE)
    label.setWordWrap(True)
    label.setAlignment(Qt.AlignmentFlag.AlignTop)
    return label


def seconds_spin(low_ms: int, high_ms: int, value_ms: int) -> QDoubleSpinBox:
    spin = QDoubleSpinBox()
    spin.setDecimals(2)
    spin.setSingleStep(0.05)
    spin.setRange(low_ms / 1000, high_ms / 1000)
    spin.setSuffix(" s")
    spin.setValue(value_ms / 1000)
    return spin
