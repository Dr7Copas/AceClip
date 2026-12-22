"""Golpe de zoom e tremida: começo, fim, limites e nenhuma borda preta nova."""

from itertools import pairwise

import pytest

from app.domain.errors import DomainValidationError
from app.domain.motion import Framing, MotionSettings, fitted, loud_moments, pulse, spaced

WIDE, TALL = (1920, 1080), (1080, 1920)


def framing(source, canvas, zoom=100, focus_x=500, focus_y=500):
    return Framing(*fitted(source, canvas), zoom, focus_x, focus_y)


def test_a_cut_starts_at_the_peak_and_ends_on_the_clip_framing():
    keys, limited = pulse(framing(WIDE, WIDE, 120, 400), MotionSettings(20), WIDE, 16, 0, 30)
    assert (keys[0].frame, keys[0].zoom) == (0, 144) and not limited
    assert (keys[-1].frame, keys[-1].zoom, keys[-1].focus_x) == (16, 120, 400)
    zooms = [key.zoom for key in keys]
    assert zooms == sorted(zooms, reverse=True) and {key.focus_x for key in keys} == {400}


def test_a_loud_sound_rises_from_the_clip_framing():
    keys, _ = pulse(framing(WIDE, WIDE), MotionSettings(20), WIDE, 18, 2, 30)
    assert [(k.frame, k.zoom) for k in keys[:2]] == [(0, 100), (2, 120)]
    assert (keys[-1].frame, keys[-1].zoom) == (18, 100)


@pytest.mark.parametrize("strength", [1, 4, 10])
@pytest.mark.parametrize("attack", [0, 2])
@pytest.mark.parametrize(
    ("source", "canvas", "zoom", "focus_x"),
    [(WIDE, WIDE, 100, 500), (WIDE, TALL, 317, 500), (WIDE, TALL, 317, 200),
     (WIDE, WIDE, 200, 250), (TALL, WIDE, 317, 500)],
)  # fmt: skip
def test_shaking_never_shows_the_border(strength, attack, source, canvas, zoom, focus_x):
    base = framing(source, canvas, zoom, focus_x)
    keys, _ = pulse(base, MotionSettings(0, strength), canvas, 30, attack, 30)
    assert len({(key.focus_x, key.focus_y) for key in keys}) > 3  # treme mesmo
    for one, two in pairwise(keys):
        for part in range(11):
            share = part / 10
            size = (one.zoom + (two.zoom - one.zoom) * share) / 100
            for extent, name in ((base.width, "focus_x"), (base.height, "focus_y")):
                a, b = getattr(one, name), getattr(two, name)
                focus = (a + (b - a) * share) / 1000
                assert min(focus, 1 - focus) * extent * size >= 0.5 - 1e-3


def test_an_axis_with_borders_does_not_shake():
    keys, _ = pulse(framing(WIDE, TALL), MotionSettings(0, 5), TALL, 30, 0, 30)
    assert {key.focus_y for key in keys} == {500} and len({key.focus_x for key in keys}) > 3


def test_zoom_stops_at_the_maximum_and_says_so():
    keys, limited = pulse(framing(WIDE, TALL, 380), MotionSettings(50, 3), TALL, 30, 0, 30)
    assert limited and max(key.zoom for key in keys) == 400


def test_moments_keep_their_distance_and_a_cut_wins_the_tie():
    moments = [(100, False), (10, False), (10, True), (30, True), (70, True)]
    assert spaced(moments, 30) == [(10, True), (70, True), (100, False)]


def byte(db):
    return round(255 * (1 + db / 48))


def test_loud_moments_are_relative_to_the_usual_volume():
    normal, loud, quiet = bytes([byte(-24)]), bytes([byte(-12)]), bytes(1)
    levels = normal * 500 + quiet * 100 + normal * 200 + loud * 50 + normal * 350
    assert loud_moments([(levels, 0, 12)], 100, 6) == [[8.0]]
    assert loud_moments([(levels, 0, 12)], 100, 14) == [[]]
    assert loud_moments([(levels, 0, 5), (levels, 7, 12)], 100, 6) == [[], [8.0]]
    assert loud_moments([(quiet * 300, 0, 3), (b"", 0, 3)], 100, 6) == [[], []]


def test_invalid_settings_are_refused():
    with pytest.raises(DomainValidationError):
        MotionSettings(shake=11)
