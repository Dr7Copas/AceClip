"""Cortes levados até a batida: rolam para os dois lados, com tudo o que está vinculado."""

import time
from dataclasses import replace
from fractions import Fraction

import pytest
from tests.unit.domain.test_timeline import media, project, run

from app.application.commands.timeline import (
    AddAudioAtCursor,
    AddMediaToTimeline,
    SetSpeed,
    SetTrackFlags,
    SetTransition,
    SplitClip,
)
from app.application.use_cases.beat_cuts import plan_beat_cuts
from app.domain.errors import DomainValidationError
from app.domain.timeline import (
    Timeline,
    TimelineError,
    TrackKind,
    Transition,
    TransitionKind,
    validate_against_media,
)


def videos(target):
    return next(t for t in target.timeline.tracks if t.kind is TrackKind.VIDEO).clips


def audios(target):
    return next(t for t in target.timeline.tracks if t.kind is TrackKind.AUDIO).clips


def cut_at(*frames, seconds=10):
    source = media(seconds)
    target = project(source)
    run(target, AddMediaToTimeline(source.media_id, start=0))
    for frame in frames:
        run(target, SplitClip(videos(target)[-1].clip_id, frame))
    return target


def fit(target, beats, distance_ms=1000):
    track = next(t for t in target.timeline.tracks if t.kind is TrackKind.VIDEO)
    result = plan_beat_cuts(target, beats, track.track_id, distance_ms)
    validate_against_media(result.timeline, target.media_by_id, target.frame_rate)
    return result


def edges(result):
    return [(c.start, c.end) for c in videos(result)]


def test_cuts_roll_both_ways_with_the_linked_sound_and_the_same_length():
    target = cut_at(90, 200)
    result = fit(target, (0, 100, 185, 260))
    assert edges(result) == [(0, 100), (100, 185), (185, 300)]
    assert (result.moved, result.far, result.stuck) == (2, 0, 0)
    assert result.ranges == ((90, 100), (185, 200))
    assert result.timeline.duration == target.timeline.duration
    for video, audio in zip(videos(result), audios(result), strict=True):
        assert (video.start, video.end, video.source_in) == (
            audio.start, audio.end, audio.source_in,
        )  # fmt: skip
        # a mesma gravação contínua: a imagem de cada quadro não muda
        assert video.source_in == Fraction(video.start, 30)
    target.set_timeline(result.timeline)
    again = fit(target, (0, 100, 185, 260))
    assert (again.moved, again.already) == (0, 2) and again.timeline is target.timeline


def test_speed_is_respected():
    target = cut_at(90)
    run(target, SetSpeed(videos(target)[1].clip_id, Fraction(2)))
    result = fit(target, (100,))
    assert videos(result)[1].source_in == 3 + Fraction(10, 30) * 2


def test_no_spare_source_or_distance_leaves_the_cut_where_it_was():
    first, second = media(3), media(3, name="outro.mp4")
    target = project(first, second)
    run(target, AddMediaToTimeline(first.media_id, start=0))
    run(target, AddMediaToTimeline(second.media_id, start=90))
    for beat in (95, 85):  # o primeiro não tem mais fim; o segundo não tem mais começo
        result = fit(target, (beat,))
        assert (result.moved, result.stuck) == (0, 1) and result.timeline == target.timeline
    assert fit(target, (130,), 1000).far == 1
    assert fit(target, ()).far == 1


def test_two_cuts_never_take_the_same_beat():
    result = fit(cut_at(90, 104), (100,))
    assert edges(result) == [(0, 90), (90, 100), (100, 300)]
    assert (result.moved, result.far) == (1, 1)


def test_a_clip_never_gets_too_short():
    result = fit(cut_at(90, 120), (118, 119))
    assert result.stuck == 1 and result.moved == 1
    assert all(end - start >= 3 for start, end in edges(result))


def test_transition_stays_on_the_cut_or_blocks_it():
    target = cut_at(90)
    fade = Transition(TransitionKind.FADE, 20)
    run(target, SetTransition(videos(target)[0].clip_id, fade))
    result = fit(target, (100,))
    assert videos(result)[0].transition_out == fade and edges(result)[0] == (0, 100)
    assert fit(target, (5,), 5000).stuck == 1  # a transição não caberia no primeiro clipe


def test_other_tracks_are_never_overlapped_or_opened():
    target = cut_at(90)
    *_, second = audios(target)
    # o som do segundo clipe, solto do vídeo
    tracks = tuple(
        replace(t, clips=tuple(replace(c, link_id=None) if c == second else c for c in t.clips))
        for t in target.timeline.tracks
    )
    target.set_timeline(Timeline(tracks))
    for beat in (80, 100):
        result = fit(target, (beat,))
        assert result.stuck == 1 and result.timeline == target.timeline


def test_music_stays_still_and_a_locked_track_is_explained():
    target = cut_at(90)
    song = media(10, video=False, name="musica.mp3")
    target.add_media(song)
    run(target, AddAudioAtCursor(song.media_id, 0))
    music = [c for c in target.timeline.clips() if c.media_id == song.media_id]
    result = fit(target, (100,))
    assert [c for c in result.timeline.clips() if c.media_id == song.media_id] == music
    track = next(t for t in target.timeline.tracks if t.kind is TrackKind.VIDEO)
    run(target, SetTrackFlags(track.track_id, locked=True))
    with pytest.raises(TimelineError, match="travada"):
        fit(target, (100,))
    with pytest.raises(DomainValidationError):
        fit(target, (100,), 0)


def test_hundreds_of_cuts_are_quick():
    target = cut_at(*range(40, 12_000, 30), seconds=400)
    begin = time.perf_counter()
    result = fit(target, range(0, 12_000, 13))
    assert result.moved + result.already + result.far + result.stuck == 399
    assert time.perf_counter() - begin < 2
