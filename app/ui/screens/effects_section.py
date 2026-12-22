"""Seção "Efeitos" do painel de propriedades: marcar um efeito o põe no clipe; os controles
dele (força com keyframes, velocidade, arquivo) só aparecem marcado. Só mostra e emite pedidos;
arrastando um controle só o número muda, e o pedido sai ao soltar (um desfazer só)."""

from collections.abc import Callable
from dataclasses import replace
from fractions import Fraction
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from app.domain.project import AceClipProject
from app.domain.timeline import AnimatedValue, Clip, ClipEffect, EffectKind, TrackKind
from app.domain.timeline.effects import AMOUNT_RANGE, EFFECT_SPEED_RANGE
from app.ui.style import MUTED_STYLE

EFFECT_CHOICES = (
    (EffectKind.SHAKE, "Tremida", "Câmera na mão. Aproxima um pouco a imagem"),
    (EffectKind.GLITCH, "Glitch", "Falha digital em rajadas"),
    (EffectKind.VHS, "VHS", "Fita antiga: linhas, grão e cores fora do lugar"),
    (EffectKind.BLUR, "Desfoque", "Imagem desfocada"),
    (EffectKind.VIGNETTE, "Vinheta", "Cantos escuros"),
    (EffectKind.LUT, "Tabela de cores (.cube)", "Usa um arquivo .cube seu para mudar as cores"),
)
MOVING = (EffectKind.SHAKE, EffectKind.GLITCH, EffectKind.VHS)
KEY_TIP = "Keyframe no cursor: marque para animar a força"
OUTSIDE = "Ponha o cursor sobre o clipe para mudar uma força com keyframes."
VALUE_WIDTH = 46


class _Slider(QWidget):
    """Controle com número; ``commit`` sai ao soltar ou a cada passo do teclado."""

    commit = Signal(int)

    def __init__(self, title: str, limits: tuple[int, int], page: int) -> None:
        super().__init__()
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(*limits)
        self.slider.setPageStep(page)
        self._number = QLabel()
        self._number.setFixedWidth(VALUE_WIDTH)
        name = QLabel(title)
        name.setStyleSheet(MUTED_STYLE)
        name.setFixedWidth(64)
        self.line = QHBoxLayout(self)
        self.line.setContentsMargins(0, 0, 0, 0)
        self.line.addWidget(name)
        self.line.addWidget(self.slider, 1)
        self.line.addWidget(self._number)
        self._filling = False
        self._shown = 0
        self.slider.valueChanged.connect(self._moved)
        self.slider.sliderReleased.connect(self._commit)

    def show_value(self, value: int) -> None:
        self._filling = True
        self._shown = value
        self.slider.setValue(value)
        self._number.setText(f"{value}%")
        self._filling = False

    def _moved(self, value: int) -> None:
        self._number.setText(f"{value}%")
        if not self._filling and not self.slider.isSliderDown():
            self._commit()

    def _commit(self) -> None:
        value = self.slider.value()
        if value != self._shown:
            self._shown = value
            self.commit.emit(value)


class EffectRow(QWidget):
    def __init__(self, kind: EffectKind, title: str, tip: str) -> None:
        super().__init__()
        self.kind = kind
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.check = QCheckBox(title)
        self.check.setToolTip(tip)
        layout.addWidget(self.check)
        self.details = QWidget()
        inner = QVBoxLayout(self.details)
        inner.setContentsMargins(20, 0, 0, 4)
        inner.setSpacing(4)
        self.file_label = QLabel()
        self.file_label.setTextFormat(Qt.TextFormat.PlainText)
        self.file_label.setWordWrap(True)
        self.file_button = QPushButton("Trocar arquivo…")
        self.amount = _Slider("Força", AMOUNT_RANGE, 10)
        self.key = QPushButton("◆")
        self.key.setCheckable(True)
        self.key.setFixedSize(32, 26)
        self.key.setStyleSheet("padding: 0px;")
        self.key.setToolTip(KEY_TIP)
        self.amount.line.addWidget(self.key)
        self.speed = _Slider("Velocidade", EFFECT_SPEED_RANGE, 25)
        for widget in (self.file_label, self.file_button):
            widget.setVisible(kind is EffectKind.LUT)
            inner.addWidget(widget)
        inner.addWidget(self.amount)
        self.speed.setVisible(kind in MOVING)
        inner.addWidget(self.speed)
        layout.addWidget(self.details)

    def show_effect(self, effect: ClipEffect | None, time: Fraction | None, locked: bool) -> None:
        """``time``: instante do arquivo no cursor (None fora do clipe)."""
        self.check.setChecked(effect is not None)
        self.check.setEnabled(not locked)
        self.details.setVisible(effect is not None)
        if effect is None:
            return
        amount = effect.amount
        inside = time is not None
        self.amount.show_value(round(amount.value_at(time)) if inside else amount.base)
        self.amount.slider.setEnabled(not locked and (inside or not amount.animated))
        self.amount.setToolTip("" if inside or not amount.animated else OUTSIDE)
        self.key.setChecked(inside and amount.keyframe_at(time) is not None)
        self.key.setEnabled(inside and not locked)
        self.speed.show_value(effect.speed)
        self.speed.slider.setEnabled(not locked)
        self.file_button.setEnabled(not locked)
        if effect.file is not None:
            missing = "" if effect.file.is_file() else "  ·  arquivo não encontrado"
            self.file_label.setText(effect.file.name + missing)
            self.file_label.setToolTip(str(effect.file))


class EffectsSection(QWidget):
    changed = Signal(str, object)  # clip_id, tuple[ClipEffect, ...]
    everywhere_requested = Signal(str, object)  # clip_id, tuple[ClipEffect, ...]
    lut_requested = Signal(str)  # clip_id: escolher o arquivo (depois, ``use_lut``)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        title = QLabel("Efeitos")
        title.setStyleSheet(MUTED_STYLE)
        layout.addWidget(title)
        self.rows = {kind: EffectRow(kind, name, tip) for kind, name, tip in EFFECT_CHOICES}
        for kind, row in self.rows.items():
            layout.addWidget(row)
            row.check.clicked.connect(lambda checked, k=kind: self._toggle(k, checked))
            row.amount.commit.connect(lambda value, k=kind: self._set_amount(k, value))
            row.speed.commit.connect(
                lambda value, k=kind: self._edit(k, lambda e: replace(e, speed=value))
            )
            row.key.clicked.connect(lambda checked, k=kind: self._toggle_key(k, checked))
        self.rows[EffectKind.LUT].file_button.clicked.connect(self._ask_lut)
        buttons = QHBoxLayout()
        self.everywhere_button = QPushButton("Em todos os clipes")
        self.everywhere_button.setToolTip(
            "Põe estes efeitos em todos os clipes desta trilha, no lugar dos que tiverem. "
            "A força vai como está no cursor, sem os keyframes"
        )
        self.clear_button = QPushButton("Tirar de todos")
        self.clear_button.setToolTip("Tira os efeitos de todos os clipes desta trilha")
        buttons.addWidget(self.everywhere_button)
        buttons.addWidget(self.clear_button)
        buttons.addStretch()
        layout.addLayout(buttons)
        self.everywhere_button.clicked.connect(self._everywhere)
        self.clear_button.clicked.connect(
            lambda: self._clip_id is not None and self.everywhere_requested.emit(self._clip_id, ())
        )
        self._clip_id: str | None = None
        self._effects: tuple[ClipEffect, ...] = ()
        self._time: Fraction | None = None

    @property
    def controls(self) -> tuple[QWidget, ...]:
        rows = self.rows.values()
        return tuple(slider for r in rows for slider in (r.amount.slider, r.speed.slider))

    def show_clip(self, project: AceClipProject, clip: Clip, playhead: int) -> None:
        self._clip_id = None  # preencher não pode gerar pedidos
        self.setVisible(clip.kind is TrackKind.VIDEO)
        if clip.kind is not TrackKind.VIDEO:
            return
        track = project.timeline.find(clip.clip_id)[0]
        inside = clip.start <= playhead < clip.end
        self._time = (
            clip.source_in + clip.source_seconds(playhead - clip.start, project.frame_rate)
            if inside
            else None
        )
        self._effects = clip.effects
        for kind, row in self.rows.items():
            row.show_effect(self._find(kind), self._time, track.locked)
        self.everywhere_button.setEnabled(bool(clip.effects) and not track.locked)
        self.clear_button.setEnabled(any(c.effects for c in track.clips) and not track.locked)
        self._clip_id = clip.clip_id

    def use_lut(self, clip_id: str, path: Path) -> None:
        """O arquivo escolhido (já conferido) entra no clipe, ou troca o que estava."""
        if clip_id != self._clip_id:
            return
        if self._find(EffectKind.LUT) is None:
            effect = ClipEffect(EffectKind.LUT, AnimatedValue(100), file=path)
            self._send((*self._effects, effect))
        else:
            self._edit(EffectKind.LUT, lambda effect: replace(effect, file=path))

    def _find(self, kind: EffectKind) -> ClipEffect | None:
        return next((e for e in self._effects if e.kind is kind), None)

    def _toggle(self, kind: EffectKind, checked: bool) -> None:
        if not checked:
            self._send(tuple(e for e in self._effects if e.kind is not kind))
        elif kind is EffectKind.LUT:
            self._ask_lut()
        else:
            self._send((*self._effects, ClipEffect(kind)))

    def _ask_lut(self) -> None:
        if self._clip_id is not None:
            self.lut_requested.emit(self._clip_id)

    def _set_amount(self, kind: EffectKind, value: int) -> None:
        def changed(effect: ClipEffect) -> ClipEffect:
            if effect.amount.animated and self._time is not None:
                return replace(effect, amount=effect.amount.with_keyframe(self._time, value))
            return replace(effect, amount=AnimatedValue(value))

        self._edit(kind, changed)

    def _toggle_key(self, kind: EffectKind, checked: bool) -> None:
        time = self._time
        if time is None:
            return

        def changed(effect: ClipEffect) -> ClipEffect:
            amount = effect.amount
            if checked:
                amount = amount.with_keyframe(time, round(amount.value_at(time)))
            else:
                amount = amount.without_keyframe(time)
            return replace(effect, amount=amount)

        self._edit(kind, changed)

    def _edit(self, kind: EffectKind, change: Callable[[ClipEffect], ClipEffect]) -> None:
        self._send(tuple(change(e) if e.kind is kind else e for e in self._effects))

    def _send(self, effects: tuple[ClipEffect, ...]) -> None:
        if self._clip_id is not None and effects != self._effects:
            self._effects = effects
            self.changed.emit(self._clip_id, effects)

    def _everywhere(self) -> None:
        """Keyframes são instantes deste arquivo: nos outros clipes não significam nada."""
        if self._clip_id is None:
            return
        fixed = tuple(
            replace(e, amount=AnimatedValue(self.rows[e.kind].amount.slider.value()))
            for e in self._effects
        )
        self.everywhere_requested.emit(self._clip_id, fixed)
