"""Enquadramento (zoom e foco) numa exportação de verdade: fonte metade vermelha, metade azul
num projeto vertical; a cor no centro da tela diz qual parte da imagem foi enquadrada."""

import subprocess
from fractions import Fraction
from itertools import pairwise

import pytest
from tests.integration.test_render_real import binaries, export, make, probe, project_with

from app.application.commands.timeline import (
    AddMediaToTimeline,
    SetAnimation,
    SetFraming,
    SetTransition,
    execute,
)
from app.application.use_cases import build_still_plan
from app.domain.project import FrameRate, Resolution
from app.domain.timeline import (
    AnimatedValue,
    Direction,
    Keyframe,
    Transition,
    TransitionKind,
    cover_zoom,
    fill_canvas,
)
from app.infrastructure.ffmpeg import FFmpegRenderer

pytestmark = pytest.mark.integration
__all__ = ["binaries", "make"]  # fixtures reaproveitadas

CENTER = (536, 956)  # centro da tela 1080x1920 (bloco de 8x8)


@pytest.fixture
def red_blue(make):
    return make(
        "vermelho_azul.mp4",
        "-f", "lavfi", "-i", "color=c=red:size=640x720:rate=30:d=3",
        "-f", "lavfi", "-i", "color=c=blue:size=640x720:rate=30:d=3",
        "-filter_complex", "hstack", "-c:v", "libx264", "-pix_fmt", "yuv420p",
    )  # fmt: skip


def rgb_at(binaries, path, frame, x, y):
    raw = subprocess.run(
        [str(binaries.ffmpeg), "-v", "error", "-i", str(path), "-vf",
         f"select=eq(n\\,{frame}),crop=8:8:{x}:{y},format=rgb24", "-frames:v", "1",
         "-f", "rawvideo", "-"],
        check=True, capture_output=True,
    ).stdout  # fmt: skip
    return tuple(sum(raw[i::3]) / (len(raw) / 3) for i in range(3))


def color_name(rgb):
    red, green, blue = rgb
    if max(rgb) < 40:
        return "preto"
    if red > 150 and blue < 80 and green < 80:
        return "vermelho"
    if blue > 150 and red < 80 and green < 80:
        return "azul"
    return f"outro {rgb}"


def vertical(binaries, path, frames=60):
    return project_with(
        binaries, [(path, frames)], rate=FrameRate.FPS_30,
        resolution=Resolution.VERTICAL_FULL_HD,
    )  # fmt: skip


def test_cover_zoom_with_focus_picks_each_half(binaries, red_blue, tmp_path):
    project = vertical(binaries, red_blue)
    clip = next(project.timeline.clips())
    zoom = cover_zoom(1280, 720, 1080, 1920)
    assert zoom == 317  # (16/9) ÷ (9/16) = 3,16…, arredondado para cima

    results = {}
    for focus in (250, 750):
        execute(project, SetFraming(clip.clip_id, zoom, focus, 500))
        output = export(binaries, project, tmp_path / f"foco{focus}.mp4")
        results[focus] = (
            color_name(rgb_at(binaries, output, 10, *CENTER)),
            color_name(rgb_at(binaries, output, 10, 0, 0)),  # canto: sem borda preta
        )
        streams, _ = probe(binaries, output)
        assert (streams["video"]["width"], streams["video"]["height"]) == (1080, 1920)
        assert int(streams["video"]["nb_read_frames"]) == 60

    assert results == {250: ("vermelho", "vermelho"), 750: ("azul", "azul")}


def test_animated_focus_pans_and_the_paused_frame_matches(binaries, red_blue, tmp_path):
    project = vertical(binaries, red_blue)
    clip = next(project.timeline.clips())
    execute(project, SetFraming(clip.clip_id, 316, 500, 500))
    pan = AnimatedValue(500, (Keyframe(Fraction(0), 250), Keyframe(Fraction(2), 750)))
    execute(project, SetAnimation(clip.clip_id, "focus_x", pan))

    output = export(binaries, project, tmp_path / "pan.mp4")

    assert color_name(rgb_at(binaries, output, 2, *CENTER)) == "vermelho"
    assert color_name(rgb_at(binaries, output, 57, *CENTER)) == "azul"
    renderer = FFmpegRenderer(binaries.ffmpeg)
    for frame, expected in ((2, "vermelho"), (57, "azul")):
        still = renderer.render_still(build_still_plan(project, frame), tmp_path / "quadros")
        # o quadro do preview é reduzido para caber em 960x540 (304x540): centro em 148,266
        assert color_name(rgb_at(binaries, still, 0, 148, 266)) == expected


def test_zoom_below_fit_leaves_black_around(binaries, red_blue, tmp_path):
    project = vertical(binaries, red_blue, frames=15)
    clip = next(project.timeline.clips())
    execute(project, SetFraming(clip.clip_id, 50, 250, 500))

    output = export(binaries, project, tmp_path / "pequeno.mp4")

    # imagem com 540 px de largura e o ponto a 25% dela no centro: 405 a 945 px
    assert color_name(rgb_at(binaries, output, 5, *CENTER)) == "vermelho"
    assert color_name(rgb_at(binaries, output, 5, 800, 956)) == "azul"
    assert color_name(rgb_at(binaries, output, 5, 1000, 956)) == "preto"
    assert color_name(rgb_at(binaries, output, 5, 100, 956)) == "preto"
    assert color_name(rgb_at(binaries, output, 5, 536, 100)) == "preto"


def test_wipe_between_two_differently_framed_clips(binaries, red_blue, tmp_path):
    project = vertical(binaries, red_blue, frames=45)
    media_id = project.media[0].media_id
    # o segundo começa 1 s dentro da gravação: sobra para a transição
    execute(project, AddMediaToTimeline(media_id, start=45, source_in=Fraction(1), duration=45))
    first, second = sorted(project.timeline.tracks[0].clips, key=lambda c: c.start)
    execute(project, SetFraming(first.clip_id, 316, 250, 500))
    execute(project, SetFraming(second.clip_id, 316, 750, 500))
    execute(
        project, SetTransition(first.clip_id, Transition(TransitionKind.WIPE, 10, Direction.LEFT))
    )

    output = export(binaries, project, tmp_path / "wipe.mp4")

    assert int(probe(binaries, output)[0]["video"]["nb_read_frames"]) == 90
    assert color_name(rgb_at(binaries, output, 20, *CENTER)) == "vermelho"
    assert color_name(rgb_at(binaries, output, 75, *CENTER)) == "azul"


def test_animated_zoom_grows_smoothly_from_fit_to_cover(binaries, red_blue, tmp_path):
    project = vertical(binaries, red_blue)
    clip = next(project.timeline.clips())
    execute(project, SetFraming(clip.clip_id, 100, 250, 500))
    grow = AnimatedValue(100, (Keyframe(Fraction(0), 100), Keyframe(Fraction(2), 317)))
    execute(project, SetAnimation(clip.clip_id, "zoom", grow))

    output = export(binaries, project, tmp_path / "zoom.mp4")

    assert int(probe(binaries, output)[0]["video"]["nb_read_frames"]) == 60
    assert color_name(rgb_at(binaries, output, 0, 0, 0)) == "preto"
    assert color_name(rgb_at(binaries, output, 0, *CENTER)) == "vermelho"
    # perto do fim (zoom ~310%) a largura já cobre; a altura só cobre em 317%
    assert color_name(rgb_at(binaries, output, 58, 0, 956)) == "vermelho"
    assert color_name(rgb_at(binaries, output, 58, *CENTER)) == "vermelho"
    # borda esquerda da imagem na linha do centro, quadro a quadro: só anda para a esquerda
    rows = subprocess.run(
        [str(binaries.ffmpeg), "-v", "error", "-i", str(output), "-vf",
         "crop=1080:2:0:960,format=gray", "-f", "rawvideo", "-"],
        check=True, capture_output=True,
    ).stdout  # fmt: skip
    edges = []
    for number in range(60):
        row = rows[number * 2160 : number * 2160 + 1080]  # 1ª das 2 linhas (yuv420p)
        edges.append(next(x for x, value in enumerate(row) if value > 40))
    assert edges[0] == pytest.approx(270, abs=2)  # 540 - 1080 x 25%
    assert edges[-1] == 0
    assert all(later <= earlier for earlier, later in pairwise(edges))


def test_wide_project_converted_to_vertical_fills_the_screen(binaries, red_blue, tmp_path):
    project = project_with(
        binaries, [(red_blue, 30)], rate=FrameRate.FPS_30, resolution=Resolution.HD_720
    )
    old = (project.resolution.width, project.resolution.height)
    project.change_resolution(Resolution.VERTICAL_FULL_HD)
    project.set_timeline(fill_canvas(project.timeline, project.media_by_id, old, (1080, 1920)))

    output = export(binaries, project, tmp_path / "vertical.mp4")

    streams, _ = probe(binaries, output)
    assert (streams["video"]["width"], streams["video"]["height"]) == (1080, 1920)
    # foco no centro: o meio da gravação, vermelho à esquerda e azul à direita, sem bordas
    for x, y, expected in ((100, 956, "vermelho"), (980, 956, "azul"), (0, 0, "vermelho"),
                           (1072, 1912, "azul")):  # fmt: skip
        assert color_name(rgb_at(binaries, output, 10, x, y)) == expected
