"""Direção e velocidade da imagem, com o que costuma enganar a conta."""

import math

import pytest

from app.domain.movement import HEIGHT, RATE, WIDTH, movement, sudden_change
from app.domain.timeline import Direction


def scene(x, y):
    """Imagem sem repetição, em qualquer ponto do plano."""
    value = sum(
        math.sin(x * a + y * b + c) * d
        for a, b, c, d in ((0.11, 0.05, 1, 40), (0.047, 0.13, 2, 35), (0.23, 0.19, 3, 20),
                           (0.017, 0.031, 4, 25))
    )  # fmt: skip
    return max(0, min(255, round(128 + value)))


def picture(dx=0.0, dy=0.0, hud=False, bars=0, crowd=0.0):
    data = bytearray()
    for y in range(HEIGHT):
        for x in range(WIDTH):
            if x < bars or x >= WIDTH - bars:
                data.append(0)
            elif hud and (y < 8 or (x < 14 and y > 40)):
                data.append(230 if (x // 3 + y // 2) % 2 else 30)
            elif crowd and 36 <= x < 60 and 18 <= y < 40:
                data.append(scene(x - crowd + 500, y))
            else:
                data.append(scene(x - dx, y - dy))
    return bytes(data)


def pan(dx=0.0, dy=0.0, count=12, **extra):
    """O conteúdo anda ``dx``, ``dy`` pontos por quadro."""
    return [picture(i * dx, i * dy, **extra) for i in range(count)]


@pytest.mark.parametrize(
    ("dx", "dy", "direction"),
    [
        (3, 0, Direction.RIGHT),
        (-3, 0, Direction.LEFT),
        (0, 2, Direction.DOWN),
        (0, -2, Direction.UP),
    ],
)
def test_direction_is_where_the_picture_goes(dx, dy, direction):
    found = movement(pan(dx, dy))
    assert found.direction is direction
    side = WIDTH if dx else HEIGHT
    assert found.speed == pytest.approx(abs(dx or dy) * RATE / side, rel=0.2)


def test_scoreboard_and_black_bars_do_not_hide_the_movement():
    assert movement(pan(-4, 0, hud=True)).direction is Direction.LEFT
    assert movement(pan(4, 0, bars=20)).direction is Direction.RIGHT
    assert movement(pan(0, -2, bars=20)).direction is Direction.UP


def test_diagonal_and_perspective_still_have_a_main_direction():
    assert movement(pan(-4, 1)).direction is Direction.LEFT
    assert movement(pan(-0.5, -1.5, hud=True)).direction is Direction.UP


def test_no_movement_when_there_is_none_or_it_is_not_the_whole_picture():
    assert movement(pan(0, 0)) is None
    assert movement(pan(0.3, 0)) is None  # devagar demais
    assert movement([bytes([90]) * WIDTH * HEIGHT] * 12) is None  # lisa
    assert movement([bytes(WIDTH * HEIGHT)] * 12) is None  # preta
    assert movement([picture(crowd=i * 3.0 + 1) for i in range(12)]) is None  # só um personagem
    stripes = [
        bytes(200 if (x - i * 3) // 6 % 2 else 60 for _y in range(HEIGHT) for x in range(WIDTH))
        for i in range(12)
    ]
    assert movement(stripes) is None  # padrão repetido: encaixa em vários lugares


def test_too_few_or_broken_frames_give_nothing():
    assert movement([]) is None and movement(pan(3, 0, count=3)) is None
    assert movement([b"abc"] * 12) is None
    assert not sudden_change([]) and not sudden_change([b"", b""] * 4)


def test_changing_back_and_forth_is_not_a_direction():
    shaky = [picture(dx) for dx in (0, 2, 5, 2, -2, -5, -1, 3, 6, 2, -3, 0)]
    assert movement(shaky) is None


def test_sudden_change_needs_a_peak():
    calm = pan(0.5, 0, count=10)
    assert not sudden_change(calm)
    flash = [*calm[:5], bytes([250]) * WIDTH * HEIGHT, *calm[6:]]
    assert sudden_change(flash)
    noisy = [bytes((x * 7 + i * 91) % 256 for x in range(WIDTH * HEIGHT)) for i in range(10)]
    assert not sudden_change(noisy)  # tudo agitado: nenhum instante se destaca
