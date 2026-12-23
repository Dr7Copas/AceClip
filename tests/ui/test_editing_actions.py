"""Dividir e Play/Pause no editor inteiro (Etapa 9.1), com teclas de verdade."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QLineEdit
from tests.ui.test_main_window import (
    create_project,
    new_requests,
    services,
    settings_choices,
    wait_idle,
    window,
)

from app.application.commands.timeline import AddMediaToTimeline
from app.domain.preferences import with_shortcut
from app.domain.timeline import TrackKind
from app.ui.dialogs.shortcuts_dialog import ShortcutsDialog
from app.ui.editing_actions import NOTHING_TO_SPLIT
from app.ui.quick_cuts import NO_CLIP, NO_SELECTION

__all__ = ["new_requests", "services", "settings_choices", "window"]


@pytest.fixture
def editing(qtbot, window, new_requests, prompts, tmp_path, monkeypatch):
    create_project(window, new_requests)
    file = tmp_path / "jogo.mp4"
    file.write_bytes(b"x")
    prompts.media_paths.append([file])
    window.import_action.trigger()
    wait_idle(qtbot, window)
    media = window.workspace.document.project.media[0]
    window.workspace.run_timeline(AddMediaToTimeline(media.media_id, start=0))
    toggled = []
    monkeypatch.setattr(window.preview, "toggle", lambda: toggled.append(True))
    window.show()
    window.activateWindow()
    qtbot.waitUntil(window.isActiveWindow)
    window.toggled = toggled
    return window


def count(window):
    return len(list(window.workspace.document.project.timeline.clips()))


@pytest.mark.parametrize("ctrl", [False, True])
def test_split_works_with_the_focus_in_the_media_list(qtbot, editing, ctrl):
    before = count(editing)
    editing.editor_screen.timeline_panel.view.set_playhead(20)
    media_list = editing.editor_screen.media_panel.media_list
    media_list.setFocus()
    if ctrl:
        qtbot.keyClick(media_list, Qt.Key.Key_B, Qt.KeyboardModifier.ControlModifier)
    else:
        qtbot.keyClick(media_list, Qt.Key.Key_S)
    assert count(editing) > before


def test_split_without_a_clip_under_the_cursor_says_why(qtbot, editing):
    panel = editing.editor_screen.timeline_panel
    panel.view.set_playhead(0)
    editing.editing.split.trigger()
    assert panel.hint_label.text() == NOTHING_TO_SPLIT


def test_typing_in_a_field_does_not_split_or_play(qtbot, editing):
    editing.editor_screen.timeline_panel.view.set_playhead(20)
    field = QLineEdit(editing.editor_screen)
    field.show()
    field.setFocus()
    before = count(editing)
    qtbot.keyClicks(field, "s sqwm")
    assert field.text() == "s sqwm"
    assert count(editing) == before and editing.toggled == []


def test_space_plays_after_a_mouse_click_on_a_button(qtbot, editing):
    editing.editor_screen.media_panel.media_list.setCurrentRow(0)
    button = editing.editor_screen.media_panel.add_button
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
    before = count(editing)
    view = editing.editor_screen.timeline_panel.view
    qtbot.waitUntil(lambda: editing.focusWidget() is view)
    qtbot.keyClick(QApplication.focusWidget() or view, Qt.Key.Key_Space)
    assert editing.toggled == [True] and count(editing) == before


def test_space_still_presses_a_button_reached_by_keyboard(qtbot, editing):
    editing.editor_screen.media_panel.media_list.setCurrentRow(0)
    button = editing.editor_screen.media_panel.add_button
    button.setFocus(Qt.FocusReason.TabFocusReason)
    before = count(editing)
    qtbot.keyClick(button, Qt.Key.Key_Space)
    assert editing.toggled == [] and count(editing) > before


def clips_of(window, kind=TrackKind.VIDEO):
    timeline = window.workspace.document.project.timeline
    return [(c.start, c.end) for t in timeline.tracks if t.kind is kind for c in t.clips]


def test_quick_cut_keys_close_the_gap_in_one_undo_step(qtbot, editing):
    view = editing.editor_screen.timeline_panel.view
    ((_, end),) = clips_of(editing)
    media_list = editing.editor_screen.media_panel.media_list
    media_list.setFocus()
    view.set_playhead(20)
    qtbot.keyClick(media_list, Qt.Key.Key_Q, Qt.KeyboardModifier.ShiftModifier)
    assert clips_of(editing) == [(0, end - 20)] and view.playhead == 0
    editing.workspace.undo()
    assert clips_of(editing) == [(0, end)]
    view.set_playhead(20)
    qtbot.keyClick(media_list, Qt.Key.Key_W)
    assert clips_of(editing) == [(0, 20)] and view.playhead == 20
    editing.workspace.undo()

    view.set_playhead(20)
    editing.editing.split.trigger()
    first = view.split_target() or editing.workspace.document.project.timeline.tracks[0].clips[0]
    view.select(first.clip_id)
    qtbot.keyClick(media_list, Qt.Key.Key_Delete, Qt.KeyboardModifier.ShiftModifier)
    assert len(clips_of(editing)) == 2  # a lista está em foco: Del não chega à timeline
    view.setFocus()
    qtbot.keyClick(view, Qt.Key.Key_Delete, Qt.KeyboardModifier.ShiftModifier)
    assert clips_of(editing) == [(0, end - 20)]
    editing.workspace.undo()
    view.select(first.clip_id)
    qtbot.keyClick(view, Qt.Key.Key_Delete)  # sem Shift: o espaço fica
    assert clips_of(editing) == [(20, end)]


def test_q_only_splits_and_keeps_both_sides(qtbot, editing):
    view = editing.editor_screen.timeline_panel.view
    ((_, end),) = clips_of(editing)
    view.set_playhead(20)
    qtbot.keyClick(editing.editor_screen.media_panel.media_list, Qt.Key.Key_Q)
    assert clips_of(editing) == [(0, 20), (20, end)] and view.playhead == 20
    editing.workspace.undo()
    assert clips_of(editing) == [(0, end)]


def test_quick_cut_buttons_and_reasons(qtbot, editing):
    panel = editing.editor_screen.timeline_panel
    panel.view.set_playhead(0)
    assert not panel.cut_left_button.isEnabled() and not panel.cut_right_button.isEnabled()
    before = clips_of(editing)
    editing.editing.cut_left.trigger()
    assert panel.hint_label.text() == NO_CLIP and clips_of(editing) == before
    panel.view.select(None)
    editing.editing.delete_close.trigger()
    assert panel.hint_label.text() == NO_SELECTION and clips_of(editing) == before
    panel.view.set_playhead(20)
    qtbot.mouseClick(panel.cut_right_button, Qt.MouseButton.LeftButton)
    assert clips_of(editing) == [(0, 20)]


def test_changed_keys_replace_the_old_ones_everywhere(qtbot, editing, services):
    view = editing.editor_screen.timeline_panel.view
    media_list = editing.editor_screen.media_panel.media_list
    editing.shortcuts.ask = lambda current, parent: with_shortcut(
        with_shortcut(current, "split", "K"), "delete", "X"
    )
    editing.shortcuts_action.trigger()
    assert dict(services.settings.current.shortcuts) == {"split": ("K",), "delete": ("X",)}
    assert "(K)" in editing.editor_screen.timeline_panel.split_button.toolTip()
    before = count(editing)
    view.set_playhead(20)
    for widget in (view, media_list):
        widget.setFocus()
        qtbot.keyClick(widget, Qt.Key.Key_S)
        qtbot.keyClick(widget, Qt.Key.Key_B, Qt.KeyboardModifier.ControlModifier)
        assert count(editing) == before
    qtbot.keyClick(media_list, Qt.Key.Key_K)
    assert count(editing) > before
    before = count(editing)
    view.select(next(iter(editing.workspace.document.project.timeline.clips())).clip_id)
    view.setFocus()
    qtbot.keyClick(view, Qt.Key.Key_Delete)
    assert count(editing) == before
    qtbot.keyClick(view, Qt.Key.Key_X)
    assert count(editing) < before


def test_no_key_belongs_to_two_actions(window):
    keys = [
        key.toString()
        for action in window.findChildren(QAction)
        for key in action.shortcuts()
        if not key.isEmpty()
    ]
    assert len(keys) == len(set(keys)) and {"Q", "W", "Shift+Del", "Ctrl+S"} <= set(keys)
    assert window.export_button.toolTip()


def test_dialog_refuses_a_used_key_and_restores_the_default(qtbot):
    dialog = ShortcutsDialog(())
    qtbot.addWidget(dialog)
    dialog.show()
    edit = dialog.edits["marker"]
    qtbot.keyClick(edit, Qt.Key.Key_S)
    assert "Dividir no cursor" in dialog.error_label.text() and dialog.custom == ()
    assert edit.keySequence().toString() == "M"
    qtbot.keyClick(edit, Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier)
    assert dialog.custom == (("marker", ("Ctrl+K",)),) and dialog.error_label.text() == ""
    dialog.resets["marker"].click()
    assert dialog.custom == () and edit.keySequence().toString() == "M"
    dialog.removes["split"].click()
    assert dialog.custom == (("split", ()),) and dialog.also["split"].text() == ""
    dialog.reset_all_button.click()
    assert dialog.custom == () and "Ctrl+B" in dialog.also["split"].text()


def test_shortcuts_are_off_on_the_start_screen(window):
    assert not window.editing.split.isEnabled() and not window.editing.play.isEnabled()
