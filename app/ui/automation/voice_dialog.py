"""Janela "Música e voz": só coleta as escolhas e mostra o resultado calculado."""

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
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app.application.use_cases.voice_mix import MixSettings, MixTrack, TrackRole
from app.domain.silence import MAX_THRESHOLD_DB, MIN_THRESHOLD_DB
from app.domain.voice import LEVEL_TARGET_RANGE, DuckSettings
from app.ui.automation.silence_dialog import RECALCULATE_MS, muted_label, seconds_spin

HINT = (
    "Diga o que é cada trilha. Se o jogo e a voz estão na mesma faixa, o som do jogo também "
    "conta como fala. Os trechos em dourado na timeline são onde a música abaixa. "
    "Corte os vídeos antes: se cortar depois, refaça com “Substituir” marcado."
)
ROLES = (
    ("Não mexer", TrackRole.NONE),
    ("É a voz", TrackRole.VOICE),
    ("Abaixar na fala", TrackRole.LOWER),
)
LEVEL_NOTE = (
    "Cada frase vai para o mesmo nível, com no máximo 200% de volume. O preview não passa de "
    "100%: uma voz aumentada só se ouve inteira na exportação."
)


class VoiceDialog(QDialog):
    changed = Signal()
    remove_requested = Signal()

    def __init__(self, tracks: list[MixTrack], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Música e voz")
        self.setMinimumWidth(500)
        layout = QVBoxLayout(self)
        layout.addWidget(muted_label(HINT))
        self.roles: dict[str, QComboBox] = {}
        form = QFormLayout()
        for track in tracks:
            combo = QComboBox()
            for text, role in ROLES:
                combo.addItem(text, role)
            combo.setCurrentIndex(combo.findData(track.role))
            combo.currentIndexChanged.connect(self._schedule)
            self.roles[track.track_id] = combo
            muted = " (silenciada)" if track.muted else ""
            detail = track.detail if len(track.detail) <= 40 else f"{track.detail[:39]}…"
            label = QLabel(f"{track.name} · {detail}{muted}")
            label.setToolTip(track.detail)
            form.addRow(label, combo)
        self.threshold = spin_box(MIN_THRESHOLD_DB, MAX_THRESHOLD_DB, -35, " dB")
        self.threshold.setToolTip("Som da voz abaixo disso não conta como fala (valor aproximado)")
        form.addRow("Limite de volume da fala", self.threshold)
        layout.addLayout(form)

        defaults = DuckSettings()
        self.duck = QGroupBox("Abaixar a música quando há fala")
        self.duck.setCheckable(True)
        self.duck.setChecked(True)
        form = QFormLayout(self.duck)
        self.amount = spin_box(3, 40, defaults.amount_db, " dB")
        self.amount.setToolTip("12 dB deixam a música em cerca de 25% do volume dela")
        form.addRow("Quanto abaixar", self.amount)
        self.down = seconds_spin(50, 2000, defaults.down_ms)
        form.addRow("Tempo para abaixar", self.down)
        self.up = seconds_spin(50, 3000, defaults.up_ms)
        form.addRow("Tempo para voltar", self.up)
        self.pause = seconds_spin(200, 10_000, defaults.pause_ms)
        self.pause.setToolTip("Em pausas mais curtas que isso, a música continua baixa")
        form.addRow("Voltar só em pausas a partir de", self.pause)
        layout.addWidget(self.duck)

        self.level = QGroupBox("Nivelar o volume da voz")
        self.level.setCheckable(True)
        self.level.setChecked(False)
        form = QFormLayout(self.level)
        form.addRow(muted_label(LEVEL_NOTE))
        self.auto_target = QCheckBox("Usar o nível do meio das frases")
        self.auto_target.setChecked(True)
        form.addRow(self.auto_target)
        self.target = spin_box(*LEVEL_TARGET_RANGE, -18, " dB")
        self.target.setToolTip("Mais perto de zero é mais alto (valor aproximado)")
        form.addRow("Nível da fala", self.target)
        layout.addWidget(self.level)

        self.replace_animated = QCheckBox("Substituir os volumes que já têm keyframes")
        self.replace_animated.setToolTip(
            "Desmarcado, esses clipes ficam como estão. Marque para refazer um ajuste anterior."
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
        self.remove_button = QPushButton("Voltar ao volume fixo")
        self.remove_button.setToolTip(
            "Tira os keyframes de volume das trilhas marcadas como voz ou para abaixar"
        )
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
        for spin in (self.threshold, self.amount, self.down, self.up, self.pause, self.target):
            spin.valueChanged.connect(self._schedule)
        for box in (self.duck, self.level, self.auto_target, self.replace_animated):
            box.toggled.connect(self._schedule)
        self._update_target()

    def settings(self) -> MixSettings:
        return MixSettings(
            {track_id: TrackRole(combo.currentData()) for track_id, combo in self.roles.items()},
            self.threshold.value(),
            DuckSettings(
                self.amount.value(),
                round(self.down.value() * 1000),
                round(self.up.value() * 1000),
                round(self.pause.value() * 1000),
            )
            if self.duck.isChecked()
            else None,
            self.level.isChecked(),
            None if self.auto_target.isChecked() else self.target.value(),
            self.replace_animated.isChecked(),
        )

    def show_target(self, target_db: int) -> None:
        """O nível calculado, para o usuário partir dele se quiser escolher outro."""
        if self.auto_target.isChecked():
            self.target.blockSignals(True)
            self.target.setValue(target_db)
            self.target.blockSignals(False)

    def show_busy(self, text: str) -> None:
        self.progress.setVisible(True)
        self.result.setText(text)
        self.apply_button.setEnabled(False)

    def show_result(self, text: str, can_apply: bool) -> None:
        self.progress.setVisible(False)
        self.result.setText(text)
        self.apply_button.setEnabled(can_apply)

    def _update_target(self) -> None:
        self.target.setEnabled(self.level.isChecked() and not self.auto_target.isChecked())

    def _schedule(self, *_args) -> None:
        self._update_target()
        self.apply_button.setEnabled(False)  # o resultado na tela ficou velho
        self._timer.start()


def beats_box(available: bool) -> QCheckBox:
    """Opção "nas batidas" das outras janelas: só com batidas à mostra na timeline."""
    box = QCheckBox("Nas batidas da música" + ("" if available else " (use antes “Batidas…”)"))
    box.setEnabled(available)
    box.setToolTip("Em todas as linhas de batida da timeline; o tempo mínimo não vale para elas")
    return box


def spin_box(low: int, high: int, value: int, suffix: str) -> QSpinBox:
    spin = QSpinBox()
    spin.setRange(low, high)
    spin.setSuffix(suffix)
    spin.setValue(value)
    return spin
