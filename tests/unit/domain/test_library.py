from pathlib import Path

from app.domain.library import BUILTIN_SOUNDS, LibraryItem, LibraryKind, Origin


def test_builtin_sounds_are_deterministic_and_within_range():
    assert len({s.item_id for s in BUILTIN_SOUNDS}) == len(BUILTIN_SOUNDS)
    for sound in BUILTIN_SOUNDS:
        first, second = sound.synth(), sound.synth()
        assert first == second and 0.1 * 48_000 < len(first) < 3 * 48_000
        assert 0.79 < max(abs(v) for v in first) <= 0.8


def test_only_user_items_can_leave_the_library():
    user = LibraryItem("a", LibraryKind.SOUND, "a", Path("a.wav"), Origin.USER)
    ours = LibraryItem("b", LibraryKind.SOUND, "b", Path("b.wav"), Origin.ACECLIP)
    assert user.removable and not ours.removable
