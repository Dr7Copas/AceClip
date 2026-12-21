from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt

from app.application.commands.timeline import (
    AddMediaToTimeline,
    DeleteClip,
    MoveClip,
    SplitClip,
    TrimClipEnd,
    TrimClipStart,
    execute,
)
from app.domain.media import (
    AudioStreamInfo,
    MediaFingerprint,
    MediaInfo,
    MediaSource,
    VideoStreamInfo,
    new_media_id,
)
from app.domain.project import AceClipProject, Marker, new_marker_id
from app.ui.timeline import TimelinePanel
from app.ui.timeline.geometry import HEADER_WIDTH, RULER_HEIGHT, TRACK_HEIGHT, TimelineGeometry

pytestmark = pytest.mark.ui


def make_project(clips=1):
    project = AceClipProject.create("P", clock=lambda: datetime(2026, 12, 14, tzinfo=UTC))
    source = MediaSource(
        new_media_id(),
        Path(r"C:\m\jogo.mp4"),
        MediaFingerprint(1, 1),
        MediaInfo(
            Fraction(10),
            VideoStreamInfo(0, "h264", 1920, 1080),
            (AudioStreamInfo(1, "aac", 48000, 2, "Jogo"),),
        ),
    )
    project.add_media(source)
    for _ in range(clips):
        execute(project, AddMediaToTimeline(source.media_id, duration=100))
    return project


@pytest.fixture
def panel(qtbot):
    panel = TimelinePanel()
    qtbot.addWidget(panel)
    panel.resize(900, 300)
    panel.show()
    return panel


@pytest.fixture
def commands(panel):
    """Registra os comandos e os aplica, como faz o Workspace."""
    received = []

    def apply(command):
        received.append(command)
        execute(panel.view._project, command)
        panel.show_project(panel.view._project)

    panel.command_requested.connect(apply)
    return received


def video_clips(project):
    return project.timeline.tracks[0].clips


def point(panel, frame, row=0, dx=0):
    x = panel.view.geometry_model.x_of(frame) + dx
    return QPoint(x, RULER_HEIGHT + row * TRACK_HEIGHT + TRACK_HEIGHT // 2)


def drag(qtbot, panel, start, end):
    view = panel.view
    qtbot.mousePress(view, Qt.MouseButton.LeftButton, pos=start)
    qtbot.mouseMove(view, end)
    qtbot.mouseRelease(view, Qt.MouseButton.LeftButton, pos=end)


def test_geometry_round_trip_and_limits():
    geometry = TimelineGeometry(0.5)
    assert geometry.x_of(0) == HEADER_WIDTH
    assert geometry.frame_at(geometry.x_of(300)) == 300
    assert geometry.frame_at(0) == 0
    assert geometry.zoomed(100, 0).pixels_per_frame == 24.0
    assert geometry.zoomed(-100, 0).pixels_per_frame == 0.01
    # uma hora a 30 fps não pode estourar a largura máxima de um widget
    assert geometry.zoomed(100, 108_000).x_of(108_000) <= 1_000_000 + HEADER_WIDTH
    assert geometry.tick_step(30) >= 30


def test_click_selects_clip_and_highlights_partner(qtbot, panel):
    project = make_project()
    panel.show_project(project)

    qtbot.mouseClick(panel.view, Qt.MouseButton.LeftButton, pos=point(panel, 50))

    assert panel.view.selected_id == video_clips(project)[0].clip_id
    assert len(panel.view._linked_to_selection()) == 2
    assert panel.delete_button.isEnabled()


def test_click_on_ruler_moves_playhead_clamped_to_duration(qtbot, panel):
    panel.show_project(make_project())

    qtbot.mouseClick(panel.view, Qt.MouseButton.LeftButton, pos=QPoint(HEADER_WIDTH + 20, 5))
    assert panel.view.playhead == 40
    assert panel.position_label.text() == "0:01,33 · quadro 40"

    qtbot.mouseClick(panel.view, Qt.MouseButton.LeftButton, pos=QPoint(800, 5))
    assert panel.view.playhead == 100


def test_drag_body_moves_clip_and_partner(qtbot, panel, commands):
    project = make_project()
    panel.show_project(project)

    drag(qtbot, panel, point(panel, 50), point(panel, 110))

    assert isinstance(commands[0], MoveClip)
    assert [c.start for c in project.timeline.clips()] == [60, 60]


def test_small_jitter_is_a_click_not_a_move(qtbot, panel, commands):
    panel.show_project(make_project())

    drag(qtbot, panel, point(panel, 50), point(panel, 50, dx=2))

    assert commands == []


@pytest.mark.parametrize(
    ("grab", "release", "command", "expected"),
    [
        ((0, 2), 30, TrimClipStart, (30, 70)),
        ((100, -3), 60, TrimClipEnd, (0, 60)),
    ],
)
def test_drag_edges_trims(qtbot, panel, commands, grab, release, command, expected):
    project = make_project()
    panel.show_project(project)
    start = point(panel, grab[0], dx=grab[1])

    drag(qtbot, panel, start, point(panel, release, dx=grab[1]))

    assert isinstance(commands[0], command)
    clip = video_clips(project)[0]
    assert (clip.start, clip.duration) == expected


def test_preview_shows_domain_result_without_changing_project(qtbot, panel):
    project = make_project()
    panel.show_project(project)
    before = project.timeline
    view = panel.view

    qtbot.mousePress(view, Qt.MouseButton.LeftButton, pos=point(panel, 100, dx=-3))
    qtbot.mouseMove(view, point(panel, 900))

    assert view._preview.tracks[0].clips[0].duration == 300  # limitado à mídia
    assert project.timeline is before
    qtbot.keyClick(view, Qt.Key.Key_Escape)
    qtbot.mouseRelease(view, Qt.MouseButton.LeftButton, pos=point(panel, 900))
    assert view._preview is None and project.timeline is before


def test_overlapping_move_is_marked_and_reported_to_owner(qtbot, panel):
    project = make_project(clips=2)
    panel.show_project(project)
    received = []
    panel.command_requested.connect(received.append)
    view = panel.view

    qtbot.mousePress(view, Qt.MouseButton.LeftButton, pos=point(panel, 150))
    qtbot.mouseMove(view, point(panel, 100))

    assert view._invalid_rect is not None and view._preview is None
    qtbot.mouseRelease(view, Qt.MouseButton.LeftButton, pos=point(panel, 100))
    assert received == []  # o clipe volta ao lugar, sem janela de erro
    assert "sobrepõem" in panel.hint_label.text()


def test_split_at_playhead_with_key_and_delete(qtbot, panel, commands):
    project = make_project()
    panel.show_project(project)
    assert not panel.split_button.isEnabled()
    panel.view.set_playhead(40)
    assert panel.split_button.isEnabled()

    qtbot.keyClick(panel.view, Qt.Key.Key_S)

    assert isinstance(commands[0], SplitClip)
    assert [c.duration for c in video_clips(project)] == [40, 60]

    qtbot.mouseClick(panel.view, Qt.MouseButton.LeftButton, pos=point(panel, 70))
    qtbot.keyClick(panel.view, Qt.Key.Key_Delete)

    assert isinstance(commands[1], DeleteClip)
    assert [c.duration for c in video_clips(project)] == [40]
    assert panel.view.selected_id is None
    assert panel.view.playhead == 40


def test_arrow_keys_and_zoom(qtbot, panel):
    panel.show_project(make_project())
    view = panel.view

    qtbot.keyClick(view, Qt.Key.Key_End)
    qtbot.keyClick(view, Qt.Key.Key_Left, Qt.KeyboardModifier.ShiftModifier)
    assert view.playhead == 90
    qtbot.keyClick(view, Qt.Key.Key_Home)
    assert view.playhead == 0

    before = view.geometry_model.pixels_per_frame
    panel.zoom_in_button.click()
    assert view.geometry_model.pixels_per_frame > before


def test_paint_with_many_clips_and_empty_project(qtbot, panel):
    panel.show_project(make_project(clips=20))
    assert not panel.view.grab().isNull()
    panel.show_project(None)
    assert not panel.view.grab().isNull()
    assert panel.hint_label.text()


def test_long_timeline_fits_the_view_when_it_first_appears(qtbot, panel):
    project = make_project(clips=30)  # 3000 quadros não cabem em 900 px no zoom padrão

    panel.show_project(project)

    view = panel.view
    assert view.geometry_model.x_of(view.duration) <= panel.scroll.viewport().width()


def test_track_names_follow_horizontal_scroll(qtbot, panel):
    project = make_project(clips=3)
    panel.show_project(project)
    for _ in range(6):
        panel.zoom_in_button.click()
    assert panel.view.track_names() == ["V1", "A1"]

    bar = panel.scroll.horizontalScrollBar()
    bar.setValue(bar.maximum())

    assert panel.view.header_left == bar.value() > 100
    # clicar sobre o nome da trilha não seleciona o clipe que está por baixo
    qtbot.mouseClick(
        panel.view,
        Qt.MouseButton.LeftButton,
        pos=QPoint(panel.view.header_left + 10, RULER_HEIGHT + TRACK_HEIGHT // 2),
    )
    assert panel.view.selected_id is None


# --- encaixe -------------------------------------------------------------------------


def two_apart():
    """Dois clipes de 100 quadros: um em 0, outro em 300."""
    project = make_project(clips=1)
    source = project.media[0]
    execute(project, AddMediaToTimeline(source.media_id, start=300, duration=100))
    return project


def test_drag_near_a_neighbour_snaps_exactly_and_shows_the_guide(qtbot, panel, commands):
    project = two_apart()
    panel.show_project(project)
    view = panel.view
    # 0,5 px/quadro: soltar a 6 px (12 quadros) da borda ainda encaixa
    start = point(panel, 350)
    release = point(panel, 150, dx=6)

    qtbot.mousePress(view, Qt.MouseButton.LeftButton, pos=start)
    qtbot.mouseMove(view, release)
    assert view._snap_point == 100
    assert not view.grab().isNull()
    qtbot.mouseRelease(view, Qt.MouseButton.LeftButton, pos=release)

    assert [c.start for c in video_clips(project)] == [0, 100]  # encostado, sem vão
    assert len(commands) == 1
    assert view._snap_point is None


@pytest.mark.parametrize("disable", ["button", "alt"])
def test_snapping_can_be_turned_off(qtbot, panel, commands, disable):
    project = two_apart()
    panel.show_project(project)
    view = panel.view
    modifier = Qt.KeyboardModifier.NoModifier
    if disable == "button":
        panel.snap_button.click()
        assert not view.snapping_enabled
    else:
        modifier = Qt.KeyboardModifier.AltModifier
    release = point(panel, 150, dx=6)

    qtbot.mousePress(view, Qt.MouseButton.LeftButton, modifier, point(panel, 350))
    qtbot.mouseMove(view, release)
    qtbot.mouseRelease(view, Qt.MouseButton.LeftButton, modifier, release)

    assert video_clips(project)[1].start == 112


def test_trim_edge_snaps_to_the_playhead(qtbot, panel, commands):
    project = make_project()
    panel.show_project(project)
    panel.view.set_playhead(60)

    drag(qtbot, panel, point(panel, 100, dx=-3), point(panel, 60, dx=3))

    assert video_clips(project)[0].end == 60


def test_no_guide_when_the_domain_limits_the_value(qtbot, panel):
    project = make_project()  # mídia de 300 quadros, clipe de 100
    panel.show_project(project)
    view = panel.view
    view.set_playhead(100)
    view.geometry_model = view.geometry_model.__class__(0.5)

    qtbot.mousePress(view, Qt.MouseButton.LeftButton, pos=point(panel, 100, dx=-3))
    qtbot.mouseMove(view, point(panel, 700))

    assert view._snap_point is None


# --- trilhas e marcadores ----------------------------------------------------------------


def test_header_buttons_toggle_track_flags(qtbot, panel, commands):
    project = make_project()
    panel.show_project(project)
    view = panel.view

    def click(row, name):
        rect = view.header_buttons(row, view.tracks_in_display_order()[row])[name]
        qtbot.mouseClick(view, Qt.MouseButton.LeftButton, pos=rect.center())

    click(0, "hidden")
    click(1, "muted")
    click(1, "locked")

    video_track, audio_track = project.timeline.tracks
    assert video_track.hidden and audio_track.muted and audio_track.locked
    assert [type(c).__name__ for c in commands] == ["SetTrackFlags"] * 3
    click(0, "hidden")
    assert not project.timeline.tracks[0].hidden
    assert view.tooltip_at(view.header_buttons(0, video_track)["hidden"].center())
    assert not view.grab().isNull()


def test_marker_flag_click_moves_playhead_and_menu_emits(qtbot, panel):
    project = make_project()
    project.add_marker(Marker(new_marker_id(), 60, "Ação"))
    panel.show_project(project)
    view = panel.view
    marker = project.markers[0]
    position = view._marker_rect(marker).center()

    qtbot.mouseClick(view, Qt.MouseButton.LeftButton, pos=position)

    assert view.playhead == 60
    assert view.tooltip_at(position) == "Ação"
    seen = []
    view.marker_remove_requested.connect(seen.append)
    view.marker_color_requested.connect(lambda i, c: seen.append((i, c)))
    menu = view.marker_menu(marker)
    actions = {a.text(): a for a in menu.actions()}
    actions["Remover marcador"].trigger()
    actions["Cor"].menu().actions()[2].trigger()
    assert seen == [marker.marker_id, (marker.marker_id, "#4aa3d9")]


def test_m_key_and_marker_snapping(qtbot, panel, commands):
    project = two_apart()
    project.add_marker(Marker(new_marker_id(), 180, ""))
    panel.show_project(project)
    requested = []
    panel.view.marker_requested.connect(requested.append)
    panel.view.set_playhead(40)

    qtbot.keyClick(panel.view, Qt.Key.Key_M)
    assert requested == [40]

    panel.view.set_playhead(0)
    drag(qtbot, panel, point(panel, 350), point(panel, 230, dx=4))  # início perto de 180
    assert video_clips(project)[1].start == 180


def test_drag_snaps_to_beats_of_other_clips_but_not_its_own(qtbot, panel, commands):
    project = make_project(clips=1)  # vídeo e áudio vinculados, 0 a 100
    panel.show_project(project)
    view = panel.view
    audio = project.timeline.tracks[1].clips[0]
    view.set_beats({"outra-musica": (40, 80, 120, 160, 200)})  # 20 px entre batidas
    drag(qtbot, panel, point(panel, 50), point(panel, 108))  # fim em 158, a 2 quadros
    assert video_clips(project)[0].start == 60  # fim exatamente na batida 160

    view.set_beats({audio.clip_id: (220,)})  # batida do próprio grupo arrastado
    drag(qtbot, panel, point(panel, 110), point(panel, 168))  # fim em 218
    assert video_clips(project)[0].start == 118  # não grudou em 220
    assert len(commands) == 2
