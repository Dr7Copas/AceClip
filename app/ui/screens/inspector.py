"""Painel da direita: dados do projeto, ou do clipe selecionado (volume e fades editáveis)."""

from fractions import Fraction
from pathlib import Path

from PySide6.QtCore import QEvent, QLocale, QObject, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.application.use_cases import ProjectDocument
from app.domain.frame_rate import FrameRate
from app.domain.project import AceClipProject
from app.domain.timeline import (
    COLOR_RANGE,
    NEUTRAL_COLOR,
    VOLUME_RANGE,
    AnimatedValue,
    Clip,
    Direction,
    TrackKind,
    Transition,
    TransitionKind,
)
from app.domain.timing import Rounding, frames_to_seconds, seconds_to_frames
from app.ui.formatting import (
    SPEED_CHOICES,
    format_clock,
    format_frame_rate,
    format_resolution,
    format_speed,
)
from app.ui.screens.framing_section import FramingSection
from app.ui.style import HEADING_STYLE, MUTED_STYLE

TRANSITION_CHOICES = (
    ("Nenhuma", None),
    ("Esmaecer", TransitionKind.FADE),
    ("Limpar", TransitionKind.WIPE),
    ("Deslizar", TransitionKind.SLIDE),
)
DIRECTION_CHOICES = (
    ("Para a esquerda", Direction.LEFT),
    ("Para a direita", Direction.RIGHT),
    ("Para cima", Direction.UP),
    ("Para baixo", Direction.DOWN),
)
DEFAULT_TRANSITION_SECONDS = 0.5
VALUE_WIDTH = 46  # cabe "200%", "vários" e "-100"
SCROLLBAR_GAP = 12  # para a barra de rolagem não cobrir os valores
EXPORT_HINT = "Exporte com o botão Exportar (MP4, pelo processador)."


class _WheelGuard(QObject):
    """A roda do mouse sobre um controle sem foco rola o painel em vez de mudar o clipe."""

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Wheel and not watched.hasFocus():
            event.ignore()  # sobe para a área de rolagem
            return True
        return False


def _value() -> QLabel:
    label = QLabel()
    label.setWordWrap(True)
    # Nomes e caminhos são texto do usuário: nunca interpretar como HTML.
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label


def _breakable_path(path: Path) -> str:
    """Caminho que pode quebrar linha depois das barras (não tem espaços para isso)."""
    return str(path).replace("\\", "\\\u200b").replace("/", "/\u200b")


def _page(title: QLabel, rows: list[tuple[str, QLabel]]) -> QWidget:
    page = QWidget()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(0, 0, 0, 0)
    title.setStyleSheet(HEADING_STYLE)
    layout.addWidget(title)
    form = QFormLayout()
    form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
    for text, value in rows:
        name = QLabel(text)
        name.setStyleSheet(MUTED_STYLE)
        form.addRow(name, value)
    layout.addLayout(form)
    layout.addStretch()
    return page


class Inspector(QWidget):
    volume_changed = Signal(str, int)  # clip_id, %
    fades_changed = Signal(str, int, int)  # clip_id, entrada, saída (quadros)
    speed_changed = Signal(str, object)  # clip_id, Fraction
    transition_changed = Signal(str, object)  # clip_id, Transition | None
    animation_changed = Signal(str, str, object)  # clip_id, propriedade, AnimatedValue
    color_changed = Signal(str, int, int, int)  # clip_id, brilho, contraste, saturação
    framing_changed = Signal(str, int, int, int)  # clip_id, zoom, foco x, foco y

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("panel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)

        self.name_label = _value()
        self.frame_rate_label = _value()
        self.resolution_label = _value()
        self.path_label = _value()
        self.state_label = _value()
        self.project_page = _page(
            self.name_label,
            [
                ("Taxa de quadros", self.frame_rate_label),
                ("Resolução", self.resolution_label),
                ("Arquivo", self.path_label),
                ("Estado", self.state_label),
            ],
        )

        self.clip_name_label = _value()
        self.clip_kind_label = _value()
        self.clip_start_label = _value()
        self.clip_duration_label = _value()
        self.clip_source_label = _value()
        self.clip_page = _page(
            self.clip_name_label,
            [
                ("Tipo", self.clip_kind_label),
                ("Começa em", self.clip_start_label),
                ("Duração", self.clip_duration_label),
                ("Trecho do original", self.clip_source_label),
            ],
        )
        self._build_controls(self.clip_page.layout())

        for page in (self.project_page, self.clip_page):
            page.layout().setContentsMargins(0, 0, SCROLLBAR_GAP, 0)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.project_page)
        self.stack.addWidget(self.clip_page)
        # A pilha mede todas as páginas, inclusive a oculta: sem isto, um texto largo numa
        # página escondida alargava o painel além da área visível e cortava os controles.
        self.stack.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        # Rolagem: numa janela baixa os campos mantêm a altura em vez de encolher e cortar.
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroll.setWidget(self.stack)
        layout.addWidget(self.scroll, 1)

        self.note_label = _value()
        self.note_label.setStyleSheet(MUTED_STYLE)
        layout.addWidget(self.note_label)
        self.set_export_unavailable(None)

    # --- controles do clipe ---
    def _build_controls(self, layout: QVBoxLayout) -> None:
        self._clip_id: str | None = None
        self._rate: FrameRate | None = None
        self._fades = (0, 0)
        self._volume = 100
        self._speed = Fraction(1)
        self._color = (0, 0, 0)
        self._transition: Transition | None = None
        self._shown: tuple[AceClipProject, Clip] | None = None
        self._playhead = 0
        self._key_time: Fraction | None = None  # instante da origem no cursor (None: fora)
        self._animated: dict[str, AnimatedValue] = {}
        self.key_buttons: dict[str, QPushButton] = {}
        box = QWidget()
        form = QFormLayout(box)
        form.setContentsMargins(0, 8, 0, 0)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)

        speed_title = QLabel("Velocidade")
        speed_title.setStyleSheet(MUTED_STYLE)
        self.speed_combo = QComboBox()
        self.speed_combo.currentIndexChanged.connect(lambda _i: self._commit_speed())
        form.addRow(speed_title, self.speed_combo)

        self.volume_title = QLabel("Volume")
        self.volume_title.setStyleSheet(MUTED_STYLE)
        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setRange(*VOLUME_RANGE)
        self.volume_slider.setPageStep(10)
        self.volume_value = QLabel()
        self.volume_value.setFixedWidth(VALUE_WIDTH)
        row = QHBoxLayout()
        row.addWidget(self.volume_slider, 1)
        row.addWidget(self.volume_value)
        row.addWidget(self._key_button("volume"))
        self.volume_row = QWidget()
        self.volume_row.setLayout(row)
        row.setContentsMargins(0, 0, 0, 0)
        form.addRow(self.volume_title, self.volume_row)

        self.fade_in_spin = QDoubleSpinBox()
        self.fade_out_spin = QDoubleSpinBox()
        for title, spin in (
            ("Fade de entrada", self.fade_in_spin),
            ("Fade de saída", self.fade_out_spin),
        ):
            spin.setDecimals(2)
            spin.setSingleStep(0.1)
            spin.setSuffix(" s")
            spin.setKeyboardTracking(False)
            spin.setLocale(QLocale(QLocale.Language.Portuguese, QLocale.Country.Brazil))
            label = QLabel(title)
            label.setStyleSheet(MUTED_STYLE)
            form.addRow(label, spin)
        self.color_box = QWidget()
        color = QFormLayout(self.color_box)
        color.setContentsMargins(0, 0, 0, 0)
        color.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        self.color_sliders: list[QSlider] = []
        self.color_values: list[QLabel] = []
        for name, title in (
            ("brightness", "Brilho"),
            ("contrast", "Contraste"),
            ("saturation", "Saturação"),
        ):
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setRange(*COLOR_RANGE)
            value = QLabel()
            value.setFixedWidth(VALUE_WIDTH)
            line = QHBoxLayout()
            line.setContentsMargins(0, 0, 0, 0)
            line.addWidget(slider, 1)
            line.addWidget(value)
            line.addWidget(self._key_button(name))
            holder = QWidget()
            holder.setLayout(line)
            name = QLabel(title)
            name.setStyleSheet(MUTED_STYLE)
            color.addRow(name, holder)
            slider.valueChanged.connect(lambda _v: self._on_color_moved())
            slider.sliderReleased.connect(self._commit_color)
            self.color_sliders.append(slider)
            self.color_values.append(value)
        self.reset_color_button = QPushButton("Redefinir cor")
        self.reset_color_button.clicked.connect(self._reset_color)
        color.addRow(self.reset_color_button)
        form.addRow(self.color_box)
        self.framing = FramingSection()
        self.framing.framing_changed.connect(self.framing_changed)
        self.framing.animation_changed.connect(self.animation_changed)
        form.addRow(self.framing)

        self.transition_box = QWidget()
        transition = QFormLayout(self.transition_box)
        transition.setContentsMargins(0, 0, 0, 0)
        transition.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        self.transition_kind = QComboBox()
        for text, kind in TRANSITION_CHOICES:
            self.transition_kind.addItem(text, kind)
        self.transition_direction = QComboBox()
        for text, direction in DIRECTION_CHOICES:
            self.transition_direction.addItem(text, direction)
        self.transition_length = QDoubleSpinBox()
        self.transition_length.setRange(0.1, 10.0)
        self.transition_length.setSingleStep(0.1)
        self.transition_length.setSuffix(" s")
        self.transition_length.setKeyboardTracking(False)
        self.transition_length.setLocale(
            QLocale(QLocale.Language.Portuguese, QLocale.Country.Brazil)
        )
        self.transition_length.setValue(DEFAULT_TRANSITION_SECONDS)
        for title, control in (
            ("Transição para o próximo", self.transition_kind),
            ("Direção", self.transition_direction),
            ("Duração", self.transition_length),
        ):
            name = QLabel(title)
            name.setStyleSheet(MUTED_STYLE)
            transition.addRow(name, control)
        self.transition_hint = QLabel()
        self.transition_hint.setStyleSheet(MUTED_STYLE)
        self.transition_hint.setWordWrap(True)
        transition.addRow(self.transition_hint)
        self.transition_kind.currentIndexChanged.connect(lambda _i: self._commit_transition())
        self.transition_direction.currentIndexChanged.connect(lambda _i: self._commit_transition())
        self.transition_length.valueChanged.connect(lambda _v: self._commit_transition())
        form.addRow(self.transition_box)

        self.locked_label = QLabel("Trilha travada: destrave para editar.")
        self.locked_label.setStyleSheet(MUTED_STYLE)
        self.locked_label.setWordWrap(True)
        form.addRow(self.locked_label)
        layout.insertWidget(layout.count() - 1, box)

        self._wheel_guard = _WheelGuard(self)
        for control in (
            self.speed_combo,
            self.volume_slider,
            self.fade_in_spin,
            self.fade_out_spin,
            *self.color_sliders,
            *self.framing.controls,
            self.transition_kind,
            self.transition_direction,
            self.transition_length,
        ):
            control.setFocusPolicy(Qt.FocusPolicy.StrongFocus)  # a roda não dá foco
            control.installEventFilter(self._wheel_guard)

        # Arrastando o controle só o número muda; o comando sai ao soltar (um desfazer só).
        self.volume_slider.valueChanged.connect(self._on_volume_moved)
        self.volume_slider.sliderReleased.connect(self._commit_volume)
        self.fade_in_spin.valueChanged.connect(lambda _v: self._commit_fades())
        self.fade_out_spin.valueChanged.connect(lambda _v: self._commit_fades())

    # --- keyframes ---
    def _key_button(self, name: str) -> QPushButton:
        button = QPushButton("◆")
        button.setCheckable(True)
        button.setFixedSize(32, 26)
        button.setStyleSheet("padding: 0px;")  # o padding do tema cortava o símbolo
        button.setToolTip("Keyframe no cursor: marque para animar este ajuste")
        button.clicked.connect(lambda checked, n=name: self._toggle_key(n, checked))
        self.key_buttons[name] = button
        return button

    def set_playhead(self, frame: int) -> None:
        """Cursor da timeline: os keyframes e valores animados acompanham."""
        self._playhead = frame
        if self._shown is not None and self.stack.currentWidget() is self.clip_page:
            project, clip = self._shown
            clip_id, self._clip_id = self._clip_id, None
            self._show_keys(project, clip)
            self._clip_id = clip_id
            self.framing.show_clip(project, clip, frame)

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

    def _keyed_value(self, name: str, value: int) -> AnimatedValue | None:
        """Novo valor para um ajuste animado editado no cursor (None se não animado)."""
        current = self._animated.get(name)
        if current is None or not current.animated or self._key_time is None:
            return None
        return current.with_keyframe(self._key_time, value)

    def _show_keys(self, project: AceClipProject, clip: Clip) -> None:
        """Estado dos botões ◆ e dos controles animados no cursor atual."""
        group = project.timeline.group(clip.clip_id)
        targets = (clip,) if clip.kind is TrackKind.AUDIO else group
        audio_clips = [c for c in targets if c.kind is TrackKind.AUDIO]
        audio = audio_clips[0] if audio_clips else None
        video = next((c for c in group if c.kind is TrackKind.VIDEO), None)
        # Com o vídeo selecionado, jogo e microfone com volumes diferentes não podem
        # receber a mesma curva: cada faixa se anima selecionando o seu clipe de áudio.
        shared_volume = len({c.volume for c in audio_clips}) <= 1
        reference = clip
        inside = reference.start <= self._playhead < reference.end
        self._key_time = (
            reference.source_in
            + reference.source_seconds(self._playhead - reference.start, project.frame_rate)
            if inside
            else None
        )
        self._animated = {}
        if audio is not None:
            self._animated["volume"] = audio.volume
        if video is not None and clip.kind is TrackKind.VIDEO:
            self._animated.update(
                brightness=video.brightness,
                contrast=video.contrast,
                saturation=video.saturation,
            )

        def locked(name: str) -> bool:
            # trava da trilha do próprio ajuste (áudio para volume, vídeo para cor)
            owners = audio_clips if name == "volume" else [video]
            return any(project.timeline.find(c.clip_id)[0].locked for c in owners if c)

        for name, button in self.key_buttons.items():
            value = self._animated.get(name)
            button.setVisible(value is not None)
            if value is None:
                continue
            on_key = self._key_time is not None and value.keyframe_at(self._key_time) is not None
            button.setChecked(on_key)
            usable = name != "volume" or shared_volume
            button.setEnabled(inside and not locked(name) and usable)
            button.setToolTip(
                "Keyframe no cursor: marque para animar este ajuste"
                if usable
                else "As faixas têm volumes diferentes: selecione o clipe de áudio "
                "para animar cada faixa"
            )
        sliders = {"volume": self.volume_slider}
        sliders.update(
            zip(("brightness", "contrast", "saturation"), self.color_sliders, strict=True)
        )
        for name, value in self._animated.items():
            if not value.animated:
                continue
            slider = sliders[name]
            usable = name != "volume" or shared_volume
            slider.setEnabled(inside and not locked(name) and usable)
            if self._key_time is not None:
                slider.setValue(round(value.value_at(self._key_time)))
        if "volume" in self._animated and self._animated["volume"].animated:
            self._volume = self.volume_slider.value()
            self.volume_value.setText(f"{self._volume}%")
        if video is not None and clip.kind is TrackKind.VIDEO:
            self._color = tuple(slider.value() for slider in self.color_sliders)
            self._on_color_moved()

    def _chosen_transition(self) -> Transition | None:
        data = self.transition_kind.currentData()
        if data is None:
            return None
        kind = TransitionKind(data)  # o combo do Qt devolve o valor como texto simples
        frames = seconds_to_frames(
            Fraction(round(self.transition_length.value() * 100), 100),
            self._rate,
            Rounding.NEAREST,
        )
        # no esmaecer a direção não existe: não conta como mudança
        direction = (
            Direction.LEFT
            if kind is TransitionKind.FADE
            else Direction(self.transition_direction.currentData())
        )
        return Transition(kind, max(1, frames), direction)

    def _commit_transition(self) -> None:
        if self._clip_id is None or self._rate is None:
            return
        chosen = self._chosen_transition()
        self.transition_direction.setEnabled(
            chosen is not None and chosen.kind is not TransitionKind.FADE
        )
        if chosen != self._transition:
            self._transition = chosen
            self.transition_changed.emit(self._clip_id, chosen)

    def _show_transition(self, project: AceClipProject, clip: Clip) -> None:
        video = next(
            (c for c in project.timeline.group(clip.clip_id) if c.kind is TrackKind.VIDEO), None
        )
        self.transition_box.setVisible(video is not None)
        if video is None:
            return
        track = project.timeline.find(video.clip_id)[0]
        has_next = any(c.start == video.end for c in track.clips)
        current = video.transition_out
        self._transition = current
        kinds = [kind for _text, kind in TRANSITION_CHOICES]
        self.transition_kind.setCurrentIndex(kinds.index(current.kind if current else None))
        directions = [value for _text, value in DIRECTION_CHOICES]
        if current is not None:
            self.transition_direction.setCurrentIndex(directions.index(current.direction))
            seconds = frames_to_seconds(current.duration, project.frame_rate)
            self.transition_length.setValue(float(seconds))
        else:  # não herdar direção e duração do clipe mostrado antes
            self.transition_direction.setCurrentIndex(0)
            self.transition_length.setValue(DEFAULT_TRANSITION_SECONDS)
        enabled = has_next and not track.locked
        self.transition_kind.setEnabled(enabled)
        self.transition_length.setEnabled(enabled)
        self.transition_direction.setEnabled(
            enabled and current is not None and current.kind is not TransitionKind.FADE
        )
        self.transition_hint.setText(
            "" if has_next else "Encoste outro clipe depois deste para usar uma transição."
        )
        self.transition_hint.setVisible(not has_next)

    def refresh(self) -> None:
        """Volta os controles ao que o projeto tem (ex.: depois de um comando recusado)."""
        if self._shown is not None:
            self.show_clip(*self._shown)

    def _on_color_moved(self) -> None:
        for slider, value in zip(self.color_sliders, self.color_values, strict=True):
            value.setText(f"{slider.value():+d}" if slider.value() else "0")
        if not any(slider.isSliderDown() for slider in self.color_sliders):
            self._commit_color()

    def _commit_color(self) -> None:
        values = tuple(slider.value() for slider in self.color_sliders)
        if self._clip_id is None or values == self._color:
            return
        names = ("brightness", "contrast", "saturation")
        if not any(self._animated.get(name, NEUTRAL_COLOR).animated for name in names):
            self._color = values
            self.color_changed.emit(self._clip_id, *values)
            return
        # Com animação, cada ajuste mexido vira keyframe (animado) ou valor fixo (não).
        for name, old, new in zip(names, self._color, values, strict=True):
            if old != new:
                keyed = self._keyed_value(name, new)
                self.animation_changed.emit(self._clip_id, name, keyed or AnimatedValue(new))
        self._color = values

    def _reset_color(self) -> None:
        animated = any(
            self._animated.get(name, NEUTRAL_COLOR).animated
            for name in ("brightness", "contrast", "saturation")
        )
        if self._clip_id is not None and (self._color != (0, 0, 0) or animated):
            self._color = (0, 0, 0)
            self.color_changed.emit(self._clip_id, 0, 0, 0)

    def _show_color(self, project: AceClipProject, clip: Clip) -> None:
        video = clip if clip.kind is TrackKind.VIDEO else None
        self.color_box.setVisible(video is not None)
        if video is None:
            return
        properties = (video.brightness, video.contrast, video.saturation)
        locked = project.timeline.find(video.clip_id)[0].locked
        self._color = tuple(p.base for p in properties)
        for slider, value in zip(self.color_sliders, self._color, strict=True):
            slider.setValue(value)
        self._on_color_moved()
        for widget in (*self.color_sliders, self.reset_color_button):
            widget.setEnabled(not locked)

    def _commit_speed(self) -> None:
        speed = self.speed_combo.currentData()
        if self._clip_id is not None and speed is not None and speed != self._speed:
            self._speed = speed
            self.speed_changed.emit(self._clip_id, speed)

    def _fill_speeds(self, current: Fraction) -> None:
        """As opções comuns, mais a atual se vier diferente de um arquivo."""
        choices = sorted({*SPEED_CHOICES, current})
        self.speed_combo.blockSignals(True)
        self.speed_combo.clear()
        for speed in choices:
            self.speed_combo.addItem(format_speed(speed), speed)
        self.speed_combo.setCurrentIndex(choices.index(current))
        self.speed_combo.blockSignals(False)
        self._speed = current

    def _on_volume_moved(self, value: int) -> None:
        self.volume_value.setText(f"{value}%")
        if not self.volume_slider.isSliderDown():
            self._commit_volume()

    def _commit_volume(self) -> None:
        value = self.volume_slider.value()
        if self._clip_id is not None and value != self._volume:
            self._volume = value
            keyed = self._keyed_value("volume", value)
            if keyed is not None:
                self.animation_changed.emit(self._clip_id, "volume", keyed)
            else:
                self.volume_changed.emit(self._clip_id, value)

    def _commit_fades(self) -> None:
        if self._clip_id is None or self._rate is None:
            return
        fades = tuple(
            seconds_to_frames(
                Fraction(round(spin.value() * 100), 100), self._rate, Rounding.NEAREST
            )
            for spin in (self.fade_in_spin, self.fade_out_spin)
        )
        if fades != self._fades:
            self._fades = fades
            self.fades_changed.emit(self._clip_id, *fades)

    def _show_controls(self, project: AceClipProject, clip: Clip) -> None:
        self._clip_id = None  # preencher não pode gerar comandos
        # Áudio selecionado: só ele. Vídeo: todo o som vinculado.
        targets = (clip,) if clip.kind is TrackKind.AUDIO else project.timeline.group(clip.clip_id)
        audio = [c for c in targets if c.kind is TrackKind.AUDIO]
        locked = any(project.timeline.find(c.clip_id)[0].locked for c in targets)
        rate = project.frame_rate
        self.volume_title.setVisible(bool(audio))
        self.volume_row.setVisible(bool(audio))
        if audio:
            values = {c.volume.base for c in audio}
            # -1: valores diferentes; qualquer movimento do controle iguala todos.
            self._volume = values.pop() if len(values) == 1 else -1
            self.volume_slider.setValue(audio[0].volume.base)
            self.volume_value.setText("vários" if self._volume < 0 else f"{self._volume}%")
            self.volume_slider.setEnabled(not locked)
        group_locked = any(
            project.timeline.find(c.clip_id)[0].locked for c in project.timeline.group(clip.clip_id)
        )
        self._fill_speeds(clip.speed)
        self.speed_combo.setEnabled(not group_locked)
        self._fades = (clip.fade_in, clip.fade_out)
        limit = float(frames_to_seconds(clip.duration, rate))
        for spin, frames in zip((self.fade_in_spin, self.fade_out_spin), self._fades, strict=True):
            spin.setMaximum(limit)
            spin.setValue(float(frames_to_seconds(frames, rate)))
            spin.setEnabled(not locked)
        self.locked_label.setVisible(locked)
        self._show_color(project, clip)
        self.framing.show_clip(project, clip, self._playhead)
        self._rate = rate
        self._show_transition(project, clip)
        self._show_keys(project, clip)
        self._rate, self._clip_id = rate, clip.clip_id

    def set_export_unavailable(self, reason: str | None) -> None:
        """Só diz como exportar quando dá para exportar; senão, mostra o motivo."""
        self.note_label.setText(reason or EXPORT_HINT)

    def show_document(self, document: ProjectDocument) -> None:
        project = document.project
        self.name_label.setText(document.display_name)
        self.frame_rate_label.setText(format_frame_rate(project.frame_rate))
        self.resolution_label.setText(format_resolution(project.resolution))
        self.path_label.setText(
            _breakable_path(document.path) if document.path else "Ainda não salvo"
        )
        self.state_label.setText(
            "Alterações não salvas" if document.has_unsaved_changes else "Salvo"
        )

    def show_clip(self, project: AceClipProject | None, clip: Clip | None) -> None:
        """Sem clipe selecionado, volta aos dados do projeto."""
        self._shown = None if project is None or clip is None else (project, clip)
        if project is None or clip is None:
            self._clip_id = None
            self.stack.setCurrentWidget(self.project_page)
            return
        source = project.media_by_id[clip.media_id]
        rate = project.frame_rate
        length = frames_to_seconds(clip.duration, rate)
        source_end = clip.source_in + clip.source_seconds(clip.duration, rate)
        self.clip_name_label.setText(source.display_name)
        self.clip_kind_label.setText("Vídeo" if clip.kind is TrackKind.VIDEO else "Áudio")
        self.clip_start_label.setText(format_clock(frames_to_seconds(clip.start, rate)))
        self.clip_duration_label.setText(format_clock(length))
        self.clip_source_label.setText(
            f"{format_clock(clip.source_in)} – {format_clock(source_end)}"
        )
        self._show_controls(project, clip)
        self.stack.setCurrentWidget(self.clip_page)
