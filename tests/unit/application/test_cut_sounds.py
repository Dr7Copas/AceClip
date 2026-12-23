"""Sons nos cortes: ponto forte em cima do corte, vizinhos, fim do projeto, repetir e tirar."""

from dataclasses import replace
from fractions import Fraction

import pytest
from tests.unit.domain.test_timeline import media, project, run

from app.application.commands.timeline import (
    AddMediaToTimeline,
    SetTrackFlags,
    SetTransition,
    SplitClip,
)
from app.application.use_cases.auto_motion import video_track_options
from app.application.use_cases.cut_sounds import (
    ChosenSound,
    CutRule,
    SoundPlan,
    plan_cut_sounds,
    without_sounds,
)
from app.application.use_cases.silence_cut import plan_range_cut
from app.application.use_cases.voice_mix import TrackRole, mix_tracks
from app.domain.errors import DomainValidationError
from app.domain.project.marker import Marker, new_marker_id
from app.domain.timeline import TimelineError, TrackKind, Transition, TransitionKind


def sound(name, seconds, sync=0.0):
    return ChosenSound(name, media(seconds, video=False, name=f"{name}.wav"), sync)


HIT = sound("impacto", 1)
WHOOSH = sound("whoosh", 1, 0.45)
RISER = sound("subida", 2, 1.95)


@pytest.fixture
def cut():
    """10 s a 30 fps, cortado em 3 s, 4 s e 9,5 s."""
    source = media(10)
    target = project(source)
    run(target, AddMediaToTimeline(source.media_id, start=0))
    for frame in (90, 120, 285):
        clips = next(t for t in target.timeline.tracks if t.kind is TrackKind.VIDEO).clips
        run(target, SplitClip(clips[-1].clip_id, frame))
    return target


def plan(target, **choices):
    return SoundPlan(video_track_options(target.timeline)[0][0], **choices)


def sounds_of(result):
    return result.timeline.tracks[-1].clips


def apply(target, result):
    target.restore(result.applied_to(target.state()))


def test_the_strong_point_is_on_the_cut_and_the_project_keeps_its_length(cut):
    before = cut.timeline
    result = plan_cut_sounds(cut, [WHOOSH], plan(cut))
    clips = sounds_of(result)
    assert [c.start for c in clips] == [90 - 14, 120 - 14, 285 - 14]  # 0,45 s = 13,5 quadros
    assert clips[0].duration == 30 and all(c.volume.base == 60 for c in clips)
    assert clips[-1].end == 300 == result.timeline.duration  # cortado no fim do vídeo
    assert result.timeline.tracks[:-1] == before.tracks and result.placed == 3
    apply(cut, result)
    assert [s.path.name for s in cut.media].count("whoosh.wav") == 1


def test_sounds_take_turns_and_a_riser_does_not_erase_the_one_before(cut):
    result = plan_cut_sounds(cut, [HIT, RISER], plan(cut))
    hit, riser, last = sounds_of(result)
    assert hit.media_id == last.media_id != riser.media_id
    assert (hit.start, hit.end, hit.fade_out) == (90, 105, 3)  # metade do espaço até o corte
    assert riser.start == 105 and riser.source_in == Fraction(105 - (120 - 58), 30)
    assert riser.fade_in == 3 and result.shortened == 2
    assert len(result.new_media) == 2


def test_a_lead_before_the_start_of_the_project_is_trimmed(cut):
    cut.add_marker(Marker(new_marker_id(), 10, ""))
    result = plan_cut_sounds(cut, [RISER], plan(cut, cuts=CutRule.NONE, on_markers=True))
    (clip,) = sounds_of(result)
    assert clip.start == 0 and clip.source_in == Fraction(58 - 10, 30)


def test_rules_interval_and_fine_adjustment(cut):
    first = next(t for t in cut.timeline.tracks if t.kind is TrackKind.VIDEO).clips[0]
    run(cut, SetTransition(first.clip_id, Transition(TransitionKind.FADE, 6)))

    def starts(**choices):
        return [c.start for c in sounds_of(plan_cut_sounds(cut, [HIT], plan(cut, **choices)))]

    assert starts() == [90, 120, 285]
    assert starts(cuts=CutRule.TRANSITION) == [90]
    assert starts(cuts=CutRule.PLAIN) == [120, 285]
    assert starts(earlier_ms=100) == [87, 117, 282]
    assert starts(earlier_ms=-100) == [93, 123, 288]
    result = plan_cut_sounds(cut, [HIT], plan(cut, interval_ms=2000))
    assert (result.placed, result.crowded) == (2, 1)


def test_applying_again_does_not_stack_and_everything_can_be_removed(cut):
    before = cut.timeline
    apply(cut, plan_cut_sounds(cut, [WHOOSH], plan(cut)))
    again = plan_cut_sounds(cut, [WHOOSH], plan(cut))
    assert (again.placed, again.kept) == (0, 3) and again.timeline == cut.timeline
    far = plan_cut_sounds(cut, [WHOOSH], plan(cut, interval_ms=2000, replace_existing=True))
    apply(cut, far)
    same = plan_cut_sounds(cut, [WHOOSH], plan(cut, interval_ms=2000))
    assert (same.placed, same.kept, same.crowded) == (0, 2, 1)  # não preenche o que ficou fora
    apply(cut, plan_cut_sounds(cut, [WHOOSH], plan(cut, interval_ms=500)))
    louder = plan_cut_sounds(cut, [WHOOSH], plan(cut, volume=100, replace_existing=True))
    assert (louder.removed, louder.placed, louder.new_media) == (3, 3, ())
    assert len(louder.timeline.tracks) == len(before.tracks) + 1  # não acumula trilhas
    back = without_sounds(cut, [WHOOSH.source.path])
    assert back.removed == 3 and back.timeline == before
    run(cut, SetTrackFlags(cut.timeline.tracks[-1].track_id, locked=True))
    with pytest.raises(TimelineError, match="travada"):
        without_sounds(cut, [WHOOSH.source.path])


def test_unusable_choices_are_refused(cut):
    with pytest.raises(DomainValidationError, match="Marque"):
        plan_cut_sounds(cut, [], plan(cut))
    video = replace(HIT, source=media(2, name="clipe.mp4"))
    with pytest.raises(DomainValidationError, match="só de áudio"):
        plan_cut_sounds(cut, [video], plan(cut))
    with pytest.raises(DomainValidationError, match="mais curto"):
        plan_cut_sounds(cut, [sound("clique", Fraction(1, 100))], plan(cut))


def test_music_and_voice_does_not_suggest_lowering_the_effects(cut):
    apply(cut, plan_cut_sounds(cut, [HIT], plan(cut)))
    assert mix_tracks(cut)[-1].role is TrackRole.NONE


def test_sounds_follow_a_later_cut_that_closes_the_gap(cut):
    apply(cut, plan_cut_sounds(cut, [HIT], plan(cut)))
    cut.restore(plan_range_cut(cut, [(0, 60)]).applied_to(cut.state()))
    video = next(t for t in cut.timeline.tracks if t.kind is TrackKind.VIDEO).clips
    assert [c.start for c in cut.timeline.tracks[-1].clips] == [c.start for c in video[1:]]


def test_a_later_cut_inside_the_lead_leaves_the_sound_late_until_redone(cut):
    apply(cut, plan_cut_sounds(cut, [WHOOSH], plan(cut)))
    cut.restore(plan_range_cut(cut, [(80, 90)]).applied_to(cut.state()))
    assert cut.timeline.tracks[-1].clips[0].start == 76  # o corte foi para 80
    redone = plan_cut_sounds(cut, [WHOOSH], plan(cut, replace_existing=True))
    assert sounds_of(redone)[0].start == 80 - 14


@pytest.mark.parametrize("earlier", [-1000, -100, 0, 100, 1000])
def test_repeating_with_a_shift_does_not_stack(cut, earlier):
    chosen = plan(cut, cuts=CutRule.NONE, on_markers=True, earlier_ms=earlier)
    cut.add_marker(Marker(new_marker_id(), 150, ""))
    apply(cut, plan_cut_sounds(cut, [WHOOSH], chosen))
    again = plan_cut_sounds(cut, [WHOOSH], chosen)
    assert (again.placed, again.kept) == (0, 1)


def test_a_new_cut_under_a_long_tail_still_gets_a_sound(cut):
    boom = sound("boom", 3)
    apply(cut, plan_cut_sounds(cut, [boom], plan(cut)))
    clips = next(t for t in cut.timeline.tracks if t.kind is TrackKind.VIDEO).clips
    run(cut, SplitClip(clips[2].clip_id, 160))
    again = plan_cut_sounds(cut, [boom], plan(cut))
    assert (again.placed, again.kept) == (1, 3) and sounds_of(again)[0].start == 160


def test_every_beat_gets_a_sound_even_closer_than_the_interval(cut):
    beats = (0, 29, 59, 88, 150, 400)  # 400: depois do fim
    result = plan_cut_sounds(cut, [HIT], plan(cut, on_beats=True, interval_ms=1000), beats)
    assert [c.start for c in sounds_of(result)] == [0, 29, 59, 88, 120, 150, 285]
    assert result.crowded == 1  # o corte de 90, colado na batida de 88
    only = plan(cut, on_beats=True, cuts=CutRule.NONE)
    assert plan_cut_sounds(cut, [HIT], only, beats).placed == 5
    assert plan_cut_sounds(cut, [HIT], replace(only, on_beats=False), beats).placed == 0
