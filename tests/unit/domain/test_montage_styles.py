"""Estilos da montagem: pulso de zoom, batidas fortes e se o fade cabe no corte."""

from fractions import Fraction

from app.domain.music import Shot, fade_fits, pulse, strong_cuts
from app.domain.project import FrameRate
from app.domain.timeline import Interpolation

FPS30 = FrameRate.FPS_30


def test_pulse_peaks_on_each_beat_and_returns():
    shot = Shot("m", Fraction(2), 30, 60)  # quadros 30–90, arquivo a partir de 2 s
    value = pulse(150, shot, (20, 45, 75, 95), FPS30)
    times = [k.time for k in value.keyframes]
    assert times == sorted(times) and len(set(times)) == len(times)
    assert value.value_at(Fraction(2)) == 150  # antes da primeira batida do corte
    assert value.value_at(Fraction(2) + Fraction(15, 30)) == 162  # quadro 45: +8%
    assert value.value_at(Fraction(2) + Fraction(21, 30)) == 150  # 6 quadros depois
    assert value.keyframes[0].interpolation is Interpolation.HOLD
    assert pulse(100, shot, (), FPS30).keyframes == ()


def test_pulse_on_the_first_frame_and_fast_beats_stay_ordered():
    shot = Shot("m", Fraction(0), 0, 12)
    value = pulse(100, shot, (0, 3, 4, 8), FPS30)
    times = [k.time for k in value.keyframes]
    assert times == sorted(times) and len(set(times)) == len(times)
    assert value.value_at(Fraction(0)) == 108
    assert all(k.value in (100, 108) for k in value.keyframes)


def test_strong_cuts_are_the_loudest_and_spaced():
    cuts = [10, 20, 30, 40, 50, 60, 70]
    loud = {10: -5.0, 20: -4.0, 30: -20.0, 40: -3.0, 50: -20.0, 60: -20.0, 70: -4.5}
    song = [-5.0, -4.0, -3.0, -4.5, -20.0, -20.0, -20.0, -20.0]  # top 25% = 2 mais altas
    assert strong_cuts(cuts, loud, song) == frozenset({20})  # 40 está perto demais de 20
    assert strong_cuts(cuts, {}, song) == frozenset()
    assert strong_cuts(cuts, loud, []) == frozenset()


def test_fade_needs_room_in_both_shots_and_in_the_files():
    left = Shot("a", Fraction(1), 0, 30)
    right = Shot("b", Fraction(1), 30, 30)
    assert fade_fits(left, right, Fraction(5), 0, FPS30) is not None
    assert fade_fits(left, right, Fraction(2), 0, FPS30) is None  # 1 s + 1 s: sem sobra
    assert fade_fits(left, Shot("b", Fraction(0), 30, 30), Fraction(5), 0, FPS30) is None
    assert fade_fits(left, Shot("b", Fraction(1), 31, 30), Fraction(5), 0, FPS30) is None
    assert fade_fits(left, right, Fraction(5), 28, FPS30) is None  # o fade anterior ocupa
