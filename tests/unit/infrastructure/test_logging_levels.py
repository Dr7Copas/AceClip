import logging

import pytest

from app.infrastructure.logging import is_valid_log_level, parse_log_level


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("DEBUG", logging.DEBUG),
        ("debug", logging.DEBUG),
        (" warning ", logging.WARNING),
        ("40", logging.ERROR),
        (logging.CRITICAL, logging.CRITICAL),
    ],
)
def test_parse_valid_levels(value, expected):
    assert parse_log_level(value) == expected


@pytest.mark.parametrize("value", [None, "", "verbose", "15", 7])
def test_invalid_levels_fall_back_to_default(value):
    assert parse_log_level(value, default=logging.ERROR) == logging.ERROR


def test_is_valid_log_level():
    assert is_valid_log_level("info")
    assert not is_valid_log_level("trace")
    assert not is_valid_log_level(None)
