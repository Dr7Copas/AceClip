"""Estilo das legendas: a janela (modelos prontos e campos) e o botão "Estilo…" da aba
Legendas, num passo de desfazer. Nada muda sem "Aplicar"."""

import pytest
from tests.ui.test_highlights_panel import FakeFinder, make_window

from app.domain.captions import (
    DEFAULT_CAPTION_STYLE,
    CaptionBackground,
    CaptionPosition,
    CaptionStyle,
)
from app.ui.captions.style_dialog import CUSTOM, PRESETS, CaptionStyleDialog

__all__ = ["make_window"]
pytestmark = pytest.mark.ui


def test_presets_fill_the_fields_and_editing_turns_custom(qtbot):
    dialog = CaptionStyleDialog(DEFAULT_CAPTION_STYLE)
    qtbot.addWidget(dialog)
    assert dialog.preset_combo.currentText() == "Padrão do AceClip"
    assert not dialog.apply_button.isEnabled()  # nada mudou
    for index, (name, style) in enumerate(PRESETS):
        dialog.preset_combo.setCurrentIndex(index)
        assert dialog.style() == style, name
    dialog.preset_combo.setCurrentIndex(0)
    dialog.position_combo.setCurrentIndex(dialog.position_combo.findText("Em cima"))
    assert dialog.preset_combo.currentText() == CUSTOM and dialog.apply_button.isEnabled()
    assert dialog.style().position is CaptionPosition.TOP
    dialog.highlight_combo.setCurrentIndex(dialog.highlight_combo.findText("Sem destaque"))
    assert dialog.style().highlight is None


def test_a_color_outside_the_list_is_kept(qtbot):
    odd = CaptionStyle(text_color="#123456", highlight=None, background=CaptionBackground.BOX)
    dialog = CaptionStyleDialog(odd)
    qtbot.addWidget(dialog)
    assert dialog.color_combo.currentText() == "Outra (#123456)"
    assert dialog.highlight_combo.currentText() == "Sem destaque"
    assert dialog.style() == odd and dialog.preset_combo.currentText() == CUSTOM


def test_style_button_applies_in_one_undo_step(make_window, qtbot):
    window = make_window(FakeFinder())
    asked = []
    chosen = PRESETS[2][1]

    def ask(current, parent):
        asked.append(current)
        return chosen

    window.captions._ask_style = ask
    panel = window.editor_screen.captions_panel
    panel.style_button.click()
    project = window.workspace.document.project
    assert asked == [DEFAULT_CAPTION_STYLE] and project.caption_style == chosen
    assert window.undo_action.text() == "&Desfazer: estilo das legendas"
    assert "aplicado" in panel.status_label.text()
    window.undo_action.trigger()
    assert project.caption_style == DEFAULT_CAPTION_STYLE
    window.captions._ask_style = lambda current, parent: None  # cancelar não muda nada
    panel.style_button.click()
    assert project.caption_style == DEFAULT_CAPTION_STYLE
