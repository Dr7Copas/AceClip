"""Achar silêncios nas trilhas escolhidas e montar a edição (sem FFmpeg)."""

from fractions import Fraction
from uuid import uuid4

import pytest
from tests.unit.domain.test_timeline import media, project, run

from app.application.commands.timeline import AddMediaToTimeline, SetSpeed
from app.application.use_cases.silence_cut import (
    audio_track_options,
    find_silent_ranges,
    level_keys,
    plan_range_cut,
)
from app.domain.captions import Caption, captions_on_timeline
from app.domain.errors import DomainValidationError
from app.domain.overlays import Overlay, OverlayKind, new_overlay_id
from app.domain.project import Marker, new_marker_id
from app.domain.silence import SilenceSettings, silent_gaps, sound_intervals

EXACT = SilenceSettings(-35, 500, 0)
LOUD, QUIET = b"\xc8", b"\x05"  # cerca de -10 dB e -47 dB


def levels(*parts):
    """(segundos, tem som?)…"""
    return b"".join((LOUD if loud else QUIET) * round(seconds * 100) for seconds, loud in parts)


@pytest.fixture
def two_tracks():
    source = media(10, audio_tracks=2)
    target = project(source)
    run(target, AddMediaToTimeline(source.media_id, start=0))
    options = audio_track_options(target.timeline)
    return target, source, [o.track_id for o in options]


def find(target, data, ids, settings=EXACT, within=None):
    return find_silent_ranges(target.timeline, target.frame_rate, data, ids, settings, within)


def test_only_the_chosen_tracks_decide(two_tracks):
    target, source, (game, mic) = two_tracks
    data = {
        (source.media_id, 1): levels((4, True), (2, False), (4, True)),
        (source.media_id, 2): levels((2, True), (3, False), (5, True)),
    }
    assert level_keys(target.timeline, [mic]) == {(source.media_id, 2)}
    assert find(target, data, [game]) == ((120, 180),)
    assert find(target, data, [mic]) == ((60, 150),)
    assert find(target, data, [game, mic]) == ((120, 150),)  # silêncio nas duas
    assert find(target, data, [mic], within=(100, 120)) == ((100, 120),)


def test_minimum_margin_and_edges(two_tracks):
    target, source, (game, _mic) = two_tracks
    data = {(source.media_id, 1): levels((1, False), (2, True), (0.4, False), (3, True),
                                        (1, False), (1, True), (1.6, False))}  # fmt: skip
    settings = SilenceSettings(-35, 500, 200)
    # começo e fim: folga só do lado da fala; a pausa de 0,4 s fica
    assert find(target, data, [game], settings) == ((0, 24), (198, 216), (258, 300))


def test_empty_timeline_space_is_not_silence_and_speed_counts():
    source = media(10)
    target = project(source)
    run(target, AddMediaToTimeline(source.media_id, start=90))
    clip = next(iter(target.timeline.clips()))
    run(target, SetSpeed(clip.clip_id, Fraction(2)))
    ids = [o.track_id for o in audio_track_options(target.timeline)]
    data = {(source.media_id, 1): levels((4, True), (2, False), (4, True))}
    assert find(target, data, ids) == ((90 + 60, 90 + 90),)


def test_threshold_clicks_and_joined_words():
    data = levels((1, False), (0.05, True), (1, False), (0.5, True), (0.1, False), (0.5, True))
    assert sound_intervals(data, -35, 100) == [(2.05, 3.15)]  # clique fora, palavras juntas
    assert sound_intervals(data, -15, 100) == [(2.05, 3.15)]
    assert sound_intervals(bytes([150]) * 100, -15, 100) == []  # cerca de -20 dB
    assert sound_intervals(bytes([150]) * 100, -35, 100) == [(0.0, 1.0)]
    assert silent_gaps([], [], 1, 0) == [] and silent_gaps([(0, 9)], [], 1, 1) == [(0, 9)]
    with pytest.raises(DomainValidationError):
        SilenceSettings(-60)


def test_markers_overlays_and_captions_follow_the_cut(two_tracks):
    target, source, _ids = two_tracks
    for frame in (10, 110, 200):
        target.add_marker(Marker(new_marker_id(), frame, "m"))
    texts = [Overlay(new_overlay_id(), OverlayKind.TEXT, a, b, text="oi")
             for a, b in ((50, 130), (105, 140), (200, 300))]  # fmt: skip
    target.set_overlays(tuple(texts))
    target.replace_captions(
        {source.media_id},
        (
            _caption(source.media_id, 1000, 2000, "antes"),
            _caption(source.media_id, 6000, 7000, "depois"),
        ),
    )
    plan = plan_range_cut(target, [(100, 150)])
    target.restore(plan.applied_to(target.state()))
    assert [m.frame for m in target.markers] == [10, 100, 150]
    assert [(o.start, o.end) for o in target.overlays] == [(50, 100), (150, 250)]
    assert (plan.lost_overlays, plan.removed_frames) == (1, 50)
    placed = list(captions_on_timeline(target.timeline, target.captions, target.frame_rate))
    assert [(p.caption.text, p.start) for p in placed] == [("antes", 30), ("depois", 130)]


def _caption(media_id, start, end, text):
    return Caption(str(uuid4()), media_id, start, end, text)
