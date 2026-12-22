"""Curvas de volume: onde a música desce e o nível de cada frase."""

import pytest

from app.domain.errors import DomainValidationError
from app.domain.voice import (
    DuckSettings,
    clipped,
    ducking,
    gain_for,
    leveling,
    phrases_in,
    suggested_target,
    value_on,
)

SETTINGS = DuckSettings(amount_db=20, down_ms=200, up_ms=400, pause_ms=1000)


def test_the_music_is_down_when_speech_starts_and_comes_back_after():
    ranges, curve = ducking([(100, 200)], SETTINGS, 30)
    assert ranges == [(100, 200)]
    assert curve == [(94, 100.0), (100, 10.0), (200, 10.0), (212, 100.0)]
    assert value_on(curve, 0) == 100 and value_on(curve, 97) == 55 and value_on(curve, 999) == 100


def test_short_pauses_keep_it_down_and_ramps_never_cross():
    ranges, _ = ducking([(100, 200), (225, 300), (330, 400)], SETTINGS, 30)
    assert ranges == [(100, 300), (330, 400)]  # 25 quadros < 1 s <= 30 quadros
    tight = DuckSettings(12, 500, 1000, 200)  # a pausa pedida não cabe a subida e a descida
    ranges, curve = ducking([(100, 200), (240, 300), (345, 400)], tight, 30)
    assert ranges == [(100, 300), (345, 400)]
    assert [x for x, _ in curve] == sorted({x for x, _ in curve})


def test_a_clip_gets_only_its_part_of_the_curve():
    _, curve = ducking([(100, 200)], SETTINGS, 30)
    assert clipped(curve, 0, 50) == [(0, 100.0)]  # não muda ali
    assert clipped(curve, 120, 180) == [(120, 10.0)]  # inteiro embaixo da fala
    assert clipped(curve, 97, 150) == [(97, 55.0), (100, 10.0)]  # começa no meio da descida
    assert clipped(curve, 150, 206) == [(200, 10.0), (206, 55.0)] or clipped(curve, 150, 206) == [
        (200, 10.0),
        (206, pytest.approx(55.0)),
    ]
    for start, end in ((0, 300), (97, 206), (95, 99), (150, 206)):
        part = clipped(curve, start, end)
        for frame in range(start, end + 1):
            assert value_on(part, frame) == pytest.approx(value_on(curve, frame))
    assert clipped([], 0, 10) == []


def byte(db):
    return round(255 * (1 + db / 48))


def test_phrases_have_their_own_level_without_clicks_or_short_noises():
    levels = (
        bytes([byte(-20)]) * 100 + bytes([5]) * 20 + bytes([byte(-20)]) * 80  # pausa curta: junta
        + bytes([5]) * 100 + bytes([byte(-30)]) * 100 + bytes([5]) * 100
        + bytes([byte(-6)]) * 15 + bytes([5]) * 100
    )  # fmt: skip
    found = phrases_in(levels, 100, -35, 0, 100)
    assert [(p.start, p.end) for p in found] == [(0, 2), (3, 4)]
    assert [p.level_db for p in found] == pytest.approx([-20, -30], abs=0.2)
    assert [(p.start, p.end) for p in phrases_in(levels, 100, -35, 1.5, 3.5)] == [
        (1.5, 2),
        (3, 3.5),
    ]


def test_gain_is_limited_and_says_so():
    assert gain_for(-20, -20) == (100, False)
    assert gain_for(-14, -20)[0] == pytest.approx(50, abs=0.2)
    assert gain_for(-30, -20) == (200, True)
    assert gain_for(0, -40) == (25, False)
    assert suggested_target([-30, -20, -18]) == -20 and suggested_target([-1]) == -6


def test_leveling_changes_only_in_the_pauses():
    curve = leveling([(0, 50, 100), (80, 120, 180), (122, 150, 60)], 6)
    for frame, value in ((0, 100), (50, 100), (74, 100), (77, 140), (80, 180), (120, 180),
                         (122, 60), (150, 60)):  # fmt: skip
        assert value_on(curve, frame) == value


def test_invalid_settings_are_refused():
    with pytest.raises(DomainValidationError):
        DuckSettings(amount_db=0)
