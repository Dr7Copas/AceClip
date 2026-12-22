"""Efeitos do clipe: o comando e o que vai para o plano de exportação."""

from fractions import Fraction
from pathlib import Path

import pytest
from tests.unit.domain.test_timeline import add, clips, media, project, run

from app.application.commands.timeline import SetEffects, SetTrackFlags, SplitClip
from app.application.use_cases import build_render_plan, build_still_plan
from app.application.use_cases.effect_preview import effect_chunks
from app.domain.timeline import AnimatedValue, ClipEffect, EffectKind, Keyframe, TimelineError

SHAKE = ClipEffect(EffectKind.SHAKE)


@pytest.fixture
def target():
    source = media()
    result = project(source)
    add(result, source)
    return result


def video(target):
    return target.timeline.tracks[0].clips


def test_effects_go_to_the_video_even_from_the_audio_and_survive_a_split(target):
    audio = next(c for c in clips(target) if c.clip_id != video(target)[0].clip_id)
    run(target, SetEffects(audio.clip_id, (SHAKE,)))
    assert video(target)[0].effects == (SHAKE,)
    assert all(not c.effects for t in target.timeline.tracks[1:] for c in t.clips)
    run(target, SplitClip(video(target)[0].clip_id, 100))
    assert [c.effects for c in video(target)] == [(SHAKE,), (SHAKE,)]


def test_the_whole_track_and_the_lock(target):
    run(target, SplitClip(video(target)[0].clip_id, 100))
    first, second = video(target)
    run(target, SetEffects(second.clip_id, (SHAKE,)))
    assert [c.effects for c in video(target)] == [(), (SHAKE,)]
    run(target, SetEffects(second.clip_id, (SHAKE,), whole_track=True))
    assert [c.effects for c in video(target)] == [(SHAKE,), (SHAKE,)]
    run(target, SetTrackFlags(target.timeline.tracks[0].track_id, locked=True))
    with pytest.raises(TimelineError):
        run(target, SetEffects(first.clip_id, ()))


def test_zero_strength_is_the_same_as_no_effect(target):
    plain = build_render_plan(target)
    clip_id = video(target)[0].clip_id
    still = AnimatedValue(50, (Keyframe(Fraction(0), 0), Keyframe(Fraction(1), 0)))
    zero = (ClipEffect(EffectKind.BLUR, AnimatedValue(0)), ClipEffect(EffectKind.VHS, still))
    run(target, SetEffects(clip_id, zero))
    assert build_render_plan(target) == plain
    assert build_still_plan(target, 10) is None and effect_chunks(target) == ()
    run(target, SetEffects(clip_id, (*zero, SHAKE)))
    assert build_render_plan(target).video[0].effects == (SHAKE,)
    assert build_still_plan(target, 10) is not None and effect_chunks(target)


def test_the_table_of_colors_counts_as_a_file_of_the_plan(target):
    path = Path("C:/cores/azul.cube")
    lut = ClipEffect(EffectKind.LUT, file=path)
    run(target, SetEffects(video(target)[0].clip_id, (lut,)))
    assert path in build_render_plan(target).user_files()
