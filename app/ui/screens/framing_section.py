"""Seção "Enquadramento" do inspetor: zoom e ponto de foco do clipe de vídeo, com keyframes.

Só mostra valores e emite pedidos; quem aplica é o comando (``SetFraming``/``SetAnimation``).
Arrastando um controle só o número muda; o pedido sai ao soltar (um desfazer só).
"""

from fractions import Fraction

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QWidget,
)

from app.domain.project import AceClipProject
from app.domain.timeline import (
    CENTER_FOCUS,
    FIT_ZOOM,
    FOCUS_RANGE,
    ZOOM_RANGE,
    AnimatedValue,
    Clip,
    TrackKind,
    cover_zoom,
)
from app.ui.style import MUTED_STYLE

NAMES = ("zoom", "focus_x", "focus_y")
TITLES = ("Zoom", "Foco horizontal", "Foco vertical")
NEUTRAL = (FIT_ZOOM.base, CENTER_FOCUS.base, CENTER_FOCUS.base)
VALUE_WIDTH = 46
KEY_TIP = "Keyframe no cursor: marque para animar este ajuste"


def _describe(name: str, value: int) -> str:
    if name == "zoom":
        return f"{value}%"
    return f"{value / 10:.0f}%" if value % 10 == 0 else f"{value / 10:.1f}%".replace(".", ",")


class FramingSection(QWidget):
    framing_changed = Signal(str, int, int, int)  # clip_id, zoom, foco x, foco y (fixos)
    blur_changed = Signal(str, bool)  # clip_id, fundo borrado
    animation_changed = Signal(str, str, object)  # clip_id, propriedade, AnimatedValue

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._clip_id: str | None = None
        self._values = NEUTRAL
        self._animated: dict[str, AnimatedValue] = {}
        self._key_time: Fraction | None = None
        self._cover = FIT_ZOOM.base
        form = QFormLayout(self)
        form.setContentsMargins(0, 0, 0, 0)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        self.sliders: dict[str, QSlider] = {}
        self.value_labels: dict[str, QLabel] = {}
        self.key_buttons: dict[str, QPushButton] = {}
        for name, title in zip(NAMES, TITLES, strict=True):
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setRange(*(ZOOM_RANGE if name == "zoom" else FOCUS_RANGE))
            slider.setPageStep(10 if name == "zoom" else 50)
            label = QLabel()
            label.setFixedWidth(VALUE_WIDTH)
            key = QPushButton("◆")
            key.setCheckable(True)
            key.setFixedSize(32, 26)
            key.setStyleSheet("padding: 0px;")
            key.setToolTip(KEY_TIP)
            key.clicked.connect(lambda checked, n=name: self._toggle_key(n, checked))
            line = QHBoxLayout()
            line.setContentsMargins(0, 0, 0, 0)
            line.addWidget(slider, 1)
            line.addWidget(label)
            line.addWidget(key)
            holder = QWidget()
            holder.setLayout(line)
            caption = QLabel(title)
            caption.setStyleSheet(MUTED_STYLE)
            form.addRow(caption, holder)
            slider.valueChanged.connect(lambda _v: self._on_moved())
            slider.sliderReleased.connect(self._commit)
            self.sliders[name], self.value_labels[name], self.key_buttons[name] = (
                slider,
                label,
                key,
            )
        self.blur_box = QCheckBox("Fundo borrado")
        self.blur_box.setToolTip(
            "Onde a imagem não cobre a tela, mostra ela mesma borrada em vez de bordas pretas"
        )
        self.blur_box.clicked.connect(self._on_blur)
        form.addRow(self.blur_box)
        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        self.fill_button = QPushButton("Preencher a tela")
        self.fill_button.setToolTip("Zoom para a imagem cobrir a tela, sem bordas pretas")
        self.fill_button.clicked.connect(self._fill)
        self.reset_button = QPushButton("Redefinir")
        self.reset_button.setToolTip("Imagem inteira, centralizada (sem zoom nem keyframes)")
        self.reset_button.clicked.connect(self._reset)
        buttons.addWidget(self.fill_button)
        buttons.addWidget(self.reset_button)
        holder = QWidget()
        holder.setLayout(buttons)
        form.addRow(holder)
        self.hint = QLabel(
            "Foco: o ponto da imagem que fica no centro da tela. "
            "Durante o play, aparece assim que o trecho fica preparado."
        )
        self.hint.setStyleSheet(MUTED_STYLE)
        self.hint.setWordWrap(True)
        form.addRow(self.hint)

    @property
    def controls(self) -> tuple[QWidget, ...]:
        return tuple(self.sliders.values())

    def show_clip(self, project: AceClipProject, clip: Clip, playhead: int) -> None:
        """Mostra o clipe (só vídeo) no cursor ``playhead``; preencher não gera pedidos."""
        self._clip_id = None
        self.setVisible(clip.kind is TrackKind.VIDEO)
        if clip.kind is not TrackKind.VIDEO:
            return
        source = project.media_by_id[clip.media_id].info.video
        resolution = project.resolution
        self._cover = (
            cover_zoom(*source.display_size, resolution.width, resolution.height)
            if source is not None and clip.stack is None  # empilhado já cobre a tela
            else FIT_ZOOM.base
        )
        locked = project.timeline.find(clip.clip_id)[0].locked
        inside = clip.start <= playhead < clip.end
        self._key_time = (
            clip.source_in + clip.source_seconds(playhead - clip.start, project.frame_rate)
            if inside
            else None
        )
        self._animated = dict(zip(NAMES, (clip.zoom, clip.focus_x, clip.focus_y), strict=True))
        for name, value in self._animated.items():
            slider = self.sliders[name]
            shown = value.base
            if value.animated and self._key_time is not None:
                shown = round(value.value_at(self._key_time))
            slider.setValue(shown)
            # animado e fora do clipe: não há instante para editar
            slider.setEnabled(not locked and (inside or not value.animated))
            key = self.key_buttons[name]
            key.setChecked(
                self._key_time is not None and value.keyframe_at(self._key_time) is not None
            )
            key.setEnabled(inside and not locked)
        self.blur_box.setChecked(clip.blur_background)
        self.blur_box.setEnabled(not locked and clip.stack is None)  # empilhado cobre a tela
        self.fill_button.setEnabled(not locked and (inside or not clip.zoom.animated))
        self.reset_button.setEnabled(not locked)
        self._values = self._current()
        self._show_numbers()
        self._clip_id = clip.clip_id

    def _current(self) -> tuple[int, int, int]:
        return tuple(self.sliders[name].value() for name in NAMES)

    def _show_numbers(self) -> None:
        for name in NAMES:
            self.value_labels[name].setText(_describe(name, self.sliders[name].value()))

    def _on_moved(self) -> None:
        self._show_numbers()
        if not any(slider.isSliderDown() for slider in self.sliders.values()):
            self._commit()

    def _commit(self) -> None:
        values = self._current()
        if self._clip_id is None or values == self._values:
            return
        old, self._values = self._values, values
        if not any(value.animated for value in self._animated.values()):
            self.framing_changed.emit(self._clip_id, *values)
            return
        # Com animação, cada ajuste mexido vira keyframe no cursor (animado) ou fixo (não).
        for name, before, after in zip(NAMES, old, values, strict=True):
            if before != after:
                self.animation_changed.emit(self._clip_id, name, self._edited(name, after))

    def _edited(self, name: str, value: int) -> AnimatedValue:
        current = self._animated[name]
        if current.animated and self._key_time is not None:
            return current.with_keyframe(self._key_time, value)
        return AnimatedValue(value)

    def _on_blur(self, checked: bool) -> None:
        if self._clip_id is not None:
            self.blur_changed.emit(self._clip_id, checked)

    def _fill(self) -> None:
        self.sliders["zoom"].setValue(self._cover)  # vale como mexer o controle

    def _reset(self) -> None:
        animated = any(value.animated for value in self._animated.values())
        if self._clip_id is not None and (self._values != NEUTRAL or animated):
            self._values = NEUTRAL
            self.framing_changed.emit(self._clip_id, *NEUTRAL)

    def _toggle_key(self, name: str, checked: bool) -> None:
        current = self._animated.get(name)
        if self._clip_id is None or current is None or self._key_time is None:
            return
        time = self._key_time
        if checked:
            value = current.with_keyframe(time, round(current.value_at(time)))
        else:
            value = current.without_keyframe(time)
        self.animation_changed.emit(self._clip_id, name, value)
