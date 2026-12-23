"""Botão "Rampa…": modelos, pontos arrastáveis, duração, um só Desfazer e o ritmo no preview."""

from fractions import Fraction

import pytest
from PySide6.QtCore import QPoint, Qt
from tests.ui.test_main_window import (
    clip_on_timeline,
    new_requests,
    services,
    settings_choices,
    timeline_clips,
    window,
)
from tests.ui.test_preview import FakePlayer, Now, media

from app.application.commands.timeline import AddMediaToTimeline, SplitClip, execute
from app.application.use_cases.speed_ramp import (
    CurvePoint,
    RampShape,
    curve_of,
    percent_at,
    plan_ramp,
    shape,
)
from app.domain.project import AceClipProject, FrameRate, Resolution
from app.domain.timeline import TrackKind
from app.ui.preview import PreviewController
from app.ui.timeline.source_map import SourceMap

__all__ = ["new_requests", "services", "settings_choices", "window"]
pytestmark = pytest.mark.ui


@pytest.fixture
def ready(qtbot, window, new_requests, prompts, tmp_path):
    clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)  # 25 fps, 75 s
    return window


def project_of(window):
    return window.workspace.document.project


def videos(window):
    return project_of(window).timeline.tracks[0].clips


def open_dialog(window):
    window.editor_screen.inspector.ramp_button.click()
    return window.speed_ramp.dialog


def test_a_shape_is_applied_to_picture_and_sound_and_undone(ready):
    inspector = ready.editor_screen.inspector
    dialog = open_dialog(ready)
    dialog.shape_buttons[RampShape.SPEED_UP].click()
    assert "75,0 s →" in dialog.result.text()
    assert [c.ramp for c in timeline_clips(ready)] == [(), ()]  # nada antes de Aplicar

    dialog.apply_button.click()

    video, audio = timeline_clips(ready)
    assert video.ramp == audio.ramp and [p.percent for p in video.ramp] == [40, 200]
    assert video.duration == audio.duration != 1875
    assert inspector.speed_combo.currentText() == "Rampa" and ready.speed_ramp.dialog is None
    ready.undo_action.trigger()
    assert [(c.ramp, c.duration) for c in timeline_clips(ready)] == [((), 1875)] * 2
    assert inspector.speed_combo.currentText() == "1x"


def test_the_curve_comes_back_and_can_be_removed(ready):
    dialog = open_dialog(ready)
    dialog.shape_buttons[RampShape.FAST_MIDDLE].click()
    wanted = dialog.curve
    dialog.apply_button.click()
    again = open_dialog(ready)
    assert [p.percent for p in again.curve] == [p.percent for p in wanted]
    for a, b in zip(again.curve, wanted, strict=True):
        assert abs(a.place - b.place) < Fraction(1, 500)
    again.remove_button.click()
    assert videos(ready)[0].ramp == () and abs(videos(ready)[0].duration - 1875) <= 1


def test_choosing_a_fixed_speed_replaces_the_ramp(ready):
    open_dialog(ready).apply_button.click()
    combo = ready.editor_screen.inspector.speed_combo
    combo.setCurrentIndex(combo.findText("2x"))
    assert all(c.ramp == () and c.speed == 2 for c in timeline_clips(ready))
    assert combo.findText("Rampa") == -1


def test_points_are_dragged_added_typed_and_deleted(qtbot, ready):
    dialog = open_dialog(ready)
    view = dialog.view
    dialog.shape_buttons[RampShape.SPEED_UP].click()
    start = view.position(view.curve[0].place, view.curve[0].percent).toPoint()
    target = view.position(Fraction(1, 2), 100).toPoint()
    qtbot.mousePress(view, Qt.MouseButton.LeftButton, pos=start)
    qtbot.mouseMove(view, target)
    qtbot.mouseRelease(view, Qt.MouseButton.LeftButton, pos=target)
    assert abs(view.curve[0].percent - 100) <= 5
    assert abs(view.curve[0].place - Fraction(1, 2)) < Fraction(1, 50)

    empty = view.position(Fraction(1, 10), 300).toPoint()
    qtbot.mouseDClick(view, Qt.MouseButton.LeftButton, pos=empty)
    assert len(view.curve) == 3 and view.current == 0
    dialog.speed_spin.setValue(60)
    assert view.curve[0].percent == 60
    dialog.place_spin.setValue(99)  # não passa do ponto seguinte
    assert view.curve[0].place < view.curve[1].place
    qtbot.keyClick(view, Qt.Key.Key_Delete)
    assert len(view.curve) == 2
    view.select(0)
    qtbot.keyClick(view, Qt.Key.Key_Delete)
    assert len(view.curve) == 2  # uma rampa tem pelo menos dois
    assert view.childAt(QPoint(0, 0)) is None


def test_slow_motion_warns_when_there_is_no_room_and_pushes_when_asked(ready):
    ready.workspace.run_timeline(SplitClip(videos(ready)[0].clip_id, 500))
    ready.editor_screen.timeline_panel.view.select(videos(ready)[0].clip_id)
    dialog = open_dialog(ready)
    dialog.slow.setValue(25)
    dialog.shape_buttons[RampShape.SLOW_DOWN].click()
    assert "ficam de fora" not in dialog.result.text()
    dialog.push.setChecked(False)
    assert "ficam de fora" in dialog.result.text()
    dialog.push.setChecked(True)
    dialog.apply_button.click()
    first, second = videos(ready)
    assert first.duration > 500 and second.start == first.end


def test_slow_at_the_cursor(ready):
    ready.editor_screen.timeline_panel.view.set_playhead(1500)
    dialog = open_dialog(ready)
    assert dialog.cursor_button.isEnabled()
    dialog.cursor_button.click()
    assert percent_at(dialog.curve, Fraction(1500, 1875)) == dialog.slow.value()
    dialog.cancel_button.click()
    assert videos(ready)[0].ramp == ()


@pytest.mark.parametrize("place", [Fraction(0), Fraction(1, 100), Fraction(1, 2), Fraction(1)])
def test_shapes_fit_anywhere(place):
    for kind in RampShape:
        curve = shape(kind, 40, 200, place)
        places = [p.place for p in curve]
        assert places == sorted(set(places)) and places[0] >= 0 and places[-1] <= 1
    assert percent_at(shape(RampShape.SLOW_MIDDLE, 40, 200, place), place) == 40


def ramped_project():
    project = AceClipProject.create("P", frame_rate=FrameRate(25), resolution=Resolution(1280, 720))
    source = media("a.mp4")
    project.add_media(source)
    execute(project, AddMediaToTimeline(source.media_id))
    clip = project.timeline.tracks[0].clips[0]
    curve = (CurvePoint(Fraction(1, 5), 100), CurvePoint(Fraction(4, 5), 400))
    project.restore(plan_ramp(project, clip.clip_id, curve, False).applied_to(project.state()))
    return project


def test_the_player_changes_pace_without_seeking(qtbot):
    project, player, now = ramped_project(), FakePlayer(), Now()
    controller = PreviewController(player, now_ms=now)
    controller.set_project(project)
    controller.play()
    clip = project.timeline.tracks[0].clips[0]
    player.calls.clear()
    while controller.playing and controller.frame < clip.end - 2:
        now.ms += 40
        player.current = int(clip.source_at(now.ms // 40, FrameRate(25)) * 1000)
        controller.tick()
    rates = [rate for _name, rate in player.named("rate")]
    assert rates == sorted(rates) and rates[-1] == 4 and len(rates) > 20
    assert player.named("seek") == [] and player.named("load") == []


def test_a_cut_ramp_shows_the_speed_at_its_edges():
    project = ramped_project()
    clip = project.timeline.tracks[0].clips[0]
    execute(project, SplitClip(clip.clip_id, clip.duration // 2))
    first, second = project.timeline.tracks[0].clips
    left, right = curve_of(project, first), curve_of(project, second)
    assert left[-1].place == 1 and right[0].place == 0
    assert abs(left[-1].percent - right[0].percent) <= 12 and 100 < right[0].percent < 400


def test_the_timeline_draws_with_the_same_curve():
    project = ramped_project()
    clip = next(c for c in project.timeline.clips() if c.kind is TrackKind.VIDEO)
    drawn = SourceMap(clip, project.frame_rate, 3.0)
    for frame in range(0, clip.duration, 10):
        exact = float(clip.source_at(clip.start + frame, project.frame_rate))
        assert drawn.seconds(frame * 3) == pytest.approx(exact, abs=0.001)
        assert drawn.pixel(exact) == pytest.approx(frame * 3, abs=0.01)


def test_pieces_outside_the_points_open_with_their_own_speed():
    project = ramped_project()  # 1x até 1/5 do trecho, 4x depois de 4/5
    clip = project.timeline.tracks[0].clips[0]
    execute(project, SplitClip(clip.clip_id, 20))
    last = project.timeline.tracks[0].clips[1]
    execute(project, SplitClip(last.clip_id, clip.end - 5))
    first, _middle, last = project.timeline.tracks[0].clips
    assert [(p.place, p.percent) for p in curve_of(project, first)] == [(0, 100), (1, 100)]
    assert [(p.place, p.percent) for p in curve_of(project, last)] == [(0, 400), (1, 400)]
    for piece in (first, last):  # aplicar sem mexer não muda nada na tela
        plan = plan_ramp(project, piece.clip_id, curve_of(project, piece), True)
        assert abs(plan.after - plan.before) <= 1
