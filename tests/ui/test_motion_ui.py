"""Botão "Zoom e tremida": escolhas, prévia, um passo de desfazer, voltar ao fixo e avisos."""

import pytest
from tests.ui.test_main_window import (
    clip_on_timeline,
    create_project,
    new_requests,
    services,
    settings_choices,
    window,
)
from tests.ui.test_silence_ui import WAIT_MS, Waves

from app.application.commands.timeline import SetTrackFlags, SplitClip
from app.domain.timeline import TrackKind

__all__ = ["new_requests", "services", "settings_choices", "window"]  # fixtures reaproveitadas
pytestmark = pytest.mark.ui


@pytest.fixture
def waves(window):
    window.motion.loader.waveforms = Waves()
    return window.motion.loader.waveforms


@pytest.fixture
def cut(qtbot, window, waves, new_requests, prompts, tmp_path):
    clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)
    window.workspace.run_timeline(SplitClip(videos(window)[0].clip_id, 100))
    return window


def timeline(window):
    return window.workspace.document.project.timeline


def videos(window):
    return next(t for t in timeline(window).tracks if t.kind is TrackKind.VIDEO).clips


def open_dialog(qtbot, window):
    window.editor_screen.timeline_panel.motion_button.click()
    dialog = window.motion.dialog
    qtbot.waitUntil(lambda: dialog.progress.isHidden(), timeout=WAIT_MS)
    return dialog


def wait_text(qtbot, dialog, text):
    qtbot.waitUntil(lambda: text in dialog.result.text(), timeout=WAIT_MS)


def test_zoom_on_cuts_undo_and_return_to_fixed(qtbot, cut, waves):
    window, before = cut, timeline(cut)
    view = window.editor_screen.timeline_panel.view
    dialog = open_dialog(qtbot, window)
    assert "1 efeito, em 1 clipe" in dialog.result.text() and waves.calls == []
    assert view.cut_preview == ((100, 112),) and timeline(window) is before  # 0,5 s a 25 fps
    dialog.apply_button.click()
    after = timeline(window)
    assert videos(window)[1].zoom.animated and not videos(window)[0].zoom.animated
    assert view.cut_preview == () and window.motion.dialog is None
    assert "Efeito em 1 clipe" in window.statusBar().currentMessage()
    assert window.undo_action.text() == "&Desfazer: zoom e tremida"
    window.undo_action.trigger()
    assert timeline(window) == before
    window.redo_action.trigger()

    dialog = open_dialog(qtbot, window)
    assert "já animado" in dialog.result.text() and not dialog.apply_button.isEnabled()
    dialog.remove_button.click()
    assert timeline(window) == before
    assert window.undo_action.text() == "&Desfazer: voltar ao enquadramento fixo"
    window.undo_action.trigger()
    assert timeline(window) == after


def test_loud_sounds_read_the_audio_and_missing_choices_are_explained(qtbot, cut, waves):
    dialog = open_dialog(qtbot, cut)
    dialog.cuts.setChecked(False)
    wait_text(qtbot, dialog, "Marque quando")
    dialog.loud.setChecked(True)
    wait_text(qtbot, dialog, "Nenhum momento")  # o som de teste tem sempre o mesmo volume
    assert len(waves.calls) == 1
    dialog.cuts.setChecked(True)
    dialog.shake.setChecked(True)
    qtbot.waitUntil(dialog.apply_button.isEnabled, timeout=WAIT_MS)
    dialog.zoom.setChecked(False)
    dialog.shake.setChecked(False)
    wait_text(qtbot, dialog, "Marque o efeito")
    dialog.reject()


def test_cuts_too_close_are_counted_in_the_window(qtbot, cut):
    cut.workspace.run_timeline(SplitClip(videos(cut)[1].clip_id, 120))
    dialog = open_dialog(qtbot, cut)
    assert "1 corte ficou sem efeito pelo tempo mínimo" in dialog.result.text()
    dialog.reject()


def test_without_ffmpeg_cuts_still_work(qtbot, cut):
    cut.motion.loader.waveforms = None
    dialog = open_dialog(qtbot, cut)
    assert dialog.apply_button.isEnabled()
    dialog.loud.setChecked(True)
    wait_text(qtbot, dialog, "indisponível")
    dialog.reject()


def test_locked_track_and_empty_timeline(qtbot, cut):
    track = next(t for t in timeline(cut).tracks if t.kind is TrackKind.VIDEO)
    cut.workspace.run_timeline(SetTrackFlags(track.track_id, locked=True))
    dialog = open_dialog(qtbot, cut)
    assert "V1 está travada" in dialog.result.text() and not dialog.apply_button.isEnabled()
    dialog.reject()


def test_without_video_the_window_does_not_open(window, new_requests):
    create_project(window, new_requests)
    assert not window.motion.open() and window.motion.dialog is None
