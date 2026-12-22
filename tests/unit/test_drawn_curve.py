"""A curva usada só no desenho da timeline segue a regra exata do domínio."""

from fractions import Fraction

import pytest

from app.domain.timeline import AnimatedValue, Interpolation, Keyframe
from app.ui.timeline.curves import DrawnCurve, DrawnCurves


def test_same_rule_as_the_domain():
    value = AnimatedValue(100, (
        Keyframe(Fraction(1), 0), Keyframe(Fraction(3), 60, Interpolation.HOLD),
        Keyframe(Fraction(4), 30),
    ))  # fmt: skip
    curve = DrawnCurve(value)
    for step in range(0, 24):
        time = Fraction(step, 4)
        assert curve.value_at(float(time)) == pytest.approx(float(value.value_at(time)))
    assert curve.between(1.0, 3.5) == [1.0, 3.0] and curve.between(5, 9) == []


def test_a_curve_is_rebuilt_only_when_the_value_changes():
    curves, one = DrawnCurves(), AnimatedValue(1, (Keyframe(Fraction(0), 5),))
    first = curves.get("a", "volume", one)
    assert curves.get("a", "volume", one) is first
    assert curves.get("a", "volume", one.with_keyframe(Fraction(0), 9)).value_at(0) == 9
    curves.keep(set())
    assert curves.get("a", "volume", one) is not first
