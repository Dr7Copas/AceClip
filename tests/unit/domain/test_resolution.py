from fractions import Fraction

import pytest

from app.domain.errors import DomainValidationError
from app.domain.project import Resolution


def test_presets_and_properties():
    assert str(Resolution.FULL_HD) == "1920x1080"
    assert Resolution.FULL_HD.aspect_ratio == Fraction(16, 9)
    assert not Resolution.FULL_HD.is_vertical
    assert Resolution.VERTICAL_FULL_HD.is_vertical
    assert Resolution.VERTICAL_FULL_HD.aspect_ratio == Fraction(9, 16)


@pytest.mark.parametrize(
    ("width", "height"),
    [
        (1921, 1080),  # ímpar
        (1920, 1081),
        (14, 1080),  # pequeno demais
        (16386, 1080),  # grande demais
        (0, 0),
        (1920.0, 1080),
        (True, 1080),
    ],
)
def test_invalid_resolutions(width, height):
    with pytest.raises(DomainValidationError):
        Resolution(width, height)


def test_limits_are_inclusive():
    assert Resolution(16, 16).width == 16
    assert Resolution(16384, 16384).height == 16384
