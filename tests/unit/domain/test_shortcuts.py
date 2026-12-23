"""Atalhos: teclas em vigor, trocas, conflitos e o que é recusado."""

import pytest

from app.domain.errors import DomainValidationError
from app.domain.preferences import (
    SHORTCUT_ACTIONS,
    AppSettings,
    cleaned_shortcuts,
    effective_shortcuts,
    with_shortcut,
)
from app.domain.preferences.shortcuts import normalized_key


def test_defaults_have_no_key_in_two_actions():
    keys = [key for action in SHORTCUT_ACTIONS for key in action.defaults]
    assert len(set(keys)) == len(keys)
    assert all(normalized_key(key) == key for key in keys)


@pytest.mark.parametrize(
    ("text", "expected"),
    [("shift+ctrl+k", "Ctrl+Shift+K"), ("Ctrl++", "Ctrl++"), ("+", "+"), ("Ctrl+,", "Ctrl+,"),
     ("f5", "F5"), ("Alt+Ctrl+Del", "Ctrl+Alt+Del")],
)  # fmt: skip
def test_the_same_key_always_has_the_same_text(text, expected):
    assert normalized_key(text) == expected


def test_changing_replaces_all_the_keys_and_the_default_brings_them_back():
    custom = with_shortcut((), "split", "k")
    assert effective_shortcuts(custom)["split"] == ("K",)
    custom = with_shortcut(custom, "marker", "Q")  # ficou livre
    with pytest.raises(DomainValidationError, match="Pôr marcador"):
        with_shortcut(custom, "split", "Q")
    custom = with_shortcut(custom, "marker", None)
    assert effective_shortcuts(custom)["marker"] == ()
    custom = with_shortcut(custom, "split", "Q")
    assert custom == (("marker", ()),)
    assert effective_shortcuts(custom)["split"] == ("Q", "S", "Ctrl+B")


@pytest.mark.parametrize(
    "key", ["Esc", "Shift+Left", "Ctrl+C", "Alt+A", "Alt+F4", "Meta+K", "K, J", "", "Ctrl+B"]
)
def test_reserved_used_and_invalid_keys_are_refused(key):
    with pytest.raises(DomainValidationError):
        with_shortcut((), "marker", key)


def test_reading_never_fails_and_the_user_key_beats_a_default():
    custom = cleaned_shortcuts({"play": ("Q", "Esc"), "nova": ("J",), "quit": ("Q",)})
    assert custom == (("play", ("Q",)),)
    effective = effective_shortcuts(custom)
    assert effective["play"] == ("Q",) and "Q" not in effective["split"]
    keys = [key for group in effective.values() for key in group]
    assert len(set(keys)) == len(keys)


def test_settings_refuse_broken_shortcuts():
    with pytest.raises(DomainValidationError):
        AppSettings(shortcuts=(("play", ("Esc",)),))
