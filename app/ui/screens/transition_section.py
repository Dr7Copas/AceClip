"""Seção "Transição" do painel de propriedades: tipo, direção e duração no corte depois do
clipe, e os botões que aplicam (ou tiram) a mesma transição em todos os cortes da trilha.
Só mostra e emite pedidos."""

from fractions import Fraction
from itertools import pairwise

from PySide6.QtCore import QLocale, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QWidget,
)

from app.domain.frame_rate import FrameRate
from app.domain.project import AceClipProject
from app.domain.timeline import Clip, Direction, TrackKind, Transition, TransitionKind
from app.domain.timing import Rounding, frames_to_seconds, seconds_to_frames
from app.ui.style import MUTED_STYLE

TRANSITION_CHOICES = (
    ("Nenhuma", None),
    ("Esmaecer", TransitionKind.FADE),
    ("Escurecer (passa pelo preto)", TransitionKind.FADE_BLACK),
    ("Clarão (passa pelo branco)", TransitionKind.FLASH),
    ("Zoom", TransitionKind.ZOOM),
    ("Desfoque", TransitionKind.BLUR),
    ("Pixelizar", TransitionKind.PIXELATE),
    ("Círculo", TransitionKind.CIRCLE),
    ("Limpar", TransitionKind.WIPE),
    ("Deslizar", TransitionKind.SLIDE),
    ("Chicote", TransitionKind.WHIP),
    ("Giro", TransitionKind.SPIN),
    ("Glitch (falha digital)", TransitionKind.GLITCH),
    ("Cores separadas (RGB)", TransitionKind.RGB_SPLIT),
    ("Luz", TransitionKind.LIGHT),
    ("Distorção (ondas)", TransitionKind.DISTORT),
)
DIRECTION_CHOICES = (
    ("Para a esquerda", Direction.LEFT),
    ("Para a direita", Direction.RIGHT),
    ("Para cima", Direction.UP),
    ("Para baixo", Direction.DOWN),
)
SPIN_CHOICES = (("Anti-horário", Direction.LEFT), ("Horário", Direction.RIGHT))
DEFAULT_TRANSITION_SECONDS = 0.5
NO_NEXT = "Encoste outro clipe depois deste para usar uma transição."
APPLY_ALL_TIP = "Usa esta transição em todos os cortes desta trilha (um passo de desfazer)"


class TransitionSection(QWidget):
    changed = Signal(str, object)  # clip_id, Transition | None
    apply_all_requested = Signal(str, object)  # clip_id, Transition
    clear_all_requested = Signal(str)  # clip_id
    samples_requested = Signal(str)  # clip_id

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        form = QFormLayout(self)
        form.setContentsMargins(0, 0, 0, 0)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        self.kind = QComboBox()
        for text, kind in TRANSITION_CHOICES:
            self.kind.addItem(text, kind)
        self.direction = QComboBox()
        for text, direction in DIRECTION_CHOICES:
            self.direction.addItem(text, direction)
        self.length = QDoubleSpinBox()
        self.length.setRange(0.1, 10.0)
        self.length.setSingleStep(0.1)
        self.length.setSuffix(" s")
        self.length.setKeyboardTracking(False)
        self.length.setLocale(QLocale(QLocale.Language.Portuguese, QLocale.Country.Brazil))
        self.length.setValue(DEFAULT_TRANSITION_SECONDS)
        for title, control in (
            ("Transição para o próximo", self.kind),
            ("Direção", self.direction),
            ("Duração", self.length),
        ):
            name = QLabel(title)
            name.setStyleSheet(MUTED_STYLE)
            form.addRow(name, control)
        self.samples_button = QPushButton("Ver amostras…")
        self.samples_button.setToolTip("Mostra cada transição se mexendo neste corte")
        form.addRow(self.samples_button)
        row = QHBoxLayout()
        self.apply_all_button = QPushButton("Em todos os cortes")
        self.apply_all_button.setToolTip(APPLY_ALL_TIP)
        self.clear_all_button = QPushButton("Tirar de todos")
        self.clear_all_button.setToolTip("Tira as transições de todos os cortes desta trilha")
        row.addWidget(self.apply_all_button)
        row.addWidget(self.clear_all_button)
        row.addStretch()
        form.addRow(row)
        self.hint = QLabel()
        self.hint.setStyleSheet(MUTED_STYLE)
        self.hint.setWordWrap(True)
        form.addRow(self.hint)
        self.controls = (self.kind, self.direction, self.length)

        self._clip_id: str | None = None
        self._rate: FrameRate | None = None
        self._current: Transition | None = None
        self.kind.currentIndexChanged.connect(self._on_kind)
        self.direction.currentIndexChanged.connect(lambda _i: self._commit())
        self.length.valueChanged.connect(lambda _v: self._commit())
        self.apply_all_button.clicked.connect(self._apply_all)
        self.samples_button.clicked.connect(
            lambda: self._clip_id is not None and self.samples_requested.emit(self._clip_id)
        )
        self.clear_all_button.clicked.connect(
            lambda: self._clip_id is not None and self.clear_all_requested.emit(self._clip_id)
        )

    def show_clip(self, project: AceClipProject, clip: Clip) -> None:
        self._clip_id = None  # preencher não pode gerar comandos
        video = next(
            (c for c in project.timeline.group(clip.clip_id) if c.kind is TrackKind.VIDEO), None
        )
        self.setVisible(video is not None)
        if video is None:
            return
        track = project.timeline.find(video.clip_id)[0]
        has_next = any(c.start == video.end for c in track.clips)
        has_cuts = any(a.end == b.start for a, b in pairwise(track.clips))
        current = video.transition_out
        self._current = current
        kinds = [kind for _text, kind in TRANSITION_CHOICES]
        known = current is None or current.kind in kinds
        # um tipo fora da lista fica como está: o combo vazio não vira comando
        self.kind.setCurrentIndex(kinds.index(current.kind if current else None) if known else -1)
        self._offer_directions(current.direction if current else Direction.LEFT)
        if current is not None:
            self.length.setValue(float(frames_to_seconds(current.duration, project.frame_rate)))
        else:  # não herdar direção e duração do clipe mostrado antes
            self.length.setValue(DEFAULT_TRANSITION_SECONDS)
        enabled = has_next and not track.locked and known
        self.kind.setEnabled(enabled)
        self.length.setEnabled(enabled)
        self.samples_button.setEnabled(enabled)
        self.direction.setEnabled(enabled and current is not None and current.kind.directional)
        self.apply_all_button.setEnabled(enabled and current is not None)
        self.clear_all_button.setEnabled(has_cuts and not track.locked)
        self.hint.setText("" if has_next else NO_NEXT)
        self.hint.setVisible(not has_next)
        self._rate, self._clip_id = project.frame_rate, clip.clip_id

    def chosen(self) -> Transition | None:
        data = self.kind.currentData()
        if data is None or self._rate is None:
            return None
        return self.built(TransitionKind(data), self.chosen_direction())

    def chosen_direction(self) -> Direction:
        return Direction(self.direction.currentData())

    def built(self, kind: TransitionKind, direction: Direction) -> Transition:
        """Com a duração do painel."""
        frames = seconds_to_frames(
            Fraction(round(self.length.value() * 100), 100), self._rate, Rounding.NEAREST
        )
        # sem direção (esmaecer, zoom...): a direção não conta como mudança
        return Transition(kind, max(1, frames), direction if kind.directional else Direction.LEFT)

    def _on_kind(self, _index: int) -> None:
        if self._clip_id is not None:
            self._offer_directions(self.chosen_direction())
            self._commit()

    def _offer_directions(self, wanted: Direction) -> None:
        """O giro só tem dois sentidos; os outros, quatro lados."""
        spin = self.kind.currentData() == TransitionKind.SPIN
        blocked = self.direction.blockSignals(True)
        self.direction.clear()
        for text, value in SPIN_CHOICES if spin else DIRECTION_CHOICES:
            self.direction.addItem(text, value)
        if spin and wanted in (Direction.UP, Direction.DOWN):
            wanted = Direction.LEFT if wanted is Direction.UP else Direction.RIGHT
        offered = [value for _text, value in (SPIN_CHOICES if spin else DIRECTION_CHOICES)]
        self.direction.setCurrentIndex(offered.index(wanted))
        self.direction.blockSignals(blocked)

    def _commit(self) -> None:
        if self._clip_id is None:
            return
        chosen = self.chosen()
        self.direction.setEnabled(chosen is not None and chosen.kind.directional)
        self.apply_all_button.setEnabled(chosen is not None)
        if chosen != self._current:
            self._current = chosen
            self.changed.emit(self._clip_id, chosen)

    def _apply_all(self) -> None:
        chosen = self.chosen()
        if self._clip_id is not None and chosen is not None:
            self.apply_all_requested.emit(self._clip_id, chosen)
