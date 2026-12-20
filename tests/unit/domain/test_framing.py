"""Enquadramento do clipe: zoom e foco animáveis, só em vídeo, e o caminho até o plano."""

from dataclasses import replace
from fractions import Fraction

import pytest
from tests.unit.domain.test_adjustments import add, media, project, video

from app.application.commands.timeline import SetAnimation, SetFraming, SplitClip, execute
from app.application.use_cases import build_render_plan, build_still_plan
from app.domain.errors import DomainValidationError
from app.domain.project import Resolution
from app.domain.timeline import (
    CENTER_FOCUS,
    FIT_ZOOM,
    AnimatedValue,
    Keyframe,
    Timeline,
    TimelineError,
    TrackKind,
    cover_zoom,
)


def setup(duration=30):
    source = media()
    target = project(source)
    add(target, source, duration=duration)
    return target


@pytest.mark.parametrize(
    ("source", "canvas", "expected"),
    [
        ((1920, 1080), (1080, 1920), 317),  # 16:9 cobrindo 9:16
        ((1920, 1080), (1920, 1080), 100),  # mesma proporção: já cobre
        ((1080, 1920), (1920, 1080), 317),  # celular em pé num projeto deitado
        ((1440, 1080), (1920, 1080), 134),  # 4:3 em 16:9 (133,3… para cima)
        ((100, 4000), (1920, 1080), 400),  # limitado ao máximo
    ],
)
def test_cover_zoom(source, canvas, expected):
    assert cover_zoom(*source, *canvas) == expected


def test_cover_zoom_rejects_empty_sizes():
    with pytest.raises(DomainValidationError):
        cover_zoom(0, 1080, 1080, 1920)


def test_new_clips_are_fitted_and_centered():
    target = setup()
    for clip in target.timeline.clips():
        assert (clip.zoom, clip.focus_x, clip.focus_y) == (FIT_ZOOM, CENTER_FOCUS, CENTER_FOCUS)
        assert not clip.framed


def test_set_framing_changes_only_video_even_from_the_audio_clip():
    target = setup()
    audio = next(c for c in target.timeline.clips() if c.kind is TrackKind.AUDIO)

    execute(target, SetFraming(audio.clip_id, 317, 250, 600))

    clip = video(target).clips[0]
    assert (clip.zoom.base, clip.focus_x.base, clip.focus_y.base) == (317, 250, 600)
    assert clip.framed
    assert not any(c.framed for c in target.timeline.clips() if c.kind is TrackKind.AUDIO)


@pytest.mark.parametrize(
    ("zoom", "focus_x", "focus_y", "message"),
    [(9, 500, 500, "Zoom"), (401, 500, 500, "Zoom"), (100, -1, 500, "Foco horizontal"),
     (100, 500, 1001, "Foco vertical")],
)  # fmt: skip
def test_framing_ranges(zoom, focus_x, focus_y, message):
    target = setup()
    clip_id = video(target).clips[0].clip_id
    with pytest.raises(DomainValidationError, match=message):
        execute(target, SetFraming(clip_id, zoom, focus_x, focus_y))


def test_audio_clip_cannot_carry_framing():
    target = setup()
    audio = next(c for c in target.timeline.clips() if c.kind is TrackKind.AUDIO)
    with pytest.raises(TimelineError, match="enquadramento"):
        replace(audio, zoom=AnimatedValue(200))


def test_set_framing_refuses_locked_and_replaces_animation():
    target = setup()
    clip_id = video(target).clips[0].clip_id
    ramp = AnimatedValue(100, (Keyframe(Fraction(0), 100), Keyframe(Fraction(1), 300)))
    execute(target, SetAnimation(clip_id, "zoom", ramp))
    assert video(target).clips[0].zoom == ramp

    execute(target, SetFraming(clip_id, 100, 500, 500))  # "Redefinir"
    assert not video(target).clips[0].framed

    tracks = list(target.timeline.tracks)
    tracks[0] = replace(tracks[0], locked=True)
    target.set_timeline(Timeline(tuple(tracks)))
    with pytest.raises(TimelineError, match="travada"):
        execute(target, SetFraming(clip_id, 200, 500, 500))


def test_framing_keyframes_stay_on_the_source_after_a_split():
    target = setup(duration=60)
    clip_id = video(target).clips[0].clip_id
    pan = AnimatedValue(500, (Keyframe(Fraction(0), 250), Keyframe(Fraction(2), 750)))
    execute(target, SetAnimation(clip_id, "focus_x", pan))

    execute(target, SplitClip(clip_id, 30))

    left, right = video(target).clips
    assert left.focus_x.value_at(Fraction(1)) == right.focus_x.value_at(Fraction(1)) == 500


def test_plan_carries_framing_and_still_plan_needs_it():
    target = setup()
    clip_id = video(target).clips[0].clip_id
    assert build_still_plan(target, 10) is None  # o player já mostra o quadro certo

    pan = AnimatedValue(500, (Keyframe(Fraction(0), 250), Keyframe(Fraction(1), 750)))
    execute(target, SetFraming(clip_id, 317, 500, 400))
    execute(target, SetAnimation(clip_id, "focus_x", pan))

    (segment,) = build_render_plan(target).video
    assert (segment.zoom, segment.focus_y) == (317, 400)
    assert segment.focus_x_keys == pan.keyframes and segment.framed
    assert build_still_plan(target, 10) is not None


def test_still_plan_when_the_source_shape_differs_from_the_canvas():
    target = setup()  # 1920x1080 num projeto Full HD: o player já mostra certo
    assert build_still_plan(target, 10) is None
    target.change_resolution(Resolution.VERTICAL_FULL_HD)  # bordas pretas na exportação
    assert build_still_plan(target, 10) is not None
