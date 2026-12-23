"""Botão "Batidas…": ler, corrigir, mostrar, encaixar cortes e usar no zoom e nos sons."""

import threading

import pytest
from tests.ui.test_main_window import (
    clip_on_timeline,
    create_project,
    new_requests,
    services,
    settings_choices,
    window,
)
from tests.ui.test_silence_ui import WAIT_MS

from app.application.commands.timeline import SplitClip
from app.application.ports import CloseDecision
from app.domain.music import MusicAnalysisError, MusicMap
from app.domain.timeline import TrackKind
from app.ui.timeline.beats_layer import BeatLayer

__all__ = ["new_requests", "services", "settings_choices", "window"]  # fixtures reaproveitadas
pytestmark = pytest.mark.ui


class Ears:
    """Batida a cada segundo (25 quadros)."""

    def __init__(self):
        self.calls = []
        self.answer = MusicMap(8000, 60.0, tuple(range(0, 8000, 1000)))
        self.gate = None

    def analyze(self, source, stream_index, check_cancelled=None):
        self.calls.append(stream_index)
        while self.gate is not None and not self.gate.wait(0.01):
            check_cancelled()
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@pytest.fixture
def ears(window):
    window.beats.analyzer = Ears()
    return window.beats.analyzer


@pytest.fixture
def cut(qtbot, window, ears, new_requests, prompts, tmp_path):
    clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)  # 25 fps
    window.workspace.run_timeline(SplitClip(videos(window)[0].clip_id, 60))
    return window


def project(window):
    return window.workspace.document.project


def videos(window):
    return next(t for t in project(window).timeline.tracks if t.kind is TrackKind.VIDEO).clips


def view_of(window):
    return window.editor_screen.timeline_panel.view


def open_dialog(qtbot, window):
    window.editor_screen.timeline_panel.beats_button.click()
    dialog = window.beats.dialog
    settle(qtbot, dialog)
    return dialog


def settle(qtbot, dialog):
    qtbot.waitUntil(
        lambda: dialog.progress.isHidden() and not dialog._timer.isActive(), timeout=WAIT_MS
    )


def test_nothing_shows_before_the_button_and_cancel_leaves_no_trace(qtbot, cut, ears):
    view, before = view_of(cut), project(cut).state()
    assert view.beats.frames == [] and ears.calls == []
    dialog = open_dialog(qtbot, cut)
    assert view.beats.frames[:3] == [0, 25, 50] and "batidas na timeline" in dialog.result.text()
    view.grab()
    dialog.reject()
    assert view.beats.frames == [] and project(cut).state() == before


def test_showing_changes_nothing_in_the_project_and_can_be_hidden(qtbot, cut, ears):
    view, undo = view_of(cut), cut.undo_action.text()
    open_dialog(qtbot, cut).apply_button.click()
    assert view.beats.frames[:3] == [0, 25, 50] and cut.undo_action.text() == undo
    assert "batidas na timeline" in cut.statusBar().currentMessage()
    dialog = open_dialog(qtbot, cut)
    assert len(ears.calls) == 1  # não ouve de novo
    dialog.remove_button.click()
    assert view.beats.frames == [] and cut.beats.dialog is None


def test_corrections_are_previewed_applied_and_undone(qtbot, cut):
    view = view_of(cut)
    dialog = open_dialog(qtbot, cut)
    assert dialog.bpm.value() == 60 and not dialog.detected_button.isEnabled()
    dialog.double_button.click()
    assert not dialog.apply_button.isEnabled()  # resultado velho
    settle(qtbot, dialog)
    assert dialog.bpm.value() == 120 and view.beats.frames[:3] == [0, 13, 25]
    dialog.offset.setValue(200)
    settle(qtbot, dialog)
    assert view.beats.frames[:3] == [5, 18, 30]
    dialog.apply_button.click()
    (saved,) = project(cut).beat_corrections
    assert (saved.offset_ms, saved.bpm_milli) == (200, 120_000)
    assert cut.undo_action.text() == "&Desfazer: batidas da música"
    cut.undo_action.trigger()
    assert project(cut).beat_corrections == () and view.beats.frames[:2] == [0, 25]
    cut.redo_action.trigger()
    dialog = open_dialog(qtbot, cut)
    assert dialog.offset.value() == 200
    dialog.detected_button.click()
    dialog.offset.setValue(0)
    settle(qtbot, dialog)
    dialog.apply_button.click()
    assert project(cut).beat_corrections == ()


def test_half_beat_and_one_in_every_few(qtbot, cut):
    dialog, view = open_dialog(qtbot, cut), view_of(cut)
    assert not dialog.first.isEnabled()
    dialog.every.setCurrentIndex(1)
    dialog.first.setValue(2)
    settle(qtbot, dialog)
    assert view.beats.frames[:2] == [25, 75]
    dialog.apply_button.click()
    dialog = open_dialog(qtbot, cut)
    assert (dialog.every.currentData(), dialog.first.value()) == (2, 2)
    dialog.every.setCurrentIndex(0)
    dialog.half_button.click()
    settle(qtbot, dialog)
    assert view.beats.frames[:2] == [13, 38]


def test_cuts_fit_in_one_undo_step_and_zoom_and_sounds_offer_the_beats(qtbot, cut, prompts):
    before = project(cut).timeline
    cut.editor_screen.timeline_panel.motion_button.click()
    assert not cut.motion.dialog.beats.isEnabled()
    cut.motion.dialog.reject()
    dialog = open_dialog(qtbot, cut)
    assert not dialog.cuts.isChecked()  # só se o usuário marcar
    dialog.cuts.setChecked(True)
    settle(qtbot, dialog)
    assert "1 corte anda até a batida" in dialog.result.text()
    assert view_of(cut).cut_preview == ((50, 60),) and project(cut).timeline is before
    dialog.apply_button.click()
    assert videos(cut)[1].start == 50 and view_of(cut).cut_preview == ()
    assert project(cut).timeline.duration == before.duration
    cut.undo_action.trigger()
    assert project(cut).timeline == before

    cut.editor_screen.timeline_panel.motion_button.click()
    motion = cut.motion.dialog
    motion.cuts.setChecked(False)
    motion.beats.setChecked(True)
    qtbot.waitUntil(motion.apply_button.isEnabled, timeout=WAIT_MS)
    assert "em batidas" in motion.result.text()
    motion.apply_button.click()
    clip = videos(cut)[0]
    assert 25 in [clip.frame_at(k.time, project(cut).frame_rate) for k in clip.zoom.keyframes]


def test_silent_or_unreadable_music_is_explained(qtbot, cut, ears):
    ears.answer = MusicMap(8000, 0.0, ())
    dialog = open_dialog(qtbot, cut)
    assert "Não achei batidas" in dialog.result.text() and not dialog.apply_button.isEnabled()
    dialog.bpm.setValue(100)  # andamento digitado
    settle(qtbot, dialog)
    assert dialog.apply_button.isEnabled() and view_of(cut).beats.frames[:2] == [0, 15]
    dialog.reject()
    ears.answer = MusicAnalysisError("O FFmpeg não conseguiu analisar este áudio.")
    dialog = open_dialog(qtbot, cut)
    assert "não conseguiu analisar" in dialog.result.text()
    assert not dialog.apply_button.isEnabled()


def test_closing_while_listening_cancels(qtbot, cut, ears):
    ears.gate = threading.Event()
    cut.editor_screen.timeline_panel.beats_button.click()
    assert "Ouvindo" in cut.beats.dialog.result.text()
    cut.beats.dialog.reject()
    qtbot.waitUntil(lambda: not cut.beats.loader.busy, timeout=WAIT_MS)
    assert view_of(cut).beats.frames == []


def test_another_project_starts_without_beats(qtbot, cut, ears, prompts, new_requests):
    open_dialog(qtbot, cut).apply_button.click()
    assert view_of(cut).beats.frames
    prompts.default_unsaved_answer = CloseDecision.DISCARD
    create_project(cut, new_requests)
    assert view_of(cut).beats.frames == [] and cut.beats.session.songs == {}


def test_layer_snaps_only_to_other_clips_and_not_when_too_dense():
    layer = BeatLayer()
    layer.replace_all({"musica": (10, 20, 30), "outra": (45,)})
    assert layer.snap_points({"musica"}, 2.0) == [45]  # não gruda nas próprias batidas
    assert sorted(layer.snap_points(set(), 2.0)) == [10, 20, 30, 45]
    assert layer.snap_points(set(), 1.0) == []  # 10 quadros = 10 px: juntas demais
