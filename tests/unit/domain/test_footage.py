"""Trechos a evitar: mapa a partir das amostras e montagem que os pula (Etapa 6.2)."""

from fractions import Fraction
from itertools import pairwise

import pytest

from app.domain.footage import FootageMap, footage_map
from app.domain.music import ClipRange, assign_shots, cut_points, good_pieces
from app.domain.project import FrameRate

FPS30 = FrameRate.FPS_30


def samples(levels, variations=None):
    variations = variations or [20.0] * len(levels)
    pairs = zip(levels, variations, strict=True)
    return [(i * 0.5, level, var) for i, (level, var) in enumerate(pairs)]


def test_dark_needs_one_second_and_gets_padding():
    levels = [80] * 10 + [3, 2, 0, 5] + [80] * 10 + [4] + [80] * 5  # 2 s escuros; 1 amostra só
    found = footage_map(samples(levels), 15.0)
    assert found.dark == ((4.5, 7.5),)  # 5,0–7,0 s com 0,5 s de folga de cada lado
    assert found.still == ()


def test_still_needs_two_seconds_of_low_variation():
    variations = [20] * 6 + [0.5] * 6 + [20] * 4 + [0.2] * 2 + [20] * 4
    found = footage_map(samples([90] * 22, variations), 11.0)
    assert found.still == ((2.5, 6.0),)  # janelas de 4 amostras com variação baixa
    assert found.dark == ()


def test_map_rejects_reversed_ranges():
    with pytest.raises(ValueError):
        FootageMap(10.0, dark=((3.0, 2.0),))


def test_good_pieces_cut_out_the_avoided_stretches():
    clip = ClipRange("a", Fraction(0), Fraction(20))
    pieces = good_pieces(clip, ((Fraction(5), Fraction(7)), (Fraction(18), Fraction(30))))
    assert pieces == ((Fraction(3, 10), Fraction(5)), (Fraction(7), Fraction(18)))
    assert good_pieces(clip) == ((Fraction(3, 10), Fraction(197, 10)),)


BOUNDS = cut_points(0, 600, tuple(range(15, 600, 15)), 1)
POOL = [ClipRange("a", Fraction(0), Fraction(60)), ClipRange("b", Fraction(0), Fraction(40))]


def test_without_stretches_nothing_changes():
    for seed in (0, 3):
        plain = assign_shots(BOUNDS, POOL, FPS30, seed)
        assert assign_shots(BOUNDS, POOL, FPS30, seed, {}) == plain
        assert assign_shots(BOUNDS, POOL, FPS30, seed, {"a": ()}) == plain


def test_shots_never_touch_an_avoided_stretch():
    bad = {
        "a": tuple((Fraction(s), Fraction(s + 3)) for s in range(4, 60, 8)),  # 7 buracos
        "b": ((Fraction(10), Fraction(25)),),
    }
    shots, _ = assign_shots(BOUNDS, POOL, FPS30, 5, bad)
    for shot in shots:
        end = shot.source_in + shot.frames * FPS30.frame_duration
        for start_bad, end_bad in bad[shot.media_id]:
            assert end <= start_bad or shot.source_in >= end_bad, shot


def test_many_gaps_do_not_give_a_clip_more_turns():
    bad = {"a": tuple((Fraction(s), Fraction(s + 1)) for s in range(2, 58, 3))}
    shots, _ = assign_shots(BOUNDS, POOL, FPS30, 0, bad)
    uses = [s.media_id for s in shots]
    assert abs(uses.count("a") - uses.count("b")) <= 1
    assert all(a != b for a, b in pairwise(uses))


def test_a_shot_moves_to_a_piece_where_it_fits():
    pool = [ClipRange("a", Fraction(0), Fraction(10))]
    # pedaços bons: 0,3–1 s (curto demais para 1 s) e 1,5–9,7 s
    shots, _ = assign_shots((0, 30), pool, FPS30, 0, {"a": ((Fraction(1), Fraction(3, 2)),)})
    assert shots[0].source_in >= Fraction(3, 2)
