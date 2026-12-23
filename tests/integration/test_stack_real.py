"""Empilhado numa exportação de verdade: a webcam (vermelha) e o jogo (azul) estão numa imagem
verde. Se um recorte sair do lugar, aparece verde."""

from fractions import Fraction

import pytest
from tests.integration.test_framing_real import color_name, rgb_at
from tests.integration.test_render_real import binaries, export, make, probe, project_with

from app.application.commands.timeline import (
    AddMediaToTimeline,
    SetAnimation,
    SetLayout,
    SetSpeed,
    SetTransition,
    execute,
)
from app.application.use_cases import build_still_plan
from app.domain.project import FrameRate, Resolution
from app.domain.timeline import (
    AnimatedValue,
    Direction,
    Keyframe,
    Layout,
    Stack,
    Transition,
    TransitionKind,
)
from app.domain.timeline.layout import moved, placed, stack_shapes
from app.infrastructure.ffmpeg import FFmpegRenderer

pytestmark = pytest.mark.integration
__all__ = ["binaries", "make"]

SOURCE, CANVAS = (1280, 720), (1080, 1920)
CAM = (40, 40, 360, 220)  # x, y, largura, altura na gravação
GAME = (440, 0, 480, 720)
EDGE = 610  # a divisão em 320‰ fica na linha 614


@pytest.fixture
def recording(make):
    return make(
        "live.mp4", "-f", "lavfi", "-i", "color=c=0x00c000:size=1280x720:rate=30:d=4",
        "-vf", "drawbox=x={}:y={}:w={}:h={}:color=red:t=fill,".format(*CAM)
        + "drawbox=x={}:y={}:w={}:h={}:color=blue:t=fill".format(*GAME),
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
    )  # fmt: skip


def inside(box, shape):
    """O maior recorte com essa proporção dentro da caixa, com 6 pontos de folga."""
    x, y, w, h = box
    center = ((x + w / 2) / 1280 * 10_000, (y + h / 2) / 720 * 10_000)
    width = min((w - 12) / 1280 * 10_000, (h - 12) / 720 * 10_000 * shape)
    return placed(center, width, shape)


def stack_at(split=320):
    top, bottom = stack_shapes(split, SOURCE, CANVAS)
    return Stack(inside(CAM, top), inside(GAME, bottom), split)


def project_of(binaries, path, frames=30):
    return project_with(
        binaries, [(path, frames)], rate=FrameRate.FPS_30, resolution=Resolution.VERTICAL_FULL_HD
    )


def colors(binaries, video, frame, points):
    return [color_name(rgb_at(binaries, video, frame, *point)) for point in points]


TOP = ((0, 0), (1072, 0), (0, EDGE - 12), (1072, EDGE - 12), (536, 300))
BOTTOM = ((0, 620), (1072, 620), (0, 1912), (1072, 1912), (536, 1200))


def test_each_part_shows_only_its_crop(binaries, recording, tmp_path):
    project = project_of(binaries, recording)
    clip = next(project.timeline.clips())
    execute(project, SetLayout(clip.clip_id, Layout(stack_at())))
    output = export(binaries, project, tmp_path / "pilha.mp4")
    streams, _ = probe(binaries, output)
    assert (streams["video"]["width"], streams["video"]["height"]) == CANVAS
    assert int(streams["video"]["nb_read_frames"]) == 30
    assert colors(binaries, output, 10, TOP) == ["vermelho"] * 5
    assert colors(binaries, output, 10, BOTTOM) == ["azul"] * 5
    still = FFmpegRenderer(binaries.ffmpeg).render_still(
        build_still_plan(project, 10), tmp_path / "quadros"
    )  # 304x540: a divisão fica na linha 172
    assert colors(binaries, still, 0, ((0, 0), (290, 160))) == ["vermelho"] * 2
    assert colors(binaries, still, 0, ((0, 180), (290, 530))) == ["azul"] * 2


def test_moving_a_crop_out_of_place_shows_the_background(binaries, recording, tmp_path):
    project = project_of(binaries, recording, 10)
    clip = next(project.timeline.clips())
    good = stack_at()
    wrong = Stack(moved(good.top, 3000, 0), good.bottom, good.split)
    execute(project, SetLayout(clip.clip_id, Layout(wrong)))
    output = export(binaries, project, tmp_path / "errado.mp4")
    assert color_name(rgb_at(binaries, output, 5, 536, 300)) not in ("vermelho", "preto")
    assert colors(binaries, output, 5, BOTTOM) == ["azul"] * 5


def test_zoom_speed_and_a_transition_work_over_the_stack(binaries, recording, tmp_path):
    project = project_of(binaries, recording, 30)
    media_id = project.media[0].media_id
    execute(project, AddMediaToTimeline(media_id, start=30, source_in=Fraction(1), duration=30))
    first, second = sorted(project.timeline.tracks[0].clips, key=lambda c: c.start)
    execute(project, SetLayout(first.clip_id, Layout(stack_at())))
    execute(project, SetLayout(second.clip_id, Layout(None, 317, 531, 500)))  # só o jogo
    grow = AnimatedValue(100, (Keyframe(Fraction(0), 100), Keyframe(Fraction(1, 2), 200)))
    execute(project, SetAnimation(first.clip_id, "zoom", grow))
    execute(project, SetTransition(
        first.clip_id, Transition(TransitionKind.WIPE, 6, Direction.LEFT)))  # fmt: skip
    output = export(binaries, project, tmp_path / "misto.mp4")
    assert int(probe(binaries, output)[0]["video"]["nb_read_frames"]) == 60
    assert color_name(rgb_at(binaries, output, 0, 536, 560)) == "vermelho"
    # em 200% pelo centro, a divisão desce da linha 614 para 268
    assert color_name(rgb_at(binaries, output, 20, 536, 200)) == "vermelho"
    assert color_name(rgb_at(binaries, output, 20, 536, 330)) == "azul"
    assert colors(binaries, output, 50, ((0, 0), (536, 200), (1072, 1912))) == ["azul"] * 3


def test_speed_keeps_both_parts(binaries, recording, tmp_path):
    project = project_of(binaries, recording, 60)
    clip = next(project.timeline.clips())
    execute(project, SetLayout(clip.clip_id, Layout(stack_at(500))))
    execute(project, SetSpeed(clip.clip_id, Fraction(2)))
    output = export(binaries, project, tmp_path / "rapido.mp4")
    assert int(probe(binaries, output)[0]["video"]["nb_read_frames"]) == 30
    assert colors(binaries, output, 28, ((536, 940), (536, 970))) == ["vermelho", "azul"]


def test_another_format_covers_without_stretching(binaries, recording, tmp_path):
    project = project_of(binaries, recording, 10)
    clip = next(project.timeline.clips())
    execute(project, SetLayout(clip.clip_id, Layout(stack_at())))
    project.change_resolution(Resolution(1080, 1080))
    output = export(binaries, project, tmp_path / "quadrado.mp4")
    assert colors(binaries, output, 5, ((0, 0), (1072, 330))) == ["vermelho"] * 2
    assert colors(binaries, output, 5, ((0, 352), (1072, 1072))) == ["azul"] * 2
