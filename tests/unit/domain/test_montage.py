"""Montagem nas batidas: bordas dos cortes e que trecho entra em cada um."""

from fractions import Fraction
from itertools import pairwise

import pytest

from app.domain.music import ClipRange, MontageError, assign_shots, cut_points
from app.domain.project import FrameRate

FPS30 = FrameRate.FPS_30
BEATS = tuple(range(15, 300, 15))  # 120 BPM a 30 fps, a partir de 0,5 s


def test_cuts_tile_the_range_and_land_on_beats():
    bounds = cut_points(0, 300, BEATS, 2)
    assert bounds[0] == 0 and bounds[-1] == 300
    assert set(bounds[1:-1]) <= set(BEATS)
    assert bounds[1:4] == (15, 45, 75)  # a primeira batida, depois a cada 2
    assert all(b - a >= 12 for a, b in pairwise(bounds))
    assert cut_points(0, 300, BEATS, 4)[1:3] == (15, 75)


def test_short_cuts_are_merged_and_the_tail_too():
    fast = tuple(range(8, 120, 8))  # batida a cada 8 quadros (225 BPM)
    bounds = cut_points(0, 120, fast, 1)
    assert all(b - a >= 12 for a, b in pairwise(bounds))
    assert set(bounds[1:-1]) <= set(fast)
    assert cut_points(0, 20, (15,), 1) == (0, 20)  # sobra de 5 quadros some
    assert cut_points(0, 300, (), 2) == (0, 300)
    with pytest.raises(MontageError):
        cut_points(0, 300, BEATS, 0)


def pool(*lengths):
    return [
        ClipRange(f"clipe{k}", Fraction(0), Fraction(length)) for k, length in enumerate(lengths)
    ]


def test_clips_take_turns_and_spread_over_each_clip():
    bounds = cut_points(0, 300, BEATS, 2)
    shots, repeated = assign_shots(bounds, pool(20, 20, 20), FPS30)
    assert not repeated
    assert [s.media_id for s in shots[:4]] == ["clipe0", "clipe1", "clipe2", "clipe0"]
    assert [(s.start, s.end) for s in shots] == list(pairwise(bounds))
    first = [s.source_in for s in shots if s.media_id == "clipe0"]
    assert first == sorted(first) and first[0] < 5 and first[-1] > 12  # espalhado
    assert all(Fraction(3, 10) <= s.source_in for s in shots)  # pula as pontas
    assert all(s.source_in + s.frames * Fraction(1, 30) <= Fraction(197, 10) for s in shots)


def test_never_twice_in_a_row_skips_short_clips_and_reports_repeats():
    bounds = (0, 30, 60, 90, 120)
    shots, _ = assign_shots(bounds, pool(0.5, 10), FPS30)  # o curto não cabe em 1 s
    assert {s.media_id for s in shots} == {"clipe1"}
    shots, repeated = assign_shots(bounds, pool(1.2), FPS30)
    assert repeated and len(shots) == 4
    with pytest.raises(MontageError, match="mais curtos"):
        assign_shots(bounds, pool(0.5), FPS30)
    with pytest.raises(MontageError, match="ao menos um"):
        assign_shots(bounds, [], FPS30)


def test_seed_changes_the_order_deterministically():
    bounds = cut_points(0, 300, BEATS, 1)
    plain = assign_shots(bounds, pool(30, 30, 30, 30), FPS30)[0]
    a = assign_shots(bounds, pool(30, 30, 30, 30), FPS30, seed=7)[0]
    assert a == assign_shots(bounds, pool(30, 30, 30, 30), FPS30, seed=7)[0]
    assert [s.media_id for s in a] != [s.media_id for s in plain]


def test_a_seed_changes_the_windows_even_with_one_clip():
    bounds = cut_points(0, 300, BEATS, 2)
    windows = [
        {(s.media_id, s.source_in) for s in assign_shots(bounds, pool(40), FPS30, seed)[0]}
        for seed in range(4)
    ]
    assert all(a != b for a, b in pairwise(windows))
    two = [
        {(s.media_id, s.source_in) for s in assign_shots(bounds, pool(30, 30), FPS30, seed)[0]}
        for seed in range(4)
    ]
    assert all(a != b for a, b in pairwise(two))
    for seed in range(4):
        shots, _ = assign_shots(bounds, pool(40), FPS30, seed)
        assert all(Fraction(3, 10) <= s.source_in for s in shots)
        assert all(s.source_in + s.frames * Fraction(1, 30) <= Fraction(397, 10) for s in shots)
