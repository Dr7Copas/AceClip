"""Estilo das legendas: a janela (modelos prontos e campos) e o botão "Estilo…" da aba
Legendas, num passo de desfazer. Nada muda sem "Aplicar"."""

from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage
from tests.ui.test_highlights_panel import FakeFinder, make_window

from app.domain.captions import (
    DEFAULT_CAPTION_STYLE,
    CaptionAnimation,
    CaptionBackground,
    CaptionPosition,
    CaptionStyle,
)
from app.domain.project import AceClipProject
from app.ui.captions.samples import FAILED, PREPARING, CaptionSamples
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

    def ask(current, parent, fonts):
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
    window.captions._ask_style = lambda current, parent, fonts: None  # cancelar não muda nada
    panel.style_button.click()
    assert project.caption_style == DEFAULT_CAPTION_STYLE


def test_user_font_is_listed_once(qtbot, tmp_path):
    from app.domain.captions import CAPTION_FONTS

    font = tmp_path / "minha.ttf"
    current = CaptionStyle(font="Minha Fonte", font_path=font)
    dialog = CaptionStyleDialog(current, user_fonts=[("Minha Fonte", font)])
    qtbot.addWidget(dialog)
    assert dialog.font_combo.currentText() == "Minha Fonte (biblioteca)"
    assert dialog.font_combo.count() == len(CAPTION_FONTS) + 1
    for index in range(len(PRESETS)):
        dialog.preset_combo.setCurrentIndex(index)
    dialog.show_style(current)
    assert dialog.font_combo.count() == len(CAPTION_FONTS) + 1 and dialog.style() == current
    gone = CaptionStyleDialog(CaptionStyle(font="Outra", font_path=tmp_path / "sumiu.ttf"))
    qtbot.addWidget(gone)
    assert gone.font_combo.currentText() == "Outra (arquivo)"


def test_motion_controls_change_the_style_and_turn_off_when_useless(qtbot):
    dialog = CaptionStyleDialog(DEFAULT_CAPTION_STYLE)
    qtbot.addWidget(dialog)
    motion = dialog.motion
    assert not motion.speed.isEnabled() and not motion.force.isEnabled()
    motion.animation_combo.setCurrentIndex(motion.animation_combo.findText("Tremida"))
    assert motion.speed.isEnabled() and motion.force.isEnabled()
    motion.speed.set_value(180)
    motion.force.set_value(80)
    motion.scale.set_value(130)
    motion.offset.set_value(-12)
    motion.spacing.set_value(8)
    motion.shadow.set_value(40)
    motion.glow_combo.setCurrentIndex(motion.glow_combo.findText("Rosa"))
    assert dialog.style() == CaptionStyle(
        animation=CaptionAnimation.SHAKE, animation_speed=180, animation_intensity=80,
        scale=130, offset_y=-12, spacing=8, shadow=40, glow="#FF4FA3",
    )  # fmt: skip
    motion.animation_combo.setCurrentIndex(motion.animation_combo.findText("Digitação"))
    assert motion.speed.isEnabled() and not motion.force.isEnabled()
    dialog.background_combo.setCurrentIndex(dialog.background_combo.findText("Caixa escura"))
    assert not motion.glow_combo.isEnabled()


class Runner:
    def __init__(self):
        self.jobs = []

    def run_with_context(self, _name, work, done, failed):
        handle = SimpleNamespace(cancelled=False)
        handle.cancel = lambda: setattr(handle, "cancelled", True)
        self.jobs.append((handle, work, done, failed))
        return handle


def test_the_sample_follows_the_last_style_and_reports_a_failure(qtbot, tmp_path):
    picture = QImage(36 * 20, 10, QImage.Format.Format_RGB32)
    picture.fill(Qt.GlobalColor.red)
    picture.save(str(tmp_path / "tira.png"))
    project = AceClipProject.create("P")
    workspace = SimpleNamespace(document=SimpleNamespace(project=project))
    plans = []
    export = SimpleNamespace(
        strip=lambda plan, count, _folder, _check: (
            plans.append((plan, count)) or tmp_path / "tira.png"
        )
    )
    runner, context = Runner(), SimpleNamespace(raise_if_cancelled=lambda: None)
    samples = CaptionSamples(workspace, export, runner, tmp_path)
    dialog = CaptionStyleDialog(DEFAULT_CAPTION_STYLE, with_sample=True)
    qtbot.addWidget(dialog)
    samples.begin(dialog.sample, dialog.style())
    dialog.style_changed.connect(samples.request)
    qtbot.waitUntil(lambda: len(runner.jobs) == 1)
    dialog.motion.scale.set_value(120)  # muda durante a geração
    dialog.motion.scale.set_value(140)
    assert runner.jobs[0][0].cancelled
    runner.jobs[0][2](tmp_path / "tira.png")  # a antiga chega atrasada e é ignorada
    assert dialog.sample.status.text() == PREPARING
    qtbot.waitUntil(lambda: len(runner.jobs) == 2)
    _handle, work, done, _failed = runner.jobs[1]
    done(work(context))
    assert dialog.sample.status.text() == ""
    assert dialog.sample.picture.pixmap().width() == 20
    (plan, count), = plans  # fmt: skip
    assert plan.caption_style.scale == 140 and count == 36 and plan.captions[0].words
    dialog.motion.scale.set_value(150)
    qtbot.waitUntil(lambda: len(runner.jobs) == 3)
    runner.jobs[2][3]("falhou")
    assert dialog.sample.status.text() == FAILED and dialog.apply_button.isEnabled()
    samples.end()
    dialog.motion.scale.set_value(160)
    qtbot.wait(400)
    assert len(runner.jobs) == 3  # janela fechada: nada mais é gerado


def test_a_wide_sample_is_never_cut(qtbot, tmp_path):
    picture = QImage(2 * 480, 270, QImage.Format.Format_RGB32)
    picture.fill(Qt.GlobalColor.red)
    picture.save(str(tmp_path / "tira.png"))
    dialog = CaptionStyleDialog(DEFAULT_CAPTION_STYLE, with_sample=True)
    qtbot.addWidget(dialog)
    dialog.show()
    assert dialog.sample.show_strip(tmp_path / "tira.png", 2, 100)
    qtbot.waitUntil(lambda: dialog.sample.width() >= 480)
    assert dialog.rect().contains(dialog.sample.geometry())


def test_on_a_short_screen_the_fields_scroll_and_the_buttons_stay(qtbot):
    dialog = CaptionStyleDialog(DEFAULT_CAPTION_STYLE)
    qtbot.addWidget(dialog)
    dialog.show()
    bar = dialog.fields_area.verticalScrollBar()
    dialog.resize(dialog.width(), dialog.sizeHint().height())
    qtbot.waitUntil(lambda: bar.maximum() == 0)  # cabendo, nada rola
    dialog.resize(dialog.width(), 360)
    qtbot.waitUntil(lambda: dialog.height() <= 360 and bar.maximum() > 0)
    bottom = dialog.apply_button.mapTo(dialog, dialog.apply_button.rect().bottomRight())
    assert dialog.rect().contains(bottom)
