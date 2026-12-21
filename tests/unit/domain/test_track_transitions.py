from fractions import Fraction

import pytest
from tests.unit.domain.test_adjustments import add, change_clips, media, project, video

from app.application.commands.timeline import SetTrackFlags, SetTrackTransitions, execute
from app.domain.timeline import TimelineError, Transition, TransitionKind
from app.domain.timeline.track_transitions import set_track_transitions

FLASH = Transition(TransitionKind.FLASH, 10)
TINY = Transition(TransitionKind.FADE, 1)  # não usa sobra antes do corte


def four_shots():
    """Quatro clipes encostados (30 fps); o terceiro começa no início do arquivo, sem
    sobra antes: o corte antes dele não comporta uma transição de 10 quadros."""
    source = media(20)
    target = project(source)
    for start, source_in in ((0, 1), (30, 3), (60, 0), (90, 5)):
        add(target, source, start=start, duration=30, source_in=Fraction(source_in))
    return target


def outs(target):
    return [c.transition_out for c in video(target).clips]


def run(target, transition):
    first = video(target).clips[0].clip_id
    return set_track_transitions(
        target.timeline, first, transition, target.media_by_id, target.frame_rate
    )


def test_applies_where_it_fits_and_counts_the_rest():
    target = four_shots()
    result = run(target, FLASH)
    assert (result.cuts, result.changed, result.skipped) == (3, 2, 1)
    assert [c.transition_out for c in result.timeline.tracks[0].clips] == [
        FLASH, None, FLASH, None,
    ]  # fmt: skip


def test_a_skipped_cut_keeps_what_it_had():
    target = four_shots()
    change_clips(target, 0, (1, {"transition_out": TINY}))
    result = run(target, FLASH)
    assert [c.transition_out for c in result.timeline.tracks[0].clips][:3] == [FLASH, TINY, FLASH]


def test_clearing_takes_every_transition_out_in_one_undo_step():
    target = four_shots()
    first = video(target).clips[0].clip_id
    execute(target, SetTrackTransitions(first, FLASH))
    assert outs(target) == [FLASH, None, FLASH, None]
    result = SetTrackTransitions(first, None).result(target)
    assert result.changed == 2
    execute(target, SetTrackTransitions(first, None))
    assert outs(target) == [None] * 4


def test_refuses_locked_tracks_and_tracks_without_cuts():
    target = four_shots()
    execute(target, SetTrackFlags(video(target).track_id, locked=True))
    with pytest.raises(TimelineError, match="travada"):
        run(target, FLASH)
    source = media(20)
    lonely = project(source)
    add(lonely, source, start=0, duration=30)
    add(lonely, source, start=60, duration=30)  # com um buraco: não é corte
    with pytest.raises(TimelineError, match="Não há cortes"):
        run(lonely, FLASH)


def test_new_kinds_know_whether_they_use_a_direction():
    assert TransitionKind.WIPE.directional and TransitionKind.SLIDE.directional
    assert not any(
        k.directional
        for k in TransitionKind
        if k not in (TransitionKind.WIPE, TransitionKind.SLIDE)
    )


def test_an_old_transition_that_no_longer_fits_is_counted_as_dropped():
    source = media(20)
    target = project(source)
    shots = ((0, 30, 1), (30, 5, 3), (35, 30, Fraction(1, 15)), (65, 30, 5))
    for start, duration, source_in in shots:
        add(target, source, start=start, duration=duration, source_in=Fraction(source_in))
    old = Transition(TransitionKind.FADE, 3)  # usa 1 quadro antes do corte: cabe
    change_clips(target, 0, (1, {"transition_out": old}))
    result = run(target, FLASH)  # o clarão entra 5 quadros no clipe de 5: a antiga sai
    assert (result.changed, result.skipped, result.dropped) == (2, 1, 1)
    assert [c.transition_out for c in result.timeline.tracks[0].clips][:3] == [FLASH, None, FLASH]
