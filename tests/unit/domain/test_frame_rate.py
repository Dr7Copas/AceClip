from fractions import Fraction

import pytest

from app.domain.errors import DomainValidationError
from app.domain.project import FrameRate


def test_ntsc_is_exact_fraction():
    rate = FrameRate.NTSC_29_97
    assert rate.as_fraction() == Fraction(30000, 1001)
    assert rate.as_float() == pytest.approx(29.97, abs=0.001)
    assert rate.frame_duration == Fraction(1001, 30000)
    assert str(rate) == "30000/1001"


def test_equal_rates_are_normalized():
    assert FrameRate(60, 2) == FrameRate(30)
    assert FrameRate(60, 2).numerator == 30
    assert str(FrameRate(60, 2)) == "30"


@pytest.mark.parametrize(
    ("text", "expected"),
    [("30", FrameRate(30)), (" 30000/1001 ", FrameRate.NTSC_29_97), ("120/1", FrameRate(120))],
)
def test_parse(text, expected):
    assert FrameRate.parse(text) == expected


@pytest.mark.parametrize("text", ["29.97", "", "30/", "-30", "a/b", "1/2/3", "30/0"])
def test_parse_rejects_invalid_text(text):
    with pytest.raises(DomainValidationError):
        FrameRate.parse(text)


@pytest.mark.parametrize(
    ("numerator", "denominator"),
    [(0, 1), (-30, 1), (30, 0), (30, -1), (1001, 1), (30.0, 1), (True, 1), ("30", 1)],
)
def test_invalid_values(numerator, denominator):
    with pytest.raises(DomainValidationError):
        FrameRate(numerator, denominator)


def test_is_immutable():
    with pytest.raises(AttributeError):
        FrameRate.FPS_30.numerator = 60
