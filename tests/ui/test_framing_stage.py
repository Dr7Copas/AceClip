"""Tela de enquadramento: caixas, cantos, divisória e a ligação com o projeto. O mouse são
eventos do Qt; a gravação é a do prober de mentira (1920x1080)."""

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QColor, QImage, QMouseEvent
from PySide6.QtWidgets import QApplication
from tests.ui.test_captions_panel import SpeakingFinder
from tests.ui.test_gameplay_flow import make_window, start
from tests.ui.test_highlights_panel import WAIT_MS, hl

from app.application.commands.timeline import AddMediaToTimeline, SetAnimation, SetTrackFlags
from app.application.ports import CloseDecision
from app.domain.project import FrameRate, Resolution
from app.domain.timeline import AnimatedValue, Keyframe, TrackKind
from app.domain.timeline.layout import SCALE

pytestmark = pytest.mark.ui
__all__ = ["make_window"]
LEFT, NONE = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier


def mouse(widget, kind, point, held=LEFT):
    button = Qt.MouseButton.NoButton if kind is QEvent.Type.MouseMove else LEFT
    event = QMouseEvent(kind, point, widget.mapToGlobal(point), button, held, NONE)
    QApplication.sendEvent(widget, event)


def drag(widget, start, dx, dy):
    mouse(widget, QEvent.Type.MouseButtonPress, start)
    mouse(widget, QEvent.Type.MouseMove, start + QPointF(dx, dy))
    mouse(widget, QEvent.Type.MouseButtonRelease, start + QPointF(dx, dy))


@pytest.fixture
def window(qtbot, make_window, prompts, tmp_path):
    """Gameplay Clips com a análise pronta e nada na timeline."""
    window = make_window(SpeakingFinder(found=(hl(2, 8, 90), hl(40, 46, 70))))
    window.resize(1280, 800)
    window.show()
    (tmp_path / "Minha live.mp4").write_bytes(b"x")
    start(qtbot, window, prompts, tmp_path / "Minha live.mp4")
    return window


def videos(window):
    clips = window.workspace.document.project.timeline.clips()
    return sorted((c for c in clips if c.kind is TrackKind.VIDEO), key=lambda c: c.start)


def make_clip(qtbot, window, prompts):
    panel = window.editor_screen.highlights_panel
    for row in range(panel.list.count()):
        panel.list.item(row).setCheckState(Qt.CheckState.Checked)
    prompts.export_paths.append(None)
    asked = len(prompts.suggested_export_paths)
    panel.clip_button.click()
    qtbot.waitUntil(lambda: len(prompts.suggested_export_paths) > asked, timeout=WAIT_MS)
    qtbot.waitUntil(lambda: window.framing._clip_id is not None, timeout=WAIT_MS)


def test_gameplay_opens_the_stage_with_the_whole_recording(window):
    panel, stage = window.editor_screen.preview_panel, window.framing.stage
    assert panel.framing_shown and panel.stack.currentWidget() is stage
    assert stage.full_button.isChecked() and list(stage.source_view.crops) == ["bottom"]
    assert stage.source_view.source == (1920, 1080)
    assert stage.result_view.canvas == (1080, 1920)
    assert stage.everywhere_box.isHidden()  # ainda não há clipes


def test_the_choice_made_before_the_clips_is_used_by_them(qtbot, window, prompts):
    stage = window.framing.stage
    stage.stack_button.click()
    view = stage.source_view
    before = stage.layout_shown.stack
    step = view.picture_rect.width() / 10  # 10% da largura
    drag(view, view.box("top").center(), step, 0)
    after = stage.layout_shown.stack
    assert after.top.x - before.top.x == pytest.approx(SCALE / 10, abs=2)
    assert after.bottom == before.bottom and not videos(window)
    make_clip(qtbot, window, prompts)
    assert [clip.stack for clip in videos(window)] == [after, after]
    assert stage.layout_shown.stack == after and not stage.everywhere_box.isHidden()


def test_without_touching_anything_the_clip_is_centered_as_before(qtbot, window, prompts):
    make_clip(qtbot, window, prompts)
    assert all((c.stack, c.zoom.base, c.focus_x.base) == (None, 317, 500) for c in videos(window))


def test_dragging_the_divider_changes_every_clip_with_one_undo(qtbot, window, prompts):
    stage = window.framing.stage
    stage.stack_button.click()
    make_clip(qtbot, window, prompts)
    assert stage.everywhere_box.isChecked()  # a webcam não muda de lugar na gravação
    old = [clip.stack for clip in videos(window)]
    result = stage.result_view
    drag(result, result.grip.center(), 0, result.canvas_rect.height() / 10)
    new = [clip.stack for clip in videos(window)]
    assert new[0] == new[1] and new[0].split == pytest.approx(old[0].split + 100, abs=2)
    window.workspace.undo()
    assert [clip.stack for clip in videos(window)] == old
    qtbot.waitUntil(lambda: stage.layout_shown.stack == old[0], timeout=WAIT_MS)


def test_only_the_clip_under_the_cursor(qtbot, window, prompts):
    make_clip(qtbot, window, prompts)
    stage = window.framing.stage
    stage.everywhere_box.setChecked(False)
    second = videos(window)[1]
    window.editor_screen.timeline_panel.view.set_playhead(second.start + 5)
    qtbot.waitUntil(lambda: window.framing._clip_id == second.clip_id, timeout=WAIT_MS)
    stage.stack_button.click()
    assert [clip.stack is None for clip in videos(window)] == [True, False]
    stage.full_button.click()
    assert videos(window)[1].stack is None and videos(window)[1].zoom.base == 317


def test_pulling_a_corner_zooms_the_full_screen(qtbot, window, prompts):
    make_clip(qtbot, window, prompts)
    view = window.framing.stage.source_view
    box = view.box("bottom")
    drag(view, box.bottomRight(), -box.width() * 0.1, -box.height() * 0.1)
    clip = videos(window)[0]
    assert 345 <= clip.zoom.base <= 360 and clip.focus_y.base < 500
    now = view.box("bottom")
    assert abs(now.topLeft().x() - box.topLeft().x()) < 1.5


def test_a_click_without_moving_changes_nothing(qtbot, window, prompts):
    make_clip(qtbot, window, prompts)
    label = window.workspace.history.undo_label
    view = window.framing.stage.source_view
    drag(view, view.box("bottom").center(), 0, 0)
    drag(view, QPointF(1, 1), 30, 30)  # fora das caixas
    assert window.workspace.history.undo_label == label != "enquadrar"


def test_a_locked_track_only_shows(qtbot, window, prompts):
    make_clip(qtbot, window, prompts)
    timeline = window.workspace.document.project.timeline
    track, _ = timeline.find(videos(window)[0].clip_id)
    window.workspace.run_timeline(SetTrackFlags(track.track_id, locked=True))
    stage = window.framing.stage
    qtbot.waitUntil(lambda: not stage.source_view.editable, timeout=WAIT_MS)
    assert not stage.stack_button.isEnabled()
    drag(stage.source_view, stage.source_view.box("bottom").center(), 40, 0)
    assert videos(window)[0].focus_x.base == 500


def test_replacing_an_animated_zoom_says_so(qtbot, window, prompts):
    make_clip(qtbot, window, prompts)
    clip = videos(window)[0]
    keys = (Keyframe(clip.source_in, 317), Keyframe(clip.source_in + 1, 360))
    window.workspace.run_timeline(SetAnimation(clip.clip_id, "zoom", AnimatedValue(317, keys)))
    window.framing.stage.stack_button.click()
    assert "zoom animado" in window.statusBar().currentMessage()
    window.workspace.undo()
    assert videos(window)[0].zoom.keyframes == keys


def test_the_result_is_painted_from_the_two_crops(window):
    stage = window.framing.stage
    stage.stack_button.click()
    image = QImage(192, 108, QImage.Format.Format_RGB32)
    image.fill(QColor("blue"))
    top = stage.layout_shown.stack.top
    for x in range(round(top.width * 192 / SCALE)):
        for y in range(round(top.height * 108 / SCALE)):
            image.setPixelColor(x, y, QColor("red"))
    stage.set_picture(image)
    result = stage.result_view
    shot, area = result.grab().toImage(), result.canvas_rect
    ratio = shot.width() / result.width()

    def color(x, y):
        return shot.pixelColor(round((area.x() + area.width() * x) * ratio),
                               round((area.y() + area.height() * y) * ratio)).name()  # fmt: skip

    assert color(0.5, 0.15) == "#ff0000" and color(0.5, 0.8) == "#0000ff"


def test_the_button_goes_back_to_the_common_preview(window):
    panel, screen = window.editor_screen.preview_panel, window.editor_screen
    window.framing.stage.wide_button.click()
    assert screen.left_tabs.isHidden() and screen.inspector.isHidden()
    panel.framing_button.click()
    assert panel.stack.currentWidget() is not window.framing.stage
    assert not screen.left_tabs.isHidden() and not screen.inspector.isHidden()


def test_a_wide_project_opens_with_the_common_preview(make_window, prompts):
    prompts.default_unsaved_answer = CloseDecision.DISCARD
    window = make_window(SpeakingFinder())
    window.workspace.new_project("Vídeo", FrameRate.FPS_30, Resolution.FULL_HD)
    assert not window.editor_screen.preview_panel.framing_shown
    window.workspace.close_project()
    window.workspace.new_project("Em pé", FrameRate.FPS_30, Resolution.VERTICAL_FULL_HD)
    assert window.editor_screen.preview_panel.framing_shown
    assert "aba Mídia" in window.framing.stage.message.text()
    assert not window.framing.stage.everywhere_box.isChecked()


def test_clicking_a_highlight_asks_for_its_moment(qtbot, make_window, prompts, tmp_path):
    asked = []

    class Pictures:
        def picture(self, _source, seconds, _check_cancelled=None):
            asked.append(seconds)

    window = make_window(SpeakingFinder(found=(hl(2, 8, 90), hl(40, 46, 70))))
    window.framing._thumbnails = Pictures()
    (tmp_path / "Minha live.mp4").write_bytes(b"x")
    start(qtbot, window, prompts, tmp_path / "Minha live.mp4")
    rows = window.editor_screen.highlights_panel.list
    for row in (1, 0):
        rows.setCurrentRow(row)
        peak = rows.item(row).data(Qt.ItemDataRole.UserRole).peak
        qtbot.waitUntil(lambda peak=peak: asked and asked[-1] == peak, timeout=WAIT_MS)
    assert asked[-1] != asked[-2]


def test_add_to_the_timeline_uses_the_choice(window):
    stage = window.framing.stage
    stage.stack_button.click()
    window.highlights.add([hl(2, 8, 90), hl(40, 46, 70)])
    assert [clip.stack for clip in videos(window)] == [stage.layout_shown.stack] * 2
    assert stage.layout_shown.stack is not None


def test_add_in_a_wide_project_changes_nothing(qtbot, make_window, tmp_path):
    window = make_window(SpeakingFinder())
    window.workspace.new_project("Vídeo", FrameRate.FPS_30, Resolution.FULL_HD)
    (tmp_path / "live.mp4").write_bytes(b"x")
    window.import_paths([tmp_path / "live.mp4"])
    qtbot.waitUntil(lambda: len(window.workspace.document.project.media) == 1, timeout=WAIT_MS)
    media = window.workspace.document.project.media[0]
    window.highlights.select_media(media.media_id)
    window.highlights.add([hl(2, 8, 90)])
    (clip,) = videos(window)
    assert (clip.stack, clip.zoom.base, clip.focus_x.base) == (None, 100, 500)


def test_opening_the_highlights_brings_the_side_panels_back(window):
    window.framing.stage.wide_button.click()
    assert window.editor_screen.left_tabs.isHidden()
    window._open_highlights(window.workspace.document.project.media[0].media_id)
    assert not window.editor_screen.left_tabs.isHidden()
    assert not window.framing.stage.wide_button.isChecked()


def test_pulling_past_the_height_shows_more_with_a_blurred_background(qtbot, window, prompts):
    make_clip(qtbot, window, prompts)
    stage = window.framing.stage
    view, box = stage.source_view, stage.source_view.box("bottom")
    drag(view, box.bottomRight(), box.width() * 0.8, 0)
    first = videos(window)[0]
    assert first.blur_background and 165 <= first.zoom.base <= 185
    wide = view.box("bottom")
    assert wide.width() == pytest.approx(box.width() * 1.8, rel=0.02)
    assert wide.height() == pytest.approx(view.picture_rect.height(), abs=1)
    image = QImage(192, 108, QImage.Format.Format_RGB32)
    image.fill(QColor("red"))
    stage.set_picture(image)
    result = stage.result_view
    assert result.exact is None
    shot, area = result.grab().toImage(), result.canvas_rect
    ratio = shot.width() / result.width()
    above = shot.pixelColor(round(area.center().x() * ratio), round((area.y() + 8) * ratio))
    assert above.red() > 200  # sem o fundo seria preto
    drag(view, wide.center(), 20, 0)  # mover não muda o tamanho nem tira o fundo
    assert videos(window)[0].blur_background and videos(window)[0].zoom.base == first.zoom.base
    now = view.box("bottom")
    drag(view, now.bottomRight(), -now.width() * 0.45, 0)
    assert not videos(window)[0].blur_background and videos(window)[0].zoom.base == 317


def test_the_choice_of_black_bars_in_the_clip_panel_is_kept(qtbot, window, prompts):
    make_clip(qtbot, window, prompts)
    view = window.framing.stage.source_view
    box = view.box("bottom")
    drag(view, box.bottomRight(), box.width() * 0.8, 0)
    clip = videos(window)[0]
    window.editor_screen.timeline_panel.view.select(clip.clip_id)
    framing = window.editor_screen.inspector.framing
    qtbot.waitUntil(framing.blur_box.isChecked, timeout=WAIT_MS)
    framing.blur_box.click()
    assert not videos(window)[0].blur_background
    qtbot.waitUntil(lambda: not window.framing.stage.layout_shown.blur_background, timeout=WAIT_MS)
    drag(view, view.box("bottom").center(), 15, 0)
    assert not videos(window)[0].blur_background
    window.framing.stage.stack_button.click()
    qtbot.waitUntil(lambda: not framing.blur_box.isEnabled(), timeout=WAIT_MS)


def test_pulling_a_clip_that_came_in_with_black_bars_blurs_them(qtbot, window):
    media = window.workspace.document.project.media[0]
    window.workspace.run_timeline(AddMediaToTimeline(media.media_id, duration=60))
    qtbot.waitUntil(lambda: window.framing._clip_id is not None, timeout=WAIT_MS)
    before = videos(window)[0]
    assert (before.zoom.base, before.blur_background) == (100, False)
    view = window.framing.stage.source_view
    box = view.box("bottom")
    assert box.width() == pytest.approx(view.picture_rect.width(), abs=1)
    drag(view, box.bottomRight(), -box.width() * 0.44, 0)
    after = videos(window)[0]
    assert after.blur_background and after.zoom.base == pytest.approx(178, abs=4)
    window.workspace.undo()
    assert videos(window)[0] == before
