"""Janela "Estilo das legendas": modelos prontos que preenchem os campos, e os campos
(fonte, tamanho, posição, cores, fundo, maiúsculas, animação e ajustes finos), com uma
amostra animada ao lado. Só monta um ``CaptionStyle``."""

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.domain.captions import (
    CAPTION_FONTS,
    DEFAULT_CAPTION_STYLE,
    CaptionAnimation,
    CaptionBackground,
    CaptionPosition,
    CaptionSize,
    CaptionStyle,
)
from app.ui.captions.samples import CaptionSamples, SampleView
from app.ui.captions.style_motion import MotionFields
from app.ui.style import MUTED_STYLE

PRESETS: tuple[tuple[str, CaptionStyle], ...] = (
    ("Padrão do AceClip", DEFAULT_CAPTION_STYLE),
    ("Amarelo com contorno", CaptionStyle(
        "Impact", CaptionSize.LARGE, text_color="#FFE600", highlight="#FFFFFF", uppercase=True)),
    ("Caixa escura", CaptionStyle(
        "Arial Black", background=CaptionBackground.BOX, highlight="#F2A81D")),
    ("Discreta", CaptionStyle(
        "Bahnschrift", CaptionSize.SMALL, highlight=None, background=CaptionBackground.NONE)),
    ("Grande no meio", CaptionStyle(
        "Anton", CaptionSize.LARGE, CaptionPosition.MIDDLE, highlight="#00E676",
        uppercase=True)),
    ("Palavra por palavra", CaptionStyle(
        "Arial Black", highlight="#FFE600", animation=CaptionAnimation.WORD_BY_WORD)),
    ("Batida", CaptionStyle(
        "Anton", CaptionSize.LARGE, highlight="#FFE600", uppercase=True,
        animation=CaptionAnimation.BEAT, animation_intensity=70)),
    ("Salto", CaptionStyle(
        "Anton", CaptionSize.LARGE, highlight="#00E676", animation=CaptionAnimation.BOUNCE)),
    ("Neon", CaptionStyle(
        "Bahnschrift", highlight="#FF4FA3", background=CaptionBackground.NONE,
        animation=CaptionAnimation.ZOOM, glow="#00E5FF")),
    ("Máquina de escrever", CaptionStyle(
        "Bahnschrift", highlight=None, background=CaptionBackground.BOX,
        animation=CaptionAnimation.TYPEWRITER)),
    ("Mínima", CaptionStyle(
        "Bahnschrift", CaptionSize.SMALL, highlight=None, background=CaptionBackground.NONE,
        scale=90, spacing=5, shadow=30)),
)  # fmt: skip
CUSTOM = "Personalizado"
TEXT_COLORS = (
    ("Branco", "#FFFFFF"), ("Amarelo", "#FFE600"), ("Verde-limão", "#C6FF00"),
    ("Ciano", "#00E5FF"), ("Rosa", "#FF4FA3"),
)  # fmt: skip
HIGHLIGHTS = (
    ("Dourado (AceClip)", "#F2A81D"), ("Amarelo", "#FFE600"), ("Verde", "#00E676"),
    ("Ciano", "#00E5FF"), ("Vermelho", "#FF3D3D"), ("Rosa", "#FF4FA3"),
    ("Branco", "#FFFFFF"),
    ("Sem destaque", None),
)  # fmt: skip
SIZES = (("Pequeno", CaptionSize.SMALL), ("Médio", CaptionSize.MEDIUM),
         ("Grande", CaptionSize.LARGE))  # fmt: skip
POSITIONS = (("Embaixo", CaptionPosition.BOTTOM), ("No meio", CaptionPosition.MIDDLE),
             ("Em cima", CaptionPosition.TOP))  # fmt: skip
BACKGROUNDS = (("Contorno preto", CaptionBackground.OUTLINE),
               ("Caixa escura", CaptionBackground.BOX),
               ("Só uma sombra", CaptionBackground.NONE))  # fmt: skip
FONT_NOTE = (
    "Anton vem com o AceClip. Impact, Arial Black, Segoe UI Black e Bahnschrift são fontes "
    "do Windows. As suas entram pela Biblioteca (Fontes). Tocando, enquanto um trecho "
    "ainda está sendo preparado, a faixa abaixo do vídeo mostra só o texto, sem o estilo."
)


def _combo(choices) -> QComboBox:
    combo = QComboBox()
    for text, value in choices:
        combo.addItem(text, value)
    return combo


class FieldsArea(QScrollArea):
    """Mostra os controles inteiros quando cabem; numa tela baixa eles rolam, e os botões da
    janela continuam à vista."""

    def __init__(self, fields: QWidget) -> None:
        super().__init__()
        self.setWidget(fields)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

    def fit(self) -> None:
        self.setMinimumWidth(
            self.widget().minimumSizeHint().width() + self.verticalScrollBar().sizeHint().width()
        )

    def sizeHint(self) -> QSize:
        width = max(self.minimumWidth(), 320)
        fields, edge = self.widget(), 2 * self.frameWidth()
        height = max(fields.sizeHint().height(), fields.heightForWidth(width - edge))
        return QSize(width, height + edge)


class CaptionStyleDialog(QDialog):
    style_changed = Signal(object)  # CaptionStyle, a cada mudança nos campos

    def __init__(
        self,
        current: CaptionStyle,
        parent: QWidget | None = None,
        user_fonts: list[tuple[str, Path]] = (),
        with_sample: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Estilo das legendas")
        if not with_sample:  # com a amostra, quem manda é o tamanho dela
            self.setMinimumWidth(420)
        self._current = current
        self.preset_combo = QComboBox()
        for text, _style in PRESETS:
            self.preset_combo.addItem(text)
        self.preset_combo.addItem(CUSTOM)
        self.font_combo = _combo(
            [(font, font_key(font, None)) for font in CAPTION_FONTS]
            + [(font_label(family, path), font_key(family, path)) for family, path in user_fonts]
        )
        self.size_combo = _combo(SIZES)
        self.position_combo = _combo(POSITIONS)
        self.color_combo = _combo(TEXT_COLORS)
        self.highlight_combo = _combo(HIGHLIGHTS)
        self.emphasis_combo = _combo([c for c in HIGHLIGHTS if c[1] is not None])
        self.emphasis_combo.setToolTip(
            "Cor das palavras que você marcar na aba Legendas ou em Sugestões…"
        )
        self.background_combo = _combo(BACKGROUNDS)
        self.uppercase_check = QCheckBox("Tudo em maiúsculas")
        note = QLabel(FONT_NOTE)
        note.setStyleSheet(MUTED_STYLE)
        note.setWordWrap(True)
        self.motion = MotionFields()
        self.sample = SampleView() if with_sample else None
        outer = QVBoxLayout(self)
        columns = QHBoxLayout()
        columns.setSpacing(16)
        outer.addLayout(columns)
        fields = QWidget()
        form = QFormLayout(fields)
        form.setContentsMargins(0, 0, 0, 0)
        self.fields_area = FieldsArea(fields)
        columns.addWidget(self.fields_area)
        if self.sample is not None:
            columns.addWidget(self.sample)
        form.addRow("Modelo pronto", self.preset_combo)
        for title, control in (
            ("Fonte", self.font_combo), ("Tamanho", self.size_combo),
            ("Posição", self.position_combo), ("Cor do texto", self.color_combo),
            ("Palavra falada", self.highlight_combo),
            ("Palavras marcadas", self.emphasis_combo), ("Fundo", self.background_combo),
        ):  # fmt: skip
            form.addRow(title, control)
        form.addRow(self.uppercase_check)
        form.addRow(self.motion)
        form.addRow(note)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.apply_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.apply_button.setText("Aplicar")
        self.apply_button.setObjectName("primary")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)

        self.fields_area.fit()
        self._filling = False
        self.show_style(current)
        self.preset_combo.currentIndexChanged.connect(self._on_preset)
        for combo in self._field_combos():
            combo.currentIndexChanged.connect(lambda _i: self._on_field())
        self.uppercase_check.toggled.connect(lambda _c: self._on_field())
        self.motion.changed.connect(self._on_field)

    def _field_combos(self) -> tuple[QComboBox, ...]:
        return (
            self.font_combo, self.size_combo, self.position_combo, self.color_combo,
            self.highlight_combo, self.emphasis_combo, self.background_combo,
        )  # fmt: skip

    def show_style(self, style: CaptionStyle) -> None:
        self._filling = True
        self._shown = style
        key = font_key(style.font, style.font_path)
        select_data(self.font_combo, key, lambda _k: f"{style.font} (arquivo)")
        select_data(self.size_combo, style.size)
        select_data(self.position_combo, style.position)
        select_data(self.color_combo, style.text_color, lambda v: f"Outra ({v})")
        select_data(self.highlight_combo, style.highlight, lambda v: f"Outra ({v})")
        select_data(self.emphasis_combo, style.emphasis, lambda v: f"Outra ({v})")
        select_data(self.background_combo, style.background)
        self.uppercase_check.setChecked(style.uppercase)
        self.motion.show_style(style)
        self._filling = False
        self._sync_preset()

    def style(self) -> CaptionStyle:
        family, path = font_choice(self.font_combo.currentData())
        base = replace(
            self._shown,
            font=family,
            size=CaptionSize(self.size_combo.currentData()),
            position=CaptionPosition(self.position_combo.currentData()),
            text_color=self.color_combo.currentData(),
            highlight=self.highlight_combo.currentData(),
            emphasis=self.emphasis_combo.currentData(),
            background=CaptionBackground(self.background_combo.currentData()),
            uppercase=self.uppercase_check.isChecked(),
            font_path=path,
        )
        return self.motion.filled(base)

    def _on_preset(self, index: int) -> None:
        if not self._filling and index < len(PRESETS):
            self.show_style(PRESETS[index][1])

    def _on_field(self) -> None:
        if not self._filling:
            self._sync_preset()

    def _sync_preset(self) -> None:
        chosen = self.style()
        index = next((i for i, (_t, s) in enumerate(PRESETS) if s == chosen), len(PRESETS))
        self._filling = True
        self.preset_combo.setCurrentIndex(index)
        self._filling = False
        self.apply_button.setEnabled(chosen != self._current)
        self.motion.sync(chosen)
        self.style_changed.emit(chosen)


def font_label(family: str, path: Path | None) -> str:
    return family if path is None else f"{family} (biblioteca)"


def font_key(family: str, path: Path | None) -> str:
    """Chave de texto da fonte na lista (o Qt não acha uma tupla com ``Path`` por
    ``findData``, e a fonte aparecia repetida)."""
    return f"{family}\n{'' if path is None else path}"


def font_choice(key: str) -> tuple[str, Path | None]:
    family, _, path = key.partition("\n")
    return family, Path(path) if path else None


def select_data(combo: QComboBox, value, other: Callable | None = None) -> None:
    index = combo.findData(value)
    if index < 0 and other is not None:  # cor que não está na lista (ex.: de outro projeto)
        combo.addItem(other(value), value)
        index = combo.count() - 1
    combo.setCurrentIndex(max(0, index))


def ask_caption_style_with_dialog(
    current: CaptionStyle,
    parent: QWidget,
    user_fonts: list[tuple[str, Path]] = (),
    samples: CaptionSamples | None = None,
) -> CaptionStyle | None:
    dialog = CaptionStyleDialog(current, parent, user_fonts, samples is not None)
    if samples is not None:
        samples.begin(dialog.sample, current)
        dialog.style_changed.connect(samples.request)
    try:
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        return dialog.style() if accepted else None
    finally:
        if samples is not None:
            samples.end()
        dialog.deleteLater()
