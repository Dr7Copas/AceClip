"""Janela "Zoom e tremida": só coleta as escolhas e mostra o resultado calculado."""

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.application.use_cases.auto_motion import MotionPlan
from app.application.use_cases.voice_mix import MixTrack, TrackRole
from app.domain.motion import MotionSettings
from app.ui.automation.silence_dialog import RECALCULATE_MS, muted_label, seconds_spin
from app.ui.automation.voice_dialog import beats_box, spin_box

HINT = (
    "Os trechos em dourado na timeline são onde a imagem se mexe. Durante o play, o efeito "
    "aparece assim que o AceClip termina de preparar o trecho. Corte os vídeos e mude o formato do "
    "projeto antes; se mudar depois, refaça com “Substituir” marcado."
)


class MotionDialog(QDialog):
    changed = Signal()
    remove_requested = Signal()

    def __init__(
        self,
        videos: list[tuple[str, str]],
        sounds: list[MixTrack],
        parent: QWidget | None = None,
        *,
        has_beats: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Zoom e tremida")
        self.setMinimumWidth(500)
        layout = QVBoxLayout(self)
        layout.addWidget(muted_label(HINT))

        when = QGroupBox("Quando")
        form = QFormLayout(when)
        self.video = QComboBox()
        for track_id, name in videos:
            self.video.addItem(name, track_id)
        form.addRow("Trilha de vídeo", self.video)
        self.cuts = QCheckBox("Em cada corte")
        self.cuts.setChecked(True)
        form.addRow(self.cuts)
        self.beats = beats_box(has_beats)
        form.addRow(self.beats)
        self.loud = QCheckBox("Quando o som fica forte")
        self.loud.setEnabled(bool(sounds))
        self.loud.setToolTip(
            "Fala alta, grito ou impacto. Com jogo e voz na mesma faixa, o som do jogo também conta"
        )
        form.addRow(self.loud)
        self.sound = QComboBox()
        for track in sounds:
            detail = track.detail if len(track.detail) <= 40 else f"{track.detail[:39]}…"
            self.sound.addItem(f"{track.name} · {detail}", track.track_id)
        voice = next((i for i, t in enumerate(sounds) if t.role is TrackRole.VOICE), 0)
        self.sound.setCurrentIndex(voice if sounds else -1)
        form.addRow("Som de", self.sound)
        self.above = spin_box(1, 24, 6, " dB")
        self.above.setToolTip("Quanto acima do volume normal da trilha. Menor pega mais momentos")
        form.addRow("Mais forte que o normal em", self.above)
        self.interval = seconds_spin(0, 60_000, 2000)
        form.addRow("Tempo mínimo entre efeitos", self.interval)
        layout.addWidget(when)

        defaults = MotionSettings()
        self.zoom = _effect("Zoom", True)
        form = QFormLayout(self.zoom)
        self.zoom_amount = spin_box(1, 100, defaults.zoom_percent, "%")
        self.zoom_amount.setToolTip("Quanto a imagem cresce antes de voltar ao normal")
        form.addRow("Intensidade", self.zoom_amount)
        layout.addWidget(self.zoom)
        self.shake = _effect("Tremida", False)
        form = QFormLayout(self.shake)
        self.shake_amount = spin_box(1, 10, 4, "")
        self.shake_amount.setToolTip(
            "De 1 a 10. A imagem cresce um pouco enquanto treme, para não mostrar bordas pretas"
        )
        form.addRow("Intensidade", self.shake_amount)
        layout.addWidget(self.shake)
        form = QFormLayout()
        self.duration = seconds_spin(200, 3000, defaults.duration_ms)
        form.addRow("Duração de cada efeito", self.duration)
        layout.addLayout(form)

        self.replace_animated = QCheckBox("Substituir enquadramentos que já têm keyframes")
        self.replace_animated.setToolTip(
            "Desmarcado, esses clipes ficam como estão. Marque para refazer um ajuste "
            "anterior: tira também o zoom e o foco animados à mão nessa trilha."
        )
        layout.addWidget(self.replace_animated)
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
        self.remove_button = QPushButton("Voltar ao enquadramento fixo")
        self.remove_button.setToolTip("Tira os keyframes de zoom e foco dos clipes dessa trilha")
        self.remove_button.setAutoDefault(False)
        self.remove_button.clicked.connect(self.remove_requested)
        buttons.addButton(self.remove_button, QDialogButtonBox.ButtonRole.ResetRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(RECALCULATE_MS)
        self._timer.timeout.connect(self.changed)
        for spin in (self.above, self.interval, self.zoom_amount, self.shake_amount, self.duration):
            spin.valueChanged.connect(self._schedule)
        for combo in (self.video, self.sound):
            combo.currentIndexChanged.connect(self._schedule)
        for box in (self.cuts, self.beats, self.loud, self.zoom, self.shake, self.replace_animated):
            box.toggled.connect(self._schedule)
        self._update_sound()

    def settings(self) -> MotionPlan:
        return MotionPlan(
            self.video.currentData(),
            self.cuts.isChecked(),
            self.sound.currentData() if self.loud.isChecked() else None,
            self.above.value(),
            round(self.interval.value() * 1000),
            MotionSettings(
                self.zoom_amount.value() if self.zoom.isChecked() else 0,
                self.shake_amount.value() if self.shake.isChecked() else 0,
                round(self.duration.value() * 1000),
            ),
            self.replace_animated.isChecked(),
            self.beats.isChecked(),
        )

    def show_busy(self, text: str) -> None:
        self.progress.setVisible(True)
        self.result.setText(text)
        self.apply_button.setEnabled(False)

    def show_result(self, text: str, can_apply: bool) -> None:
        self.progress.setVisible(False)
        self.result.setText(text)
        self.apply_button.setEnabled(can_apply)

    def _update_sound(self) -> None:
        self.sound.setEnabled(self.loud.isChecked())
        self.above.setEnabled(self.loud.isChecked())

    def _schedule(self, *_args) -> None:
        self._update_sound()
        self.apply_button.setEnabled(False)  # o resultado na tela ficou velho
        self._timer.start()


def _effect(title: str, checked: bool) -> QGroupBox:
    box = QGroupBox(title)
    box.setCheckable(True)
    box.setChecked(checked)
    return box
