"""Cortes rápidos: tempo no vídeo principal, só o clipe nas outras trilhas."""

from dataclasses import replace
from pathlib import Path

import pytest
from tests.unit.domain.test_timeline import media, project, run

from app.application.commands.timeline import AddAudioAtCursor, AddMediaToTimeline, SetTrackFlags
from app.application.use_cases.quick_cut import QuickCutKind, plan_quick_cut, quick_cut_target
from app.domain.overlays import Overlay, OverlayKind, new_overlay_id
from app.domain.project import Marker, new_marker_id
from app.domain.timeline import Timeline, TimelineError, Track, TrackKind, new_id

LEFT, RIGHT, WHOLE = QuickCutKind


def spans(target):
    return [[(c.start, c.end) for c in t.clips] for t in target.timeline.tracks]


def cut(target, clip, kind, frame=0):
    result = plan_quick_cut(target, clip.clip_id, kind, frame)
    target.restore(result.change(target.state()))
    return result


@pytest.fixture
def two_clips():
    """Dois clipes de 5 s (150 quadros), com som vinculado."""
    source = media(5)
    target = project(source)
    run(target, AddMediaToTimeline(source.media_id))
    run(target, AddMediaToTimeline(source.media_id))
    return target


def clip_at(target, track, index=0):
    return target.timeline.tracks[track].clips[index]


@pytest.mark.parametrize(
    ("kind", "expected", "playhead"),
    [
        (LEFT, [(0, 150), (150, 250)], 150),
        (RIGHT, [(0, 150), (150, 200)], 200),
        (WHOLE, [(0, 150)], 150),
    ],
)
@pytest.mark.parametrize("track", [0, 1])  # a imagem ou o som dela: dá no mesmo
def test_main_video_and_its_sound_close_the_gap(two_clips, kind, expected, playhead, track):
    result = cut(two_clips, clip_at(two_clips, track, 1), kind, 200)
    assert spans(two_clips) == [expected, expected] and result.playhead == playhead
    assert result.closed is not None


def test_left_keeps_the_frame_that_was_under_the_cursor(two_clips):
    cut(two_clips, clip_at(two_clips, 0), LEFT, 60)
    first = clip_at(two_clips, 0)
    assert (first.start, first.source_in) == (0, 2)  # 60 quadros a 30 fps
    assert clip_at(two_clips, 0, 1).start == 90


def test_markers_and_overlays_follow(two_clips):
    two_clips.add_marker(Marker(new_marker_id(), 200, "x"))
    two_clips.set_overlays((Overlay(new_overlay_id(), OverlayKind.IMAGE, 180, 220,
                                    image=Path("a.png")),))  # fmt: skip
    cut(two_clips, clip_at(two_clips, 0), LEFT, 60)
    assert two_clips.markers[0].frame == 140
    assert (two_clips.overlays[0].start, two_clips.overlays[0].end) == (120, 160)


def with_video_above(target):
    """Um vídeo por cima (V2), de 30 a 90."""
    base = clip_at(target, 0)
    above = replace(base, clip_id=new_id(), link_id=None, start=30, duration=60)
    tracks = (*target.timeline.tracks, Track(new_id(), TrackKind.VIDEO, clips=(above,)))
    target.set_timeline(Timeline(tracks))
    return above


def test_a_clip_above_another_video_changes_alone(two_clips):
    above = with_video_above(two_clips)
    before = spans(two_clips)[:2]
    result = cut(two_clips, above, LEFT, 50)
    assert spans(two_clips) == [*before, [(50, 90)]]
    assert result.closed is None and result.playhead == 50
    cut(two_clips, clip_at(two_clips, 2), WHOLE)
    assert spans(two_clips)[:2] == before


def test_cutting_the_main_video_takes_the_one_above_along(two_clips):
    with_video_above(two_clips)
    cut(two_clips, clip_at(two_clips, 0), LEFT, 50)
    assert spans(two_clips)[2] == [(0, 40)]


def test_loose_music_changes_alone_and_stays_whole_under_a_video_cut(two_clips):
    song = media(8, video=False, name="musica.mp3")
    two_clips.add_media(song)
    run(two_clips, AddAudioAtCursor(song.media_id, 0))
    before = spans(two_clips)[:2]
    music = clip_at(two_clips, 2)
    assert cut(two_clips, music, RIGHT, 100).closed is None
    assert spans(two_clips) == [*before, [(0, 100)]]
    cut(two_clips, clip_at(two_clips, 0), LEFT, 60)
    assert spans(two_clips)[2] == [(0, 100)]


def test_the_target_is_the_selected_clip_then_the_main_video(two_clips):
    above = with_video_above(two_clips)
    timeline = two_clips.timeline
    assert quick_cut_target(timeline, 50, None).clip_id == clip_at(two_clips, 0).clip_id
    assert quick_cut_target(timeline, 50, above.clip_id).clip_id == above.clip_id
    # selecionado, mas o cursor está fora dele
    assert quick_cut_target(timeline, 100, above.clip_id).clip_id == clip_at(two_clips, 0).clip_id
    assert quick_cut_target(timeline, 0, None) is None
    assert quick_cut_target(timeline, 150, None) is None  # bem no corte


def test_edges_and_locked_tracks_are_refused_without_changes(two_clips):
    before = two_clips.state()
    for frame in (0, 150, 400):
        with pytest.raises(TimelineError, match="cursor"):
            cut(two_clips, clip_at(two_clips, 0), LEFT, frame)
    run(two_clips, SetTrackFlags(two_clips.timeline.tracks[1].track_id, locked=True))
    locked = two_clips.state()
    with pytest.raises(TimelineError, match="A1 está travada"):
        cut(two_clips, clip_at(two_clips, 0), WHOLE)
    assert two_clips.state() == locked != before
