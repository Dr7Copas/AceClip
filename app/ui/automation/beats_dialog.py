"""Janela "Batidas da música": só coleta as escolhas e mostra o resultado calculado."""

from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.application.use_cases.beat_cuts import MAX_DISTANCE_MS
from app.application.use_cases.beats import EVERY, SongBeats, SongOption
from app.domain.music import (
    MAX_BPM_MILLI,
    MAX_OFFSET_MS,
    MIN_BPM_MILLI,
    BeatCorrection,
    MusicMap,
    can_scale,
    current_bpm,
    detected_tempo,
    half_beat,
    scaled_tempo,
    shifted,
    with_tempo,
)
from app.ui.automation.silence_dialog import RECALCULATE_MS, muted_label, seconds_spin
from app.ui.automation.voice_dialog import spin_box

HINT = (
    "As batidas aparecem como linhas na timeline, e os clipes grudam nelas ao arrastar. Depois, "
    "marque “Nas batidas” em Zoom e tremida ou em Sons nos cortes. Se for encaixar os cortes, "
    "faça isso primeiro: zoom e sons já postos não vão junto."
)


@dataclass(frozen=True)
class BeatsChoice:
    song: SongOption
    correction: BeatCorrection
    every: int
    first: int
    cuts_track_id: str | None  # None: não mexe nos cortes
    distance_ms: int


class BeatsDialog(QDialog):
    changed = Signal()
    remove_requested = Signal()

    def __init__(
        self,
        songs: list[SongOption],
        videos: list[tuple[str, str]],
        corrections: Mapping[str, BeatCorrection],
        shown: Mapping[str, SongBeats],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Batidas da música")
        self.setMinimumWidth(520)
        self._corrections = dict(corrections)
        self._shown = dict(shown)
        self._music: MusicMap | None = None
        self._updating = False
        layout = QVBoxLayout(self)
        layout.addWidget(muted_label(HINT))

        form = QFormLayout()
        self.song = QComboBox()
        for option in songs:
            name = option.name if len(option.name) <= 55 else f"{option.name[:54]}…"
            self.song.addItem(name, option)
        form.addRow("Música", self.song)
        self.bpm = QDoubleSpinBox()
        self.bpm.setRange(MIN_BPM_MILLI / 1000, MAX_BPM_MILLI / 1000)
        self.bpm.setDecimals(1)
        self.bpm.setSuffix(" BPM")
        self.bpm.setKeyboardTracking(False)
        self.bpm.setToolTip("Digitar um valor troca as batidas ouvidas por batidas iguais entre si")
        self.double_button = _button("×2", "Se faltar uma linha entre cada duas batidas")
        self.half_tempo_button = _button(
            "÷2",
            "Se houver linhas demais. Numa música que muda de andamento, prefira “Uma a cada 2”",
        )
        self.detected_button = _button("Detectado", "Volta às batidas ouvidas na música")
        form.addRow("Andamento", _row(self.bpm, self.double_button, self.half_tempo_button,
                                      self.detected_button))  # fmt: skip
        self.offset = spin_box(-MAX_OFFSET_MS, MAX_OFFSET_MS, 0, " ms")
        self.offset.setSingleStep(10)
        self.offset.setToolTip("Positivo atrasa as batidas, negativo adianta")
        self.half_button = _button("Meia batida", "Se as linhas caírem entre as batidas")
        form.addRow("Ajuste fino", _row(self.offset, self.half_button))
        self.every = QComboBox()
        for value in EVERY:
            self.every.addItem("Todas" if value == 1 else f"Uma a cada {value}", value)
        self.first = spin_box(1, 1, 1, "ª")
        self.first.setPrefix("a partir da ")
        self.first.setToolTip("O AceClip não sabe onde o compasso começa: escolha de ouvido")
        form.addRow("Usar", _row(self.every, self.first))
        layout.addLayout(form)

        self.cuts = QGroupBox("Encaixar nas batidas os cortes que já existem")
        self.cuts.setCheckable(True)
        self.cuts.setChecked(False)
        self.cuts.setEnabled(bool(videos))
        self.cuts.setToolTip(
            "Cada corte anda até a batida mais próxima: um clipe cresce o que o outro diminui. "
            "O vídeo não muda de duração e nenhum corte é criado"
        )
        form = QFormLayout(self.cuts)
        self.video = QComboBox()
        for track_id, name in videos:
            self.video.addItem(name, track_id)
        form.addRow("Cortes da trilha", self.video)
        self.distance = seconds_spin(50, MAX_DISTANCE_MS, 500)
        form.addRow("Andar no máximo", self.distance)
        layout.addWidget(self.cuts)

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
        self.apply_button.setText("Aplicar")
        self.apply_button.setObjectName("primary")
        self.apply_button.setEnabled(False)
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        self.remove_button = _button("Esconder batidas", "Tira as linhas da timeline")
        self.remove_button.setEnabled(bool(shown))
        self.remove_button.clicked.connect(self.remove_requested)
        buttons.addButton(self.remove_button, QDialogButtonBox.ButtonRole.ResetRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(RECALCULATE_MS)
        self._timer.timeout.connect(self.changed)
        self.song.currentIndexChanged.connect(self._song_changed)
        self.offset.valueChanged.connect(lambda v: self._correct(shifted, v))
        self.bpm.valueChanged.connect(
            lambda v: self._correct(with_tempo, self._music, round(v * 1000))
        )
        self.half_button.clicked.connect(lambda: self._correct(half_beat, self._music))
        self.double_button.clicked.connect(
            lambda: self._correct(scaled_tempo, self._music, Fraction(2))
        )
        self.half_tempo_button.clicked.connect(
            lambda: self._correct(scaled_tempo, self._music, Fraction(1, 2))
        )
        self.detected_button.clicked.connect(lambda: self._correct(detected_tempo))
        self.every.currentIndexChanged.connect(self._every_changed)
        self.first.valueChanged.connect(self._schedule)
        self.cuts.toggled.connect(self._schedule)
        self.video.currentIndexChanged.connect(self._schedule)
        self.distance.valueChanged.connect(self._schedule)
        self._song_changed()

    # --- escolhas ---
    def settings(self) -> BeatsChoice:
        return BeatsChoice(
            self.song.currentData(),
            self._correction(),
            self.every.currentData(),
            self.first.value(),
            self.video.currentData() if self.cuts.isChecked() else None,
            round(self.distance.value() * 1000),
        )

    def show_music(self, music: MusicMap | None) -> None:
        """O que foi lido da música escolhida; ``None`` enquanto não se sabe."""
        self._music = music
        self._show_correction()

    def show_busy(self, text: str) -> None:
        self.progress.setVisible(True)
        self.result.setText(text)
        self.apply_button.setEnabled(False)

    def show_result(self, text: str, can_apply: bool) -> None:
        self.progress.setVisible(False)
        self.result.setText(text)
        self.apply_button.setEnabled(can_apply)

    # --- interno ---
    def _correction(self) -> BeatCorrection:
        media_id = self.song.currentData().media_id
        return self._corrections.get(media_id) or BeatCorrection(media_id)

    def _correct(self, change, *args) -> None:
        if self._updating:
            return
        value = self._correction()
        self._corrections[value.media_id] = change(value, value.media_id, *args)
        self._show_correction()
        self._schedule()

    def _show_correction(self) -> None:
        value = self._correction()
        bpm = current_bpm(value, self._music)
        self._updating = True
        self.offset.setValue(value.offset_ms)
        self.bpm.setValue(bpm if bpm is not None else 120.0)
        self._updating = False
        self.bpm.setEnabled(self._music is not None)
        for widget in (self.offset, self.half_button):
            widget.setEnabled(self._music is not None and bpm is not None)
        for button, factor in ((self.double_button, 2), (self.half_tempo_button, Fraction(1, 2))):
            ready = self._music is not None and can_scale(value, self._music, factor)
            button.setEnabled(ready)
        heard = self._music is not None and bool(self._music.beats_ms)
        self.detected_button.setEnabled(heard and value.bpm_milli is not None)

    def _song_changed(self, *_args) -> None:
        self._music = None
        shown = self._shown.get(self.song.currentData().media_id)
        self.every.setCurrentIndex(EVERY.index(shown.every) if shown else 0)
        self.first.setMaximum(self.every.currentData())
        self.first.setValue(shown.first if shown else 1)
        self.first.setEnabled(self.every.currentData() > 1)
        self._show_correction()
        self._schedule()

    def _every_changed(self, *_args) -> None:
        self.first.setMaximum(self.every.currentData())
        self.first.setEnabled(self.every.currentData() > 1)
        self._schedule()

    def _schedule(self, *_args) -> None:
        self.apply_button.setEnabled(False)  # o resultado na tela ficou velho
        self._timer.start()


def _button(text: str, tip: str) -> QPushButton:
    button = QPushButton(text)
    button.setAutoDefault(False)
    button.setToolTip(tip)
    return button


def _row(first: QWidget, *others: QWidget) -> QHBoxLayout:
    row = QHBoxLayout()
    row.addWidget(first, 1)
    for widget in others:
        row.addWidget(widget)
    return row
