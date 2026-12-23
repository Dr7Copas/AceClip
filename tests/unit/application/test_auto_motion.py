"""Zoom e tremida no projeto: quais clipes mudam, quando, e o que é preservado."""

from dataclasses import replace
from fractions import Fraction
from itertools import pairwise

import pytest
from tests.unit.domain.test_timeline import media, project, run

from app.application.commands.timeline import (
    AddMediaToTimeline,
    SetAnimation,
    SetFraming,
    SetSpeed,
    SetTrackFlags,
    SplitClip,
)
from app.application.use_cases.auto_motion import (
    MotionPlan,
    plan_auto_motion,
    video_track_options,
    without_motion,
)
from app.domain.motion import MotionSettings
from app.domain.timeline import AnimatedValue, TimelineError, TrackKind


@pytest.fixture
def cut():
    """Gravação de 10 s a 30 fps, dividida em 3 s e 3,5 s."""
    source = media(10)
    target = project(source)
    run(target, AddMediaToTimeline(source.media_id, start=0))
    for frame in (90, 105):
        run(target, SplitClip(videos(target)[-1].clip_id, frame))
    return target, source


def videos(target):  # projeto ou resultado
    return next(t for t in target.timeline.tracks if t.kind is TrackKind.VIDEO).clips


def plan(target, **choices):
    ((track_id, name), *_) = video_track_options(target.timeline)
    assert name == "V1"
    return MotionPlan(track_id, **choices)


def zoom_frames(target, clip):
    return [(clip.frame_at(k.time, target.frame_rate), k.value) for k in clip.zoom.keyframes]


def test_cuts_get_the_effect_on_the_entering_clip_only(cut):
    target, _ = cut
    before = target.timeline
    result = plan_auto_motion(target, {}, plan(target, interval_ms=0))
    target.set_timeline(result.timeline)
    first, second, third = videos(target)
    assert (result.cuts, result.loud, result.clips) == (1, 0, 1)  # o outro está perto demais
    assert result.ranges == ((90, 105),)
    assert not first.zoom.animated and not third.zoom.animated
    keys = zoom_frames(target, second)
    assert keys[0] == (90, 115) and keys[-1] == (105, 100)
    assert not second.focus_x.animated  # sem tremida, o foco não ganha keyframes
    audio = [t for t in target.timeline.tracks if t.kind is TrackKind.AUDIO]
    assert audio == [t for t in before.tracks if t.kind is TrackKind.AUDIO]


def test_interval_and_shake(cut):
    target, _ = cut
    motion = MotionSettings(0, 5, 200)
    result = plan_auto_motion(target, {}, plan(target, interval_ms=0, motion=motion))
    assert result.cuts == 2
    clip = videos(result)[2]
    assert clip.focus_x.animated and clip.focus_y.animated and clip.zoom.animated
    assert result.crowded == 0
    apart = plan_auto_motion(target, {}, plan(target, motion=motion))  # 2 s
    assert (apart.cuts, apart.crowded) == (1, 1)


def test_loud_sound_lands_on_its_frame_with_speed(cut):
    target, source = cut
    run(target, SetSpeed(videos(target)[2].clip_id, Fraction(2)))
    sound = next(t for t in target.timeline.tracks if t.kind is TrackKind.AUDIO)
    levels = {(source.media_id, sound.clips[0].stream_index):
              bytes([120]) * 700 + bytes([220]) * 40 + bytes([120]) * 260}  # fmt: skip
    result = plan_auto_motion(
        target, levels, plan(target, on_cuts=False, loud_track_id=sound.track_id)
    )
    # 7 s do arquivo: 3,5 s depois do início do terceiro clipe, a 2x
    assert result.loud == 1 and result.ranges[0][0] == 105 + 52 - 2
    keys = zoom_frames(target, videos(result)[2])
    assert keys[0] == (155, 100) and keys[1] == (157, 115)


def test_the_clip_framing_is_the_starting_point_and_redoing_does_not_add(cut):
    target, _ = cut
    run(target, SetFraming(videos(target)[1].clip_id, 200, 400, 500))
    chosen = plan(target)
    target.set_timeline(plan_auto_motion(target, {}, chosen).timeline)
    first = target.timeline
    assert (
        videos(target)[1].zoom.base == 200 and zoom_frames(target, videos(target)[1])[0][1] == 230
    )
    again = plan_auto_motion(target, {}, chosen)
    assert again.skipped == 1 and again.timeline == first
    redo = replace(chosen, replace_animated=True)
    assert plan_auto_motion(target, {}, redo).timeline == first
    none = replace(redo, on_cuts=False)
    assert not videos(plan_auto_motion(target, {}, none))[1].zoom.animated
    back = without_motion(target, chosen.track_id)
    assert back.clips == 1 and videos(back)[1].zoom == AnimatedValue(200)


def test_user_animation_is_kept_and_locked_track_is_refused(cut):
    target, _ = cut
    clip = videos(target)[1]
    moved = AnimatedValue(500).with_keyframe(Fraction(3), 300)
    run(target, SetAnimation(clip.clip_id, "focus_x", moved))
    result = plan_auto_motion(target, {}, plan(target))
    assert result.skipped == 1 and result.timeline == target.timeline
    run(target, SetTrackFlags(plan(target).track_id, locked=True))
    with pytest.raises(TimelineError, match="V1 está travada"):
        plan_auto_motion(target, {}, plan(target, replace_animated=True))


def test_on_beats_the_peak_is_on_the_beat_and_the_interval_does_not_thin_them(cut):
    target, _ = cut
    beats = (15, 29, 44, 104, 150, 153, 299)  # 104: colada no corte de 105
    choices = plan(target, on_cuts=False, on_beats=True, motion=MotionSettings(40))
    result = plan_auto_motion(target, {}, choices, beats)
    assert (result.beats, result.hurried, result.cuts) == (4, 3, 0)
    peaks = [
        clip.frame_at(key.time, target.frame_rate)
        for clip in videos(result)
        for key in clip.zoom.keyframes
        if key.value == 140
    ]
    assert peaks == [15, 29, 44, 150]
    assert all(end <= begin for (_, end), (begin, _) in pairwise(result.ranges))
    assert plan_auto_motion(target, {}, replace(choices, on_beats=False), beats).beats == 0


def test_a_cut_on_the_beat_has_one_effect_and_cuts_near_beats_wait(cut):
    target, _ = cut
    result = plan_auto_motion(target, {}, plan(target, on_beats=True, interval_ms=0), (90, 150))
    assert (result.beats, result.cuts, result.crowded) == (2, 0, 1)
    assert zoom_frames(target, videos(result)[1])[0] == (90, 115)
