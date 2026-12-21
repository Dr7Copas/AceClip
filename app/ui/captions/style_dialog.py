"""Janela "Estilo das legendas": modelos prontos que preenchem os campos, e os campos
(fonte, tamanho, posição, cores, fundo, maiúsculas). Só monta um ``CaptionStyle``."""

from collections.abc import Callable

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QWidget,
)

from app.domain.captions import (
    CAPTION_FONTS,
    DEFAULT_CAPTION_STYLE,
    CaptionBackground,
    CaptionPosition,
    CaptionSize,
    CaptionStyle,
)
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
)  # fmt: skip
CUSTOM = "Personalizado"
TEXT_COLORS = (
    ("Branco", "#FFFFFF"), ("Amarelo", "#FFE600"), ("Verde-limão", "#C6FF00"),
    ("Ciano", "#00E5FF"), ("Rosa", "#FF4FA3"),
)  # fmt: skip
HIGHLIGHTS = (
    ("Dourado (AceClip)", "#F2A81D"), ("Amarelo", "#FFE600"), ("Verde", "#00E676"),
    ("Ciano", "#00E5FF"), ("Vermelho", "#FF3D3D"), ("Branco", "#FFFFFF"),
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
    "do Windows. O preview pausado e a exportação mostram o estilo; tocando, a faixa abaixo "
    "do vídeo só mostra o texto."
)


def _combo(choices) -> QComboBox:
    combo = QComboBox()
    for text, value in choices:
        combo.addItem(text, value)
    return combo


class CaptionStyleDialog(QDialog):
    def __init__(self, current: CaptionStyle, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Estilo das legendas")
        self.setMinimumWidth(420)
        self._current = current
        self.preset_combo = QComboBox()
        for text, _style in PRESETS:
            self.preset_combo.addItem(text)
        self.preset_combo.addItem(CUSTOM)
        self.font_combo = _combo((font, font) for font in CAPTION_FONTS)
        self.size_combo = _combo(SIZES)
        self.position_combo = _combo(POSITIONS)
        self.color_combo = _combo(TEXT_COLORS)
        self.highlight_combo = _combo(HIGHLIGHTS)
        self.background_combo = _combo(BACKGROUNDS)
        self.uppercase_check = QCheckBox("Tudo em maiúsculas")
        note = QLabel(FONT_NOTE)
        note.setStyleSheet(MUTED_STYLE)
        note.setWordWrap(True)
        form = QFormLayout(self)
        form.addRow("Modelo pronto", self.preset_combo)
        for title, control in (
            ("Fonte", self.font_combo), ("Tamanho", self.size_combo),
            ("Posição", self.position_combo), ("Cor do texto", self.color_combo),
            ("Palavra falada", self.highlight_combo), ("Fundo", self.background_combo),
        ):  # fmt: skip
            form.addRow(title, control)
        form.addRow(self.uppercase_check)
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
        form.addRow(buttons)

        self._filling = False
        self.show_style(current)
        self.preset_combo.currentIndexChanged.connect(self._on_preset)
        for combo in self._field_combos():
            combo.currentIndexChanged.connect(lambda _i: self._on_field())
        self.uppercase_check.toggled.connect(lambda _c: self._on_field())

    def _field_combos(self) -> tuple[QComboBox, ...]:
        return (
            self.font_combo, self.size_combo, self.position_combo, self.color_combo,
            self.highlight_combo, self.background_combo,
        )  # fmt: skip

    def show_style(self, style: CaptionStyle) -> None:
        self._filling = True
        _select(self.font_combo, style.font)
        _select(self.size_combo, style.size)
        _select(self.position_combo, style.position)
        _select(self.color_combo, style.text_color, lambda v: f"Outra ({v})")
        _select(self.highlight_combo, style.highlight, lambda v: f"Outra ({v})")
        _select(self.background_combo, style.background)
        self.uppercase_check.setChecked(style.uppercase)
        self._filling = False
        self._sync_preset()

    def style(self) -> CaptionStyle:
        return CaptionStyle(
            self.font_combo.currentData(),
            CaptionSize(self.size_combo.currentData()),
            CaptionPosition(self.position_combo.currentData()),
            self.color_combo.currentData(),
            self.highlight_combo.currentData(),
            CaptionBackground(self.background_combo.currentData()),
            self.uppercase_check.isChecked(),
        )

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


def _select(combo: QComboBox, value, other: Callable[[str], str] | None = None) -> None:
    index = combo.findData(value)
    if index < 0 and other is not None:  # cor que não está na lista (ex.: de outro projeto)
        combo.addItem(other(value), value)
        index = combo.count() - 1
    combo.setCurrentIndex(max(0, index))


def ask_caption_style_with_dialog(current: CaptionStyle, parent: QWidget) -> CaptionStyle | None:
    dialog = CaptionStyleDialog(current, parent)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.style()
