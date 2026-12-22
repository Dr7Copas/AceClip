"""Botão "Presets…": aplicar por partes, um desfazer, salvar, editar, importar e exportar."""

from dataclasses import replace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox
from tests.ui.test_main_window import (
    clip_on_timeline,
    create_project,
    new_requests,
    services,
    settings_choices,
    window,
)

from app.application.commands.timeline import SplitClip
from app.application.use_cases.presets import PresetUseCases
from app.domain.captions import DEFAULT_CAPTION_STYLE
from app.domain.motion import MotionSettings
from app.domain.presets import BUILTIN_PRESETS, ColorLook, Preset, PresetPart, new_preset_id
from app.domain.timeline import ClipEffect, EffectKind, TrackKind
from app.infrastructure.presets import JsonPresetStore
from app.ui.dialogs.qt_prompts import QtUserPrompts
from app.ui.presets.controller import file_name
from app.ui.presets.edit_dialog import PresetEditDialog

__all__ = ["new_requests", "services", "settings_choices", "window"]  # fixtures reaproveitadas
pytestmark = pytest.mark.ui
GAMING, VIRAL = BUILTIN_PRESETS[0], BUILTIN_PRESETS[3]


@pytest.fixture
def ready(window, tmp_path):
    use = PresetUseCases(JsonPresetStore(tmp_path / "presets"), window.library.fonts)
    window.presets._presets = use
    return window


@pytest.fixture
def cut(qtbot, ready, new_requests, prompts, tmp_path):
    clip_on_timeline(qtbot, ready, new_requests, prompts, tmp_path)
    ready.workspace.run_timeline(SplitClip(videos(ready)[0].clip_id, 100))
    return ready


def project(window):
    return window.workspace.document.project


def videos(window):
    return next(t for t in project(window).timeline.tracks if t.kind is TrackKind.VIDEO).clips


def choose(window, clip_id):
    window.editor_screen.timeline_panel.view.select(clip_id)


def open_dialog(window):
    window.editor_screen.timeline_panel.presets_button.click()
    return window.presets.dialog


def pick(dialog, preset_id):
    for row in range(dialog.list.count()):
        if dialog._id_at(row) == preset_id:
            dialog.list.setCurrentRow(row)
            return
    raise AssertionError(preset_id)


def test_applies_to_the_track_in_one_undo_step(cut):
    before = project(cut).state()
    dialog = open_dialog(cut)
    pick(dialog, GAMING.preset_id)
    assert project(cut).state() == before  # escolher não muda nada
    dialog.target.setCurrentIndex(dialog.target.count() - 1)
    assert "todos os clipes" in dialog.target.currentText()
    assert "Movimento em 1 clipe" in dialog.result.text()
    dialog.apply_button.click()
    assert cut.presets.dialog is None
    assert [c.saturation.base for c in videos(cut)] == [25, 25]
    assert videos(cut)[1].zoom.animated and project(cut).caption_style == GAMING.caption_style
    assert "Gaming Impact" in cut.statusBar().currentMessage()
    assert cut.undo_action.text() == "&Desfazer: aplicar preset"
    cut.undo_action.trigger()
    assert project(cut).state() == before

    cut.redo_action.trigger()
    dialog = open_dialog(cut)
    assert dialog.current() == GAMING  # lembra o último
    dialog.target.setCurrentIndex(dialog.target.count() - 1)
    assert "movimento próprio" in dialog.result.text()


def test_unchecked_parts_stay_and_closing_changes_nothing(cut):
    before = project(cut).state()
    choose(cut, videos(cut)[0].clip_id)
    dialog = open_dialog(cut)
    pick(dialog, GAMING.preset_id)
    assert "clipe selecionado" in dialog.target.currentText()
    for part, check in dialog.checks.items():
        check.setChecked(part is PresetPart.COLOR)
    assert not dialog.replace_motion.isVisibleTo(dialog)
    dialog.reject()
    assert project(cut).state() == before
    dialog = open_dialog(cut)
    pick(dialog, GAMING.preset_id)
    for part, check in dialog.checks.items():
        check.setChecked(part is PresetPart.COLOR)
    dialog.apply_button.click()
    first, second = videos(cut)
    assert first.saturation.base == 25 and not first.zoom.animated
    assert second.saturation.base == 0 and project(cut).caption_style == DEFAULT_CAPTION_STYLE


def test_nothing_checked_and_no_clip(ready, new_requests):
    create_project(ready, new_requests)
    dialog = open_dialog(ready)
    pick(dialog, GAMING.preset_id)
    assert not dialog.apply_button.isEnabled() and "Selecione um clipe" in dialog.result.text()
    pick(dialog, VIRAL.preset_id)
    assert dialog.apply_button.isEnabled() and not dialog.target.isEnabled()
    dialog.checks[PresetPart.CAPTIONS].setChecked(False)
    assert not dialog.apply_button.isEnabled()
    dialog.checks[PresetPart.CAPTIONS].setChecked(True)
    dialog.apply_button.click()
    assert project(ready).caption_style == VIRAL.caption_style


def test_save_edit_duplicate_and_delete(cut, prompts):
    clip = videos(cut)[0]
    choose(cut, clip.clip_id)
    looks = []

    def answer(preset, look, _parent):
        looks.append((preset, look))
        if preset is None:
            return Preset(new_preset_id(), "Meu", color=ColorLook(3))
        return replace(preset, name="Outro")

    cut.presets.ask_preset = answer
    dialog = open_dialog(cut)
    assert not dialog.delete_button.isEnabled()  # é do AceClip
    dialog.save_button.click()
    assert dialog.current().name == "Meu" and dialog.delete_button.isEnabled()
    assert looks[0][0] is None and looks[0][1].clip.color == ColorLook()
    dialog.edit_button.click()
    assert dialog.current().name == "Outro"
    dialog.duplicate_button.click()
    assert dialog.current().name == "Outro (2)"
    prompts.confirm_answers = [False, True]
    dialog.delete_button.click()
    assert dialog.current().name == "Outro (2)"
    dialog.delete_button.click()
    assert [p.name for p in cut.presets._presets.all() if not p.builtin] == ["Outro"]
    pick(dialog, GAMING.preset_id)
    dialog.edit_button.click()  # editar um do AceClip cria uma cópia
    assert dialog.current().name == "Outro (2)" and GAMING in cut.presets._presets.all()


def test_export_and_import(cut, prompts, tmp_path):
    dialog = open_dialog(cut)
    pick(dialog, GAMING.preset_id)
    target = tmp_path / "fora" / "g.acepreset"
    target.parent.mkdir()
    prompts.preset_paths = [None, target]
    dialog.export_button.click()
    dialog.export_button.click()
    assert target.is_file() and "g.acepreset" in dialog.result.text()
    assert prompts.suggested_save_paths[-1].name == "Gaming Impact.acepreset"
    broken = target.with_name("ruim.acepreset")
    broken.write_text("{", encoding="utf-8")
    prompts.media_paths = [[target, broken]]
    dialog.import_button.click()
    assert dialog.current().name == "Gaming Impact (2)" and not dialog.current().builtin
    assert "ruim.acepreset" in prompts.errors[-1][1]


def test_a_missing_table_can_be_located(cut, prompts, tmp_path):
    effect = ClipEffect(EffectKind.LUT, file=tmp_path / "sumiu.cube")
    kept = cut.presets._presets.save(Preset(new_preset_id(), "Com tabela", effects=(effect,)))
    choose(cut, videos(cut)[0].clip_id)
    dialog = open_dialog(cut)
    pick(dialog, kept.preset_id)
    assert "sumiu.cube" in dialog.result.text() and not dialog.apply_button.isEnabled()
    found = tmp_path / "achada.cube"
    rows = "\n".join(f"{r} {g} {b}" for b in (0, 1) for g in (0, 1) for r in (0, 1))
    found.write_text(f"LUT_3D_SIZE 2\n{rows}\n", encoding="utf-8")
    prompts.media_paths = [[found]]
    dialog.locate_button.click()
    assert dialog.current().lut == found and dialog.apply_button.isEnabled()
    assert not dialog.locate_button.isVisibleTo(dialog)


def test_the_edit_window_builds_the_preset(qtbot, cut):
    clip = videos(cut)[0]
    choose(cut, clip.clip_id)
    look = cut.presets._look()
    dialog = PresetEditDialog(None, look)
    qtbot.addWidget(dialog)
    assert not dialog.save_button.isEnabled()  # sem nome e sem partes
    dialog.name.setText("Novo")
    assert not dialog.save_button.isEnabled()
    dialog.motion.setChecked(True)
    dialog.zoom.setValue(0)
    assert "zoom ou uma tremida" in dialog.problem.text()
    dialog.shake.setValue(4)
    dialog.combos[PresetPart.CAPTIONS].setCurrentIndex(1)
    made = dialog.preset()
    assert dialog.save_button.isEnabled() and made.parts == (PresetPart.MOTION, PresetPart.CAPTIONS)
    assert made.motion == MotionSettings(0, 4, 500)

    clipped = replace(look, clip=replace(look.clip, color=ColorLook(9), had_keyframes=True))
    dialog = PresetEditDialog(GAMING, clipped)
    qtbot.addWidget(dialog)
    assert dialog.preset() == GAMING  # abrir e salvar não muda nada
    dialog.combos[PresetPart.COLOR].setCurrentIndex(2)
    assert dialog.preset().color == ColorLook(9)
    dialog.combos[PresetPart.COLOR].setCurrentIndex(0)
    assert dialog.preset().color is None


def test_the_extension_is_added_and_an_existing_file_is_kept(cut, prompts, tmp_path):
    dialog = open_dialog(cut)
    taken = tmp_path / "g.acepreset"
    taken.write_text("meu", encoding="utf-8")
    prompts.preset_paths = [tmp_path / "g", tmp_path / "g"]
    prompts.confirm_answers = [False, True]
    dialog.export_button.click()
    assert taken.read_text(encoding="utf-8") == "meu"
    dialog.export_button.click()
    assert "AceClip Preset" in taken.read_text(encoding="utf-8")


def test_a_name_from_outside_is_never_markup(qtbot, cut, monkeypatch):
    evil = '<img src="file://servidor/x.png">'
    kept = Preset(new_preset_id(), evil, evil, color=ColorLook(5))
    kept = cut.presets._presets.save(kept)
    choose(cut, videos(cut)[0].clip_id)
    dialog = open_dialog(cut)
    pick(dialog, kept.preset_id)
    plain = Qt.TextFormat.PlainText
    assert dialog.title.textFormat() == plain and dialog.description.textFormat() == plain
    assert all(not dialog.list.item(i).toolTip() for i in range(dialog.list.count()))
    dialog.apply_button.click()
    assert evil not in cut.undo_action.text()
    shown = []
    monkeypatch.setattr(QMessageBox, "exec", lambda box: shown.append(box) or 0)
    real = QtUserPrompts(cut)
    assert not real.confirm("Presets", evil)
    real.show_error("Presets", evil)
    assert [(b.textFormat(), b.text()) for b in shown] == [(plain, evil)] * 2


def test_file_names_the_system_accepts():
    assert file_name('a/b:c?"') == "a-b-c--" and file_name("...") == "preset"
