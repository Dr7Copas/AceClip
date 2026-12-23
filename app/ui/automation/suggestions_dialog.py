"""Janela "Sugestões": escolher o que procurar e marcar o que aplicar. Só coleta as escolhas."""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from enum import StrEnum

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.application.use_cases.voice_mix import MixTrack, TrackRole
from app.ui.automation.silence_dialog import RECALCULATE_MS, muted_label, seconds_spin
from app.ui.automation.voice_dialog import spin_box

HINTS = {
    "transitions": "Olha a imagem dos dois lados de cada corte. Se ela corre para um lado, "
    "sugere uma transição nessa direção; sem movimento claro, o corte seco fica.",
    "words": "Procura números, exclamações, palavras fortes (nunca, melhor, ganhei…) e palavras "
    "ditas mais alto. As marcadas saem na cor escolhida em Legendas → Estilo…",
    "impacts": "Procura sons muito acima do normal e olha se a imagem também muda de repente. "
    "Os mais fortes ganham zoom com tremida; os outros, um zoom leve.",
}
FORCES = (("Leve", 60), ("Média", 100), ("Forte", 160))
FROM_USER = Qt.ItemDataRole.UserRole


class SuggestionKind(StrEnum):
    TRANSITIONS = "transitions"
    IMPACTS = "impacts"
    WORDS = "words"


@dataclass(frozen=True)
class SuggestionChoice:
    kind: SuggestionKind
    video_track_id: str
    sound_track_id: str | None
    above_db: int
    interval_ms: int
    force: int
    replace_animated: bool


@dataclass(frozen=True)
class SuggestionRow:
    key: str
    frame: int
    text: str
    checked: bool = True  # como aparece antes de o usuário mexer


class SuggestionsDialog(QDialog):
    changed = Signal()
    remove_requested = Signal()  # a base das automações espera; aqui não há o que tirar
    go_to = Signal(int)  # quadro

    def __init__(
        self,
        videos: list[tuple[str, str]],
        sounds: list[MixTrack],
        parent: QWidget | None = None,
        *,
        has_captions: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Sugestões")
        self.setMinimumWidth(560)
        self._choices: dict[str, bool] = {}  # o que o usuário marcou ou desmarcou
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.kind = QComboBox()
        self.kind.addItem("Transições conforme o movimento", SuggestionKind.TRANSITIONS)
        if sounds:
            self.kind.addItem("Zoom nos momentos de impacto", SuggestionKind.IMPACTS)
        if has_captions:
            self.kind.addItem("Palavras importantes nas legendas", SuggestionKind.WORDS)
        form.addRow("Sugerir", self.kind)
        layout.addLayout(form)
        self.hint = muted_label("")
        layout.addWidget(self.hint)
        self.video_box = QWidget()
        form = QFormLayout(self.video_box)
        self.video = QComboBox()
        voices = [t.track_id for t in sounds if t.role is TrackRole.VOICE]
        self._voice = voices[0] if voices else None
        for track_id, name in videos:
            self.video.addItem(name, track_id)
        form.addRow("Trilha de vídeo", self.video)
        form.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.video_box)

        self.impact_box = QWidget()
        form = QFormLayout(self.impact_box)
        form.setContentsMargins(0, 0, 0, 0)
        self.sound = QComboBox()
        for track in sounds:
            detail = track.detail if len(track.detail) <= 40 else f"{track.detail[:39]}…"
            self.sound.addItem(f"{track.name} · {detail}", track.track_id)
        # o jogo costuma ter os impactos; a fala, não
        other = next((i for i, t in enumerate(sounds) if t.role is not TrackRole.VOICE), 0)
        self.sound.setCurrentIndex(other if sounds else -1)
        form.addRow("Som de", self.sound)
        self.above = spin_box(1, 24, 8, " dB")
        self.above.setToolTip("Quanto acima do volume normal da trilha. Menor acha mais momentos")
        form.addRow("Mais forte que o normal em", self.above)
        self.interval = seconds_spin(500, 60_000, 3000)
        form.addRow("Tempo mínimo entre momentos", self.interval)
        self.force = QComboBox()
        for name, value in FORCES:
            self.force.addItem(name, value)
        self.force.setCurrentIndex(1)
        form.addRow("Intensidade", self.force)
        self.replace_animated = QCheckBox("Substituir enquadramentos que já têm keyframes")
        self.replace_animated.setToolTip(
            "Tira o zoom e o foco animados dos clipes que ganharem um impacto"
        )
        form.addRow(self.replace_animated)
        layout.addWidget(self.impact_box)

        self.list = QListWidget()
        self.list.setMinimumHeight(180)
        self.list.setAlternatingRowColors(False)
        layout.addWidget(self.list, 1)
        row = QHBoxLayout()
        self.go_button = _button("Ir até", "Leva o cursor da timeline até este momento")
        self.all_button = _button("Marcar todas", "")
        self.none_button = _button("Desmarcar todas", "")
        for button in (self.go_button, self.all_button, self.none_button):
            row.addWidget(button)
        row.addStretch()
        layout.addLayout(row)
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
        self.apply_button.setText("Aplicar marcadas")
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
        self.kind.currentIndexChanged.connect(self._search_changed)
        for combo in (self.video, self.sound):
            combo.currentIndexChanged.connect(self._search_changed)
        for spin in (self.above, self.interval):
            spin.valueChanged.connect(self._schedule)
        self.force.currentIndexChanged.connect(self._schedule)
        self.replace_animated.toggled.connect(self._schedule)
        self.list.itemChanged.connect(self._item_changed)
        self.list.itemActivated.connect(lambda _item: self._go())
        self.list.currentItemChanged.connect(lambda *_: self._update_buttons())
        self.go_button.clicked.connect(self._go)
        self.all_button.clicked.connect(lambda: self._mark_all(True))
        self.none_button.clicked.connect(lambda: self._mark_all(False))
        self._update_kind()
        self._update_buttons()

    # --- escolhas ---
    def settings(self) -> SuggestionChoice:
        kind = SuggestionKind(self.kind.currentData())
        return SuggestionChoice(
            kind,
            self.video.currentData(),
            self._voice if kind is SuggestionKind.WORDS else self.sound.currentData(),
            self.above.value(),
            round(self.interval.value() * 1000),
            self.force.currentData(),
            self.replace_animated.isChecked(),
        )

    def show_rows(self, rows: Sequence[SuggestionRow]) -> Collection[str]:
        """Mostra as sugestões e devolve as chaves marcadas. O que o usuário já marcou ou
        desmarcou continua assim quando a conta é refeita."""
        shown = [self.list.item(i).data(FROM_USER) for i in range(self.list.count())]
        if shown != list(rows):
            current = self.list.currentRow()
            self.list.blockSignals(True)
            self.list.clear()
            for row in rows:
                item = QListWidgetItem(row.text)
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setData(FROM_USER, row)
                item.setCheckState(_state(self._choices.get(row.key, row.checked)))
                self.list.addItem(item)
            self.list.setCurrentRow(min(current, len(rows) - 1))
            self.list.blockSignals(False)
            self._update_buttons()
        return {row.key for row in rows if self._choices.get(row.key, row.checked)}

    def show_progress(self, fraction: float) -> None:
        self.progress.setRange(0, 100)
        self.progress.setValue(round(fraction * 100))

    def show_busy(self, text: str) -> None:
        self.progress.setRange(0, 0)
        self.progress.setVisible(True)
        self.result.setText(text)
        self.apply_button.setEnabled(False)

    def show_result(self, text: str, can_apply: bool) -> None:
        self.progress.setVisible(False)
        self.result.setText(text)
        self.apply_button.setEnabled(can_apply)

    # --- interno ---
    def _item_changed(self, item: QListWidgetItem) -> None:
        self._choices[item.data(FROM_USER).key] = item.checkState() is Qt.CheckState.Checked
        self._schedule()

    def _mark_all(self, checked: bool) -> None:
        for i in range(self.list.count()):
            self.list.item(i).setCheckState(_state(checked))

    def _go(self) -> None:
        item = self.list.currentItem()
        if item is not None:
            self.go_to.emit(item.data(FROM_USER).frame)

    def _update_buttons(self) -> None:
        self.go_button.setEnabled(self.list.currentItem() is not None)
        self.all_button.setEnabled(self.list.count() > 0)
        self.none_button.setEnabled(self.list.count() > 0)

    def _update_kind(self) -> None:
        kind = SuggestionKind(self.kind.currentData())
        self.hint.setText(HINTS[kind.value])
        self.video_box.setVisible(kind is not SuggestionKind.WORDS)
        self.impact_box.setVisible(kind is SuggestionKind.IMPACTS)

    def _search_changed(self, *_args) -> None:
        self._update_kind()
        self._choices.clear()  # outra busca: as marcas de antes não dizem nada desta
        self.show_rows(())
        self._schedule()

    def _schedule(self, *_args) -> None:
        self.apply_button.setEnabled(False)  # o resultado na tela ficou velho
        self._timer.start()


def _state(checked: bool) -> Qt.CheckState:
    return Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked


def _button(text: str, tip: str) -> QPushButton:
    button = QPushButton(text)
    button.setAutoDefault(False)
    button.setToolTip(tip)
    return button
