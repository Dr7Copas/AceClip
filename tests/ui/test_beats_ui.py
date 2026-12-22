"""Batidas na timeline pela janela: depois da análise, ao reabrir (cache) e com correção."""

import pytest
from tests.conftest import finish_io
from tests.ui import test_music_analysis_ui as base
from tests.ui.test_music_analysis_ui import MAP, WAIT_MS, FakeAnalyzer

from app.application.use_cases import MusicAnalysis
from app.domain.music import BeatCorrection
from app.ui.music.beats import NEEDS_ANALYSIS
from app.ui.timeline.beats_layer import BeatLayer

pytestmark = pytest.mark.ui
make_window = base.make_window  # a mesma janela com análise falsa


def analyzed_on_timeline(make_window, qtbot, fake=None):
    fake = fake or FakeAnalyzer()
    window = make_window(MusicAnalysis(fake))
    panel = window.editor_screen.media_panel
    panel.add_button.click()
    panel.analyze_music_action.trigger()
    qtbot.waitUntil(lambda: window.music.task is None, timeout=WAIT_MS)
    return window, fake, panel.selected_media_id()


def test_beats_show_on_the_timeline_after_the_analysis(make_window, qtbot):
    window, _, _ = analyzed_on_timeline(make_window, qtbot)
    view = window.editor_screen.timeline_panel.view
    assert view.beats.frames == [13, 25, 38]  # 500, 1000 e 1500 ms a 25 fps
    window.editor_screen.timeline_panel.beats_button.click()
    assert not view.beats.enabled and view.beats.snap_points(set(), 100.0) == []


def test_correction_moves_the_beats_and_undoes(make_window, qtbot):
    window, _, media_id = analyzed_on_timeline(make_window, qtbot)
    view = window.editor_screen.timeline_panel.view
    asked = []

    def ask(*args):
        asked.append(args[:4])
        return BeatCorrection(media_id, offset_ms=40)

    window.beats._ask = ask
    window.editor_screen.media_panel.adjust_beats_action.trigger()
    assert asked == [(media_id, "musica.mp4", MAP, None)]
    assert view.beats.frames == [14, 26, 39]
    assert window.workspace.history.undo_label == "ajustar batidas"
    window.workspace.undo()
    assert view.beats.frames == [13, 25, 38]


def test_adjusting_needs_an_analysis_first(make_window):
    window = make_window(MusicAnalysis(FakeAnalyzer()))
    window.beats._ask = lambda *args: pytest.fail("não deveria perguntar")
    window.editor_screen.media_panel.adjust_beats_action.trigger()
    assert window.editor_screen.media_panel.status_label.text() == NEEDS_ANALYSIS


def test_reopening_brings_beats_back_from_the_cache(make_window, qtbot, prompts, tmp_path):
    window, fake, media_id = analyzed_on_timeline(make_window, qtbot)
    window.beats._ask = lambda *args: BeatCorrection(media_id, offset_ms=40)
    window.editor_screen.media_panel.adjust_beats_action.trigger()
    prompts.save_paths.append(tmp_path / "edit")
    window.save_action.trigger()
    finish_io(window)
    assert window.workspace.close_project()
    fake.calls.clear()
    fake.stored["musica.mp4"] = MAP
    assert window.workspace.open_project(tmp_path / "edit.aceclip")
    assert window.editor_screen.timeline_panel.view.beats.frames == [14, 26, 39]
    assert fake.calls == [] and window.music.task is None  # nada analisado de novo


def test_layer_snaps_only_to_other_clips_and_not_when_too_dense():
    layer = BeatLayer()
    layer.replace_all({"musica": (10, 20, 30), "outra": (45,)})
    assert layer.snap_points({"musica"}, 2.0) == [45]  # não gruda nas próprias batidas
    assert sorted(layer.snap_points(set(), 2.0)) == [10, 20, 30, 45]
    assert layer.snap_points(set(), 1.0) == []  # 10 quadros = 10 px: juntas demais
