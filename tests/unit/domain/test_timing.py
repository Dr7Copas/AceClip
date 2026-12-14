from fractions import Fraction

import pytest

from app.domain.errors import DomainValidationError
from app.domain.project import FrameRate
from app.domain.timing import Rounding, exact_seconds, frames_to_seconds, seconds_to_frames

NTSC = FrameRate.NTSC_29_97


def test_frames_to_seconds_is_exact():
    assert frames_to_seconds(30000, NTSC) == 1001
    assert frames_to_seconds(1, NTSC) == Fraction(1001, 30000)
    assert frames_to_seconds(0, NTSC) == 0


def test_round_trip_does_not_drift_over_hours():
    frames = 10 * 60 * 60 * 30  # dez horas de quadros
    for n in (1, 1799, 17982, frames):
        assert seconds_to_frames(frames_to_seconds(n, NTSC), NTSC) == n


@pytest.mark.parametrize(
    ("seconds", "floor", "nearest", "ceil"),
    [
        (Fraction(1), 30, 30, 30),
        (Fraction(1, 60), 0, 1, 1),  # meio quadro: nearest arredonda para cima
        (Fraction(1, 100), 0, 0, 1),
        (Fraction(59, 60), 29, 30, 30),
    ],
)
def test_rounding(seconds, floor, nearest, ceil):
    rate = FrameRate.FPS_30
    assert seconds_to_frames(seconds, rate) == floor
    assert seconds_to_frames(seconds, rate, Rounding.NEAREST) == nearest
    assert seconds_to_frames(seconds, rate, Rounding.CEIL) == ceil


@pytest.mark.parametrize("value", [1.5, True, "2", -1, Fraction(-1, 2), None])
def test_exact_seconds_rejects(value):
    with pytest.raises(DomainValidationError):
        exact_seconds(value)


def test_exact_seconds_accepts_int():
    assert exact_seconds(3) == Fraction(3)


@pytest.mark.parametrize("frames", [-1, 1.0, True])
def test_frames_to_seconds_rejects(frames):
    with pytest.raises(DomainValidationError):
        frames_to_seconds(frames, FrameRate.FPS_30)
