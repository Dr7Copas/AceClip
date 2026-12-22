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


def test_the_strong_point_of_builtin_sounds_is_where_they_are_loudest():
    for sound in BUILTIN_SOUNDS:
        samples, window = sound.synth(), 960  # 20 ms
        levels = [
            sum(v * v for v in samples[i : i + window])
            for i in range(0, len(samples) - window, window // 4)
        ]
        strong = levels[min(len(levels) - 1, max(0, round(sound.sync_seconds * 200) - 2))]
        assert strong > max(levels) / 4, sound.name
