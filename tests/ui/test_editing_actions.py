"""Dividir e Play/Pause no editor inteiro (Etapa 9.1), com teclas de verdade."""

import pytest
from PySide6.QtCore import Qt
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
from app.ui.editing_actions import NOTHING_TO_SPLIT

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
    qtbot.keyClicks(field, "s s")
    assert field.text() == "s s"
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


def test_shortcuts_are_off_on_the_start_screen(window):
    assert not window.editing.split.isEnabled() and not window.editing.play.isEnabled()
