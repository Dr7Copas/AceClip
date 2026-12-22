"""Corte que fecha o espaço: sincronia, música, travas, transições e muitos cortes."""

import time
from dataclasses import replace
from fractions import Fraction

import pytest
from tests.unit.domain.test_timeline import check_invariants, media, project, run

from app.application.commands.timeline import (
    AddAudioAtCursor,
    AddMediaToTimeline,
    SetFades,
    SetSpeed,
    SetTransition,
    SplitClip,
)
from app.domain.frame_rate import FrameRate
from app.domain.timeline import TimelineError, TrackKind, Transition, TransitionKind
from app.domain.timeline.ripple import RemovedRanges, remove_ranges, track_name
from app.domain.timing import frames_to_seconds


def recording(duration=20, frame_rate=FrameRate.FPS_30, **kwargs):
    source = media(duration, **kwargs)
    target = project(source, frame_rate=frame_rate)
    run(target, AddMediaToTimeline(source.media_id, start=0))
    return target, source


def cut(target, *ranges, cut_tracks=(), soften=False):
    result = remove_ranges(
        target.timeline, RemovedRanges(ranges), target.frame_rate, cut_tracks, soften=soften
    )
    target.set_timeline(result.timeline)
    check_invariants(target)
    return result


def track(target, kind, index=0):
    return [t for t in target.timeline.tracks if t.kind is kind][index]


def spans(target, kind, index=0):
    return [(c.start, c.duration) for c in track(target, kind, index).clips]


def test_positions_and_kept_pieces():
    removed = RemovedRanges([(50, 60), (10, 20), (15, 30)])  # fora de ordem e sobrepostos
    assert removed.ranges == ((10, 30), (50, 60)) and removed.total == 30
    assert [removed.new_position(f) for f in (0, 10, 25, 30, 49, 55, 60, 100)] == [
        0, 10, 10, 10, 29, 30, 30, 70,
    ]  # fmt: skip
    assert removed.kept(0, 100) == [(0, 10), (30, 50), (60, 100)]
    assert removed.kept(12, 28) == [] and removed.kept(20, 55) == [(30, 50)]
    with pytest.raises(TimelineError):
        RemovedRanges([(5, 5)])


@pytest.mark.parametrize("rate", [FrameRate.FPS_30, FrameRate.NTSC_29_97])
def test_every_kept_frame_shows_the_same_source_moment(rate):
    target, _source = recording(audio_tracks=2, frame_rate=rate)
    before = track(target, TrackKind.VIDEO).clips[0]
    removed = RemovedRanges([(30, 90), (200, 231)])
    cut(target, (30, 90), (200, 231))
    for index in (0, 1):  # as duas faixas de som cortadas junto com o vídeo
        assert spans(target, TrackKind.AUDIO, index) == spans(target, TrackKind.VIDEO)
    for piece in track(target, TrackKind.VIDEO).clips:
        old = next(f for f in range(before.duration) if removed.new_position(f) == piece.start
                   and removed.kept(f, f + 1))  # fmt: skip
        assert piece.source_in == frames_to_seconds(old, rate)
    assert target.timeline.duration == before.duration - 91


def test_speed_is_respected():
    target, _ = recording()
    clip = track(target, TrackKind.VIDEO).clips[0]
    run(target, SetSpeed(clip.clip_id, Fraction(2)))
    cut(target, (30, 60))
    assert track(target, TrackKind.VIDEO).clips[1].source_in == 4  # quadro 60 a 2x


def test_music_stays_whole_and_ends_with_the_video():
    target, _ = recording()  # 600 quadros
    music = media(60, video=False, name="musica.mp3")
    target.add_media(music)
    run(target, AddAudioAtCursor(music.media_id, 0))
    cut(target, (100, 200), (300, 350))
    assert spans(target, TrackKind.VIDEO) == [(0, 100), (100, 100), (200, 250)]
    (whole,) = track(target, TrackKind.AUDIO, 1).clips
    # a música tocava 60 s e passava do vídeo; continua inteira e perde só o que foi tirado
    assert (whole.start, whole.source_in, whole.duration) == (0, 0, 1800 - 150)


def test_loose_audio_follows_its_start_and_can_be_cut_when_asked():
    target, _ = recording()
    voice = media(20, video=False, name="mic.wav")
    target.add_media(voice)
    run(target, AddAudioAtCursor(voice.media_id, 0))
    loose = track(target, TrackKind.AUDIO, 1)
    snapshot = target.state()
    cut(target, (100, 200), cut_tracks=[loose.track_id])
    assert spans(target, TrackKind.AUDIO, 1) == [(0, 100), (100, 400)]
    target.restore(snapshot)
    cut(target, (100, 200))
    assert spans(target, TrackKind.AUDIO, 1) == [(0, 500)]


def test_two_sounds_in_the_same_pause_report_the_lost_one():
    target, _ = recording()
    beep = media(1, video=False, name="bip.wav")
    target.add_media(beep)
    run(target, AddAudioAtCursor(beep.media_id, 100))
    first = next(c for c in target.timeline.clips() if c.media_id == beep.media_id)
    timeline = target.timeline
    second = replace(first, clip_id="00000000-0000-4000-8000-000000000001", start=140)
    target.set_timeline(
        replace(timeline, tracks=tuple(
            replace(t, clips=(*t.clips, second)) if first in t.clips else t
            for t in timeline.tracks
        ))
    )  # fmt: skip
    result = cut(target, (90, 200))
    assert result.lost_sounds == 1
    assert spans(target, TrackKind.AUDIO, 1) == [(90, 30)]


def test_locked_track_refuses_by_name_only_when_it_would_change():
    target, _ = recording()
    music = media(2, video=False, name="abertura.mp3")
    target.add_media(music)
    run(target, AddAudioAtCursor(music.media_id, 0))  # quadros 0 a 60
    timeline = target.timeline
    locked = track(target, TrackKind.AUDIO, 1)
    assert track_name(timeline, locked.track_id) == "A2"
    target.set_timeline(
        replace(timeline, tracks=tuple(
            replace(t, locked=t.track_id == locked.track_id) for t in timeline.tracks
        ))
    )  # fmt: skip
    with pytest.raises(TimelineError, match="A2 está travada"):
        cut(target, (30, 40))
    cut(target, (100, 200))  # depois do fim da trilha travada: não a afeta
    assert spans(target, TrackKind.AUDIO, 1) == [(0, 60)]


def test_fades_and_transitions_stay_only_on_original_edges():
    target, _ = recording()
    first = track(target, TrackKind.VIDEO).clips[0]
    run(target, SetFades(first.clip_id, 10, 20))
    run(target, SplitClip(first.clip_id, 300))
    run(target, SetTransition(first.clip_id, Transition(TransitionKind.FADE, 10)))
    snapshot = target.state()
    result = cut(target, (100, 150), (400, 450))
    clips = track(target, TrackKind.VIDEO).clips
    assert [c.transition_out is not None for c in clips] == [False, True, False, False]
    assert result.lost_transitions == 0
    assert [(c.fade_in, c.fade_out) for c in clips] == [(10, 0), (0, 0), (0, 0), (0, 20)]
    for near in ((290, 300), (300, 310), (250, 350), (300, 600)):  # mexe num dos lados do corte
        target.restore(snapshot)
        assert cut(target, near).lost_transitions == 1


def test_soften_fades_only_new_audio_edges():
    target, _ = recording()
    cut(target, (100, 200), (201, 300), soften=True)
    sound = track(target, TrackKind.AUDIO).clips
    assert [(c.fade_in, c.fade_out) for c in sound] == [(0, 1), (1, 0), (1, 0)]  # 2º: 1 quadro
    assert all(c.fade_in == c.fade_out == 0 for c in track(target, TrackKind.VIDEO).clips)


def test_a_long_recording_with_many_cuts_is_fast():
    target, _ = recording(3 * 3600, audio_tracks=2)
    ranges = [(f, f + 60) for f in range(100, 300_000, 200)]  # 1.500 cortes
    start = time.perf_counter()
    result = cut(target, *ranges)
    assert time.perf_counter() - start < 5
    assert len(track(target, TrackKind.VIDEO).clips) == 1501 and result.lost_sounds == 0
