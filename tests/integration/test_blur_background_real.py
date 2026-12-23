"""Fundo borrado numa exportação de verdade: gravação azul com uma faixa branca à direita e, na
ponta esquerda, vermelha (a parte que fica fora do recorte)."""

from fractions import Fraction

import pytest
from tests.integration.test_framing_real import color_name, rgb_at
from tests.integration.test_render_real import binaries, export, make, probe, project_with

from app.application.commands.timeline import (
    AddMediaToTimeline,
    SetAnimation,
    SetBlurBackground,
    SetLayout,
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
    Transition,
    TransitionKind,
)
from app.infrastructure.ffmpeg import FFmpegRenderer

pytestmark = pytest.mark.integration
__all__ = ["binaries", "make"]
WIDE = Layout(None, 178, 500, 500, blur_background=True)  # a imagem ocupa as linhas 419 a 1500


@pytest.fixture
def recording(make):
    return make(
        "live.mp4", "-f", "lavfi", "-i", "color=c=blue:size=1280x720:rate=30:d=4",
        "-vf", "drawbox=x=0:y=0:w=200:h=720:color=red:t=fill,"
        "drawbox=x=640:y=0:w=640:h=720:color=white:t=fill",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
    )  # fmt: skip


def project_of(binaries, path, frames=20):
    return project_with(
        binaries, [(path, frames)], rate=FrameRate.FPS_30, resolution=Resolution.VERTICAL_FULL_HD
    )


def is_blue(rgb):
    return rgb[2] > 180 and rgb[0] < 60


def test_the_bars_are_the_picture_itself_blurred(binaries, recording, tmp_path):
    project = project_of(binaries, recording)
    clip = next(project.timeline.clips())
    execute(project, SetLayout(clip.clip_id, WIDE))
    output = export(binaries, project, tmp_path / "borrado.mp4")
    streams, _ = probe(binaries, output)
    assert (streams["video"]["width"], streams["video"]["height"]) == (1080, 1920)
    assert int(streams["video"]["nb_read_frames"]) == 20
    for row in (4, 200, 1700, 1912):  # azul de um lado, claro do outro; nada preto ou vermelho
        assert is_blue(rgb_at(binaries, output, 10, 20, row))
        assert min(rgb_at(binaries, output, 10, 1050, row)) > 200
    # a divisa azul e branca é um degrau na imagem e uma passagem suave no fundo
    assert is_blue(rgb_at(binaries, output, 10, 520, 960))
    assert min(rgb_at(binaries, output, 10, 552, 960)) > 200
    assert 60 < rgb_at(binaries, output, 10, 520, 200)[0] < 200
    still = FFmpegRenderer(binaries.ffmpeg).render_still(
        build_still_plan(project, 10), tmp_path / "quadros"
    )
    assert is_blue(rgb_at(binaries, still, 0, 8, 20))
    execute(project, SetBlurBackground(clip.clip_id, False))
    plain = export(binaries, project, tmp_path / "preto.mp4")
    assert color_name(rgb_at(binaries, plain, 10, 20, 200)) == "preto"


def test_it_works_untouched_animated_and_in_a_transition(binaries, recording, tmp_path):
    project = project_of(binaries, recording, 30)
    media_id = project.media[0].media_id
    execute(project, AddMediaToTimeline(media_id, start=30, source_in=Fraction(1), duration=30))
    first, second = sorted(project.timeline.tracks[0].clips, key=lambda c: c.start)
    execute(project, SetBlurBackground(first.clip_id, True))  # zoom 100%, o padrão
    execute(project, SetLayout(second.clip_id, WIDE))
    execute(project, SetTransition(
        first.clip_id, Transition(TransitionKind.WIPE, 6, Direction.LEFT)))  # fmt: skip
    end = Fraction(2)
    slide = AnimatedValue(300, (Keyframe(Fraction(1), 300), Keyframe(end, 900)))
    execute(project, SetAnimation(second.clip_id, "focus_x", slide))
    output = export(binaries, project, tmp_path / "misto.mp4")
    assert int(probe(binaries, output)[0]["video"]["nb_read_frames"]) == 60
    assert is_blue(rgb_at(binaries, output, 10, 20, 200))
    assert is_blue(rgb_at(binaries, output, 36, 540, 200))  # o fundo acompanha o foco
    assert min(rgb_at(binaries, output, 58, 540, 200)) > 200


def test_a_photo_gets_it_too(binaries, make, tmp_path):
    photo = make(
        "foto.png", "-f", "lavfi", "-i", "color=c=blue:size=1600x900", "-frames:v", "1"
    )  # fmt: skip
    project = project_of(binaries, photo)
    clip = next(project.timeline.clips())
    assert project.media[0].info.is_photo
    execute(project, SetBlurBackground(clip.clip_id, True))
    output = export(binaries, project, tmp_path / "foto.mp4")
    assert int(probe(binaries, output)[0]["video"]["nb_read_frames"]) == 20
    for row in (4, 300, 960, 1912):
        assert is_blue(rgb_at(binaries, output, 15, 540, row))
