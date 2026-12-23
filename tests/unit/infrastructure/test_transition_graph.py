"""Texto do grafo das transições: medidas em fração da tela, quadro 0 intacto e trocas únicas."""

import re
from fractions import Fraction

import pytest

from app.domain.export.plan import RenderError
from app.domain.timeline import TransitionKind
from app.infrastructure.ffmpeg.transition_graph import transition_chain
from app.infrastructure.ffmpeg.transition_moves import MOVES
from app.infrastructure.ffmpeg.transition_parts import levels
from app.infrastructure.ffmpeg.transition_shapes import SHAPES

OWN = ("whip", "spin", "glitch", "rgb_split", "light", "distort", *MOVES, *SHAPES)


def chain(kind, direction="left", frames=15, size=(1280, 720)):
    return transition_chain(kind, direction, frames, Fraction(30), size, "v3")


@pytest.mark.parametrize("kind", list(TransitionKind))
@pytest.mark.parametrize("frames", [1, 2, 15])
def test_every_kind_has_a_chain_with_the_exact_length(kind, frames):
    text = chain(kind.value, frames=frames)
    assert text.count("[v3a]") == text.count("[v3b]") == 1
    assert text.endswith(f"trim=end_frame={frames},setpts=PTS-STARTPTS[v3]")
    made = re.findall(r"\[(v3\w*)\](?=;|$)", text)
    assert len(made) == len(set(made))  # nenhum nome repetido


def test_unknown_kind_is_refused():
    with pytest.raises(RenderError, match="desconhecida"):
        chain("estrela")


@pytest.mark.parametrize("kind", OWN)
def test_own_kinds_are_the_same_every_time(kind):
    assert chain(kind) == chain(kind)


def test_the_first_frame_has_no_effect_and_the_strongest_is_in_the_middle():
    seen = {}
    text = levels(16, lambda force: f"x={force}")
    for force, when in re.findall(r"x=([\d.]+):enable='([^']+)'", text):
        for start, end in re.findall(r"between\(n,(\d+),(\d+)\)", when):
            for n in range(int(start), int(end) + 1):
                assert n not in seen  # um grau por quadro
                seen[n] = float(force)
    assert 0 not in seen and max(seen, key=seen.get) == 8 and seen[8] == 1


def test_blur_follows_the_screen_size():
    def strongest(size):
        return max(float(v) for v in re.findall(r"sigma=([\d.]+)", chain("whip", size=size)))

    assert strongest((1920, 1080)) == pytest.approx(3 * strongest((640, 360)), rel=0.01)
