"""Parte da janela de estilo com a animação, o brilho e os ajustes finos (Etapa 9.12)."""

from collections.abc import Callable
from dataclasses import replace

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QComboBox, QFormLayout, QHBoxLayout, QLabel, QSlider, QWidget

from app.domain.captions import CaptionAnimation, CaptionBackground, CaptionStyle
from app.domain.captions.style import (
    CAPTION_SPEED_RANGE,
    OFFSET_RANGE,
    PERCENT_RANGE,
    SCALE_RANGE,
    SPACING_RANGE,
)

ANIMATIONS = (
    ("Sem animação", CaptionAnimation.NONE),
    ("Palavra por palavra", CaptionAnimation.WORD_BY_WORD),
    ("Salto", CaptionAnimation.BOUNCE),
    ("Batida (pulsa a cada palavra)", CaptionAnimation.BEAT),
    ("Tremida", CaptionAnimation.SHAKE),
    ("Zoom", CaptionAnimation.ZOOM),
    ("Digitação", CaptionAnimation.TYPEWRITER),
)
GLOWS = (
    ("Sem brilho", None), ("Ciano", "#00E5FF"), ("Rosa", "#FF4FA3"), ("Verde", "#00E676"),
    ("Roxo", "#B14CFF"), ("Dourado", "#F2A81D"),
)  # fmt: skip
WITHOUT_FORCE = (
    CaptionAnimation.NONE, CaptionAnimation.WORD_BY_WORD, CaptionAnimation.TYPEWRITER,
)  # fmt: skip
AUTOMATIC = -1  # sombra: a que o fundo escolhido já tem
BOX_GLOW = "O brilho não aparece com a caixa escura"


class ValueSlider(QWidget):
    """Controle deslizante com o valor escrito ao lado."""

    changed = Signal()

    def __init__(self, limits: tuple[int, int], text: Callable[[int], str]) -> None:
        super().__init__()
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(*limits)
        self._label = QLabel()
        self._label.setMinimumWidth(76)
        self._text = text
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.slider, 1)
        row.addWidget(self._label)
        self.slider.valueChanged.connect(self._on_value)
        self._label.setText(text(self.slider.value()))

    def value(self) -> int:
        return self.slider.value()

    def set_value(self, value: int) -> None:
        self.slider.setValue(value)

    def _on_value(self, value: int) -> None:
        self._label.setText(self._text(value))
        self.changed.emit()


def _percent(value: int) -> str:
    return f"{value}%"


def _height(value: int) -> str:
    return "no lugar" if value == 0 else f"{abs(value)}% {'abaixo' if value > 0 else 'acima'}"


class MotionFields(QWidget):
    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.animation_combo = QComboBox()
        for text, value in ANIMATIONS:
            self.animation_combo.addItem(text, value)
        self.speed = ValueSlider(CAPTION_SPEED_RANGE, _percent)
        self.force = ValueSlider(PERCENT_RANGE, _percent)
        self.scale = ValueSlider(SCALE_RANGE, _percent)
        self.offset = ValueSlider(OFFSET_RANGE, _height)
        self.spacing = ValueSlider(SPACING_RANGE, _percent)
        self.shadow = ValueSlider(
            (AUTOMATIC, PERCENT_RANGE[1]), lambda v: "automática" if v < 0 else f"{v}%"
        )
        self.glow_combo = QComboBox()
        for text, value in GLOWS:
            self.glow_combo.addItem(text, value)
        form = QFormLayout(self)
        form.setContentsMargins(0, 0, 0, 0)
        for title, control in (
            ("Animação", self.animation_combo), ("Velocidade", self.speed),
            ("Intensidade", self.force), ("Ajuste do tamanho", self.scale),
            ("Altura", self.offset), ("Espaço entre letras", self.spacing),
            ("Brilho (neon)", self.glow_combo), ("Sombra", self.shadow),
        ):  # fmt: skip
            form.addRow(title, control)
        for slider in self._sliders():
            slider.changed.connect(self.changed)
        for combo in (self.animation_combo, self.glow_combo):
            combo.currentIndexChanged.connect(lambda _i: self.changed.emit())

    def _sliders(self) -> tuple[ValueSlider, ...]:
        return self.speed, self.force, self.scale, self.offset, self.spacing, self.shadow

    def show_style(self, style: CaptionStyle) -> None:
        self.animation_combo.setCurrentIndex([v for _t, v in ANIMATIONS].index(style.animation))
        self.speed.set_value(style.animation_speed)
        self.force.set_value(style.animation_intensity)
        self.scale.set_value(style.scale)
        self.offset.set_value(style.offset_y)
        self.spacing.set_value(style.spacing)
        self.shadow.set_value(AUTOMATIC if style.shadow is None else style.shadow)
        index = self.glow_combo.findData(style.glow)
        if index < 0:  # cor que não está na lista (ex.: de outro projeto)
            self.glow_combo.addItem(f"Outra ({style.glow})", style.glow)
            index = self.glow_combo.count() - 1
        self.glow_combo.setCurrentIndex(index)

    def filled(self, style: CaptionStyle) -> CaptionStyle:
        shadow = self.shadow.value()
        return replace(
            style,
            animation=CaptionAnimation(self.animation_combo.currentData()),
            animation_speed=self.speed.value(),
            animation_intensity=self.force.value(),
            scale=self.scale.value(),
            offset_y=self.offset.value(),
            spacing=self.spacing.value(),
            shadow=None if shadow == AUTOMATIC else shadow,
            glow=self.glow_combo.currentData(),
        )

    def sync(self, style: CaptionStyle) -> None:
        """Só ficam ligados os controles que mudam alguma coisa."""
        self.speed.setEnabled(style.animation is not CaptionAnimation.NONE)
        self.force.setEnabled(style.animation not in WITHOUT_FORCE)
        boxed = style.background is CaptionBackground.BOX
        self.glow_combo.setEnabled(not boxed)
        self.glow_combo.setToolTip(BOX_GLOW if boxed else "")
