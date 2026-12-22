"""Movimento das legendas: começo, repouso, ritmo em segundos e nada sorteado."""

import pytest

from app.domain.captions import CaptionAnimation as Kind
from app.domain.captions import CaptionStyle
from app.domain.captions.motion import REST, caption_pose, spread_words

STARTS = (0, 20, 40)


def poses(kind, length=90, fps=30.0, letters=30, starts=STARTS, **fields):
    style = CaptionStyle(animation=kind, **fields)
    return [caption_pose(style, n, length, fps, starts, letters) for n in range(length)]


def test_without_animation_nothing_moves():
    assert set(poses(Kind.NONE)) == {REST}


@pytest.mark.parametrize("kind", [Kind.ZOOM, Kind.BOUNCE])
def test_entrances_end_and_follow_the_speed_in_seconds(kind):
    def moving(**kwargs):
        return sum(pose != REST for pose in poses(kind, **kwargs))

    normal = moving()
    assert 5 < normal < 20
    assert moving(animation_speed=50) == pytest.approx(2 * normal, abs=2)
    assert moving(fps=60.0) == pytest.approx(2 * normal, abs=2)
    assert moving(length=6) <= 3  # numa legenda curta, metade do tempo é parada
    assert set(poses(kind, animation_intensity=0)) == {REST}


def test_beat_pulses_on_every_word():
    scales = [pose.scale for pose in poses(Kind.BEAT)]
    assert [n for n, s in enumerate(scales) if s == max(scales)] == list(STARTS)
    assert scales[19] == scales[89] == 1 and max(scales) == 1.12


def test_shake_is_always_the_same_and_stays_close():
    first = poses(Kind.SHAKE)
    assert first == poses(Kind.SHAKE) and len(set(first)) > 20
    assert max(abs(pose.x) for pose in first) <= 0.08


def test_typing_starts_with_one_letter_and_finishes_in_time():
    seen = [pose.letters for pose in poses(Kind.TYPEWRITER, letters=60)]
    assert seen[0] == 1 and seen[int(90 * 0.8) + 1] is None
    shown = [n for n in seen if n is not None]
    assert shown == sorted(shown)


def test_words_appear_in_order_and_the_first_one_at_once():
    seen = poses(Kind.WORD_BY_WORD, starts=(6, 20, 40))
    assert seen[0].words[0] > 0 and seen[0].words[1:] == (0, 0)
    assert seen[25].words == (1, 1, 0) and seen[50] == REST


def test_words_without_times_share_the_caption():
    assert spread_words(["oi", "pessoal", "ei"], 70) == (0, 15, 55)
    assert spread_words([], 10) == ()
