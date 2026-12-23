"""Sugestões: o que ler, que transição sugerir, o que cabe e a força de cada impacto."""

from dataclasses import replace
from fractions import Fraction
from pathlib import Path

import pytest
from tests.unit.domain.test_movement import pan

from app.application.commands.timeline import SetSpeed, SetTransition, execute
from app.application.use_cases.auto_motion import punch_moments
from app.application.use_cases.suggestions import (
    CutReason,
    Impact,
    apply_transitions,
    cut_windows,
    find_impacts,
    impact_motion,
    impact_window,
    loud_impacts,
    suggest_transitions,
)
from app.domain.media import (
    AudioStreamInfo,
    MediaFingerprint,
    MediaInfo,
    MediaSource,
    VideoStreamInfo,
)
from app.domain.movement import measure
from app.domain.project import AceClipProject, FrameRate
from app.domain.timeline import (
    Clip,
    Direction,
    Timeline,
    TimelineError,
    Track,
    TrackKind,
    Transition,
    TransitionKind,
)

V, A = "00000000-0000-4000-8000-0000000000a1", "00000000-0000-4000-8000-0000000000a2"


def media(number, seconds=60, still=False):
    video = VideoStreamInfo(0, "h264", 1920, 1080)
    video = replace(video, still=True) if still else video
    audio = () if still else (AudioStreamInfo(1, "aac", 48000, 2),)
    return MediaSource(
        f"00000000-0000-4000-8000-00000000000{number}",
        Path(f"C:/videos/{number}.mp4"),
        MediaFingerprint(1, 1),
        MediaInfo(Fraction(seconds), video, audio),
    )


def clip(number, start, duration, source_in, owner, kind=TrackKind.VIDEO):
    return Clip(
        f"00000000-0000-4000-8000-0000000001{number:02d}", owner.media_id, kind,
        0 if kind is TrackKind.VIDEO else 1, start, duration, Fraction(source_in),
    )  # fmt: skip


def project_of(clips, medias, sounds=()):
    project = AceClipProject.create("P", frame_rate=FrameRate.FPS_30)
    for source in medias:
        project.add_media(source)
    tracks = [Track(V, TrackKind.VIDEO, tuple(clips))]
    if sounds:
        tracks.append(Track(A, TrackKind.AUDIO, tuple(sounds)))
    project.set_timeline(Timeline(tuple(tracks)))
    return project


@pytest.fixture
def three():
    one, two = media(1), media(2)
    return project_of(
        [clip(1, 0, 90, 5, one), clip(2, 90, 90, 10, two), clip(3, 180, 90, 30, one)], [one, two]
    )


def answers(project, *moves):
    """Um movimento por janela, na ordem dos cortes."""
    windows = cut_windows(project, V)
    assert len(windows) == len(moves)
    return {w: measure(m) for w, m in zip(windows, moves, strict=True)}


STILL = pan(0, 0)


def test_reads_only_the_edges_of_each_cut(three):
    windows = cut_windows(three, V)
    assert [(w.start_ms, w.length_ms) for w in windows] == [
        (7600, 400), (10000, 400), (12600, 400), (30000, 400),
    ]  # fmt: skip
    execute(three, SetSpeed(three.timeline.tracks[0].clips[2].clip_id, Fraction(2)))
    faster = cut_windows(three, V)[3]
    assert (faster.length_ms, faster.rate_milli) == (800, 15_000)  # o mesmo tempo na tela


def test_kind_direction_and_length_follow_the_movement(three):
    frames = answers(three, pan(-4, 0), pan(-4, 0), pan(0, 1), STILL)
    result = suggest_transitions(three, V, frames)
    whip, slide = result.found
    assert (whip.kind, whip.direction, whip.reason) == (
        TransitionKind.WHIP, Direction.LEFT, CutReason.BOTH,
    )  # fmt: skip
    assert (slide.kind, slide.direction, slide.reason) == (
        TransitionKind.SLIDE, Direction.DOWN, CutReason.ENDING,
    )  # fmt: skip
    assert whip.seconds < slide.seconds <= 0.6  # mais rápido, mais curta
    applied = apply_transitions(three, V, result.found)
    first, second, _ = applied.timeline.tracks[0].clips
    assert first.transition_out.kind is TransitionKind.WHIP and not applied.refused
    assert second.transition_out.direction is Direction.DOWN
    assert [c.start for c in applied.timeline.clips()] == [0, 90, 180]


def test_opposite_or_missing_movement_keeps_the_plain_cut(three):
    frames = answers(three, pan(-4, 0), pan(4, 0), STILL, STILL)
    result = suggest_transitions(three, V, frames)
    assert result.found == () and result.unclear == 2


def test_photos_and_a_clip_just_split_are_not_read():
    one, photo = media(1), media(2, still=True)
    project = project_of(
        [clip(1, 0, 90, 5, one), clip(2, 90, 90, 8, one), clip(3, 180, 90, 0, photo)],
        [one, photo],
    )
    assert cut_windows(project, V) == ()
    result = suggest_transitions(project, V, {})
    assert (result.cuts, result.continuous, result.unclear) == (2, 1, 1)


def test_only_the_chosen_cuts_change_and_existing_ones_are_flagged(three):
    old = Transition(TransitionKind.FADE, 10)
    execute(three, SetTransition(three.timeline.tracks[0].clips[0].clip_id, old))
    result = suggest_transitions(three, V, answers(three, *[pan(4, 0)] * 4))
    assert [item.replaces for item in result.found] == [True, False]
    applied = apply_transitions(three, V, result.found[1:])
    first, second, _ = applied.timeline.tracks[0].clips
    assert first.transition_out == old and second.transition_out.kind is TransitionKind.WHIP


def test_shorter_when_the_recording_ends_and_refused_without_any_left():
    one, two = media(1, 10), media(2)
    # sobra de 5 quadros no fim do primeiro
    project = project_of([clip(1, 0, 145, 5, one), clip(2, 145, 90, 10, two)], [one, two])
    found = suggest_transitions(project, V, answers(project, pan(0, 1), pan(0, 0))).found
    applied = apply_transitions(project, V, found)
    assert applied.placed[found[0].clip_id].duration <= 10
    project = project_of([clip(1, 0, 150, 5, one), clip(2, 150, 90, 10, two)], [one, two])
    found = suggest_transitions(project, V, answers(project, pan(0, 1), pan(0, 0))).found
    applied = apply_transitions(project, V, found)
    assert applied.refused == (found[0].clip_id,) and applied.timeline == project.timeline


def test_locked_track_refuses(three):
    found = suggest_transitions(three, V, answers(three, *[pan(4, 0)] * 4)).found
    tracks = tuple(replace(t, locked=True) for t in three.timeline.tracks)
    three.set_timeline(Timeline(tracks))
    with pytest.raises(TimelineError, match="travada"):
        apply_transitions(three, V, found)


# --- impactos ---
def level(db):
    return round(255 * (1 + db / 48))


@pytest.fixture
def noisy():
    """Som normal a -30 dB, com um pico de -20 dB em 7 s e um de -8 dB em 9 s do arquivo."""
    one = media(1)
    sound = bytearray([level(-30)] * 6000)
    sound[700:730] = bytes([level(-20)] * 30)
    sound[900:930] = bytes([level(-8)] * 30)
    project = project_of([clip(1, 0, 240, 5, one)], [one],
                         [clip(2, 0, 240, 5, one, TrackKind.AUDIO)])  # fmt: skip
    return project, {(one.media_id, 1): bytes(sound)}


def test_strength_comes_from_the_sound_and_the_picture(noisy):
    project, levels = noisy
    moments = loud_impacts(project, levels, V, A, 8, 500)
    assert [frame for frame, _db in moments] == [60, 120]
    assert moments[0][1] == pytest.approx(10, abs=0.5) and moments[1][1] > 20
    calm = {impact_window(project, V, f): measure(STILL) for f, _db in moments}
    weak, strong = find_impacts(project, V, moments, 8, calm)
    assert (weak.strong, strong.strong) == (False, True)
    flash = [*STILL[:6], bytes([250]) * len(STILL[0]), *STILL[7:]]
    calm[impact_window(project, V, 60)] = measure(flash)
    assert find_impacts(project, V, moments, 8, calm)[0] == Impact(60, 10.0, True, True)


def test_close_moments_keep_the_loudest_and_need_a_picture(noisy):
    project, levels = noisy
    assert [f for f, _ in loud_impacts(project, levels, V, A, 8, 3000)] == [120]
    video, sound = project.timeline.tracks
    short = replace(video, clips=(replace(video.clips[0], duration=100),))
    project.set_timeline(Timeline((short, sound)))
    assert [f for f, _ in loud_impacts(project, levels, V, A, 8, 500)] == [60]


def test_each_moment_gets_its_own_force(noisy):
    project, _levels = noisy
    weak, strong = Impact(60, 10, False, False), Impact(120, 22, True, True)
    assert impact_motion(weak, 100).shake == 0 < impact_motion(strong, 100).shake
    assert impact_motion(strong, 160).zoom_percent > impact_motion(strong, 60).zoom_percent
    events = [(i.frame, impact_motion(i, 100)) for i in (weak, strong)]
    result = punch_moments(project, V, events, False)
    zoom = result.timeline.tracks[0].clips[0].zoom
    at = {
        f: zoom.value_at(result.timeline.tracks[0].clips[0].source_at(f, project.frame_rate))
        for f in (50, 60, 90, 120, 200)
    }
    assert at[50] == at[90] == at[200] == 100 and 100 < at[60] < at[120]
    assert result.loud == 2 and result.hurried == 0
    project.set_timeline(result.timeline)
    again = punch_moments(project, V, events, False)
    assert again.skipped == 1 and again.timeline == project.timeline
    redone = punch_moments(project, V, events, True)
    assert redone.timeline == result.timeline  # refazer não soma


def test_no_room_before_the_next_or_the_end(noisy):
    project, _levels = noisy
    motion = impact_motion(Impact(0, 22, True, True), 100)
    result = punch_moments(project, V, [(60, motion), (64, motion), (238, motion)], False)
    assert (result.loud, result.hurried) == (1, 2)
