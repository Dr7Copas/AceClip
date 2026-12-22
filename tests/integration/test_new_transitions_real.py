"""Transições da 9.11 no vídeo exportado: começam no clipe que sai, terminam no que entra, não
mexem nos vizinhos, e o preview mostra o mesmo que a exportação."""

from fractions import Fraction

import pytest
from PySide6.QtGui import QImage
from tests.integration.test_effect_preview_real import difference, gray, moving, videos
from tests.integration.test_render_real import binaries, export, make, project_with

from app.application.commands.timeline import AddMediaToTimeline, SetTransition, execute
from app.application.use_cases import build_still_plan
from app.application.use_cases.effect_preview import chunk_plan, effect_chunks
from app.application.use_cases.transition_samples import SAMPLE_PICTURES, sample_plan
from app.domain.project import FrameRate, Resolution
from app.domain.timeline import Direction, Transition, TransitionKind
from app.infrastructure.ffmpeg import FFmpegRenderer, FFprobeMediaProber

__all__ = ["binaries", "make"]
pytestmark = pytest.mark.integration
SHOT, LENGTH = 40, 15
WINDOWS = (
    (TransitionKind.WHIP, Direction.DOWN),
    (TransitionKind.SPIN, Direction.RIGHT),
    (TransitionKind.GLITCH, Direction.LEFT),
    (TransitionKind.RGB_SPLIT, Direction.LEFT),
    (TransitionKind.LIGHT, Direction.RIGHT),
    (TransitionKind.DISTORT, Direction.LEFT),
)


def shots(binaries, make, resolution, rate):
    """Sete tomadas de 40 quadros, alternando dois vídeos bem diferentes."""
    first = moving(make, "a.mp4", 8)
    other = make(
        "b.mp4", "-f", "lavfi", "-i", "mandelbrot=s=640x360:r=30:start_scale=0.05", "-t", "8",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
    )  # fmt: skip
    project = project_with(binaries, [(first, SHOT)], rate=rate, resolution=resolution)
    second = FFprobeMediaProber(binaries.ffprobe).probe(other)
    project.add_media(second)
    for index in range(1, len(WINDOWS) + 1):
        media = second if index % 2 else project.media[0]
        place = AddMediaToTimeline(
            media.media_id, start=index * SHOT, source_in=Fraction(index), duration=SHOT
        )
        execute(project, place)
    return project


@pytest.mark.parametrize(
    ("resolution", "rate"),
    [(Resolution.HD_720, FrameRate.FPS_30), (Resolution.VERTICAL_FULL_HD, FrameRate.NTSC_29_97)],
)
def test_windows_start_and_end_clean_and_match_the_preview(
    binaries, make, tmp_path, resolution, rate
):
    project = shots(binaries, make, resolution, rate)
    plain = gray(binaries, export(binaries, project, tmp_path / "seco.mp4"))
    for clip, (kind, direction) in zip(videos(project), WINDOWS, strict=False):
        execute(project, SetTransition(clip.clip_id, Transition(kind, LENGTH, direction)))
    result = gray(binaries, export(binaries, project, tmp_path / "com.mp4"))

    assert len(result) == len(plain) == 7 * SHOT
    for number, (kind, _direction) in enumerate(WINDOWS, start=1):
        first, after = number * SHOT - LENGTH // 2, number * SHOT + (LENGTH + 1) // 2
        for frame in (first - 1, first, after, after + 1):
            assert difference(result[frame], plain[frame]) < 2.5, (kind, frame - first)
        middle = result[(first + after) // 2]
        assert difference(middle, plain[first]) > 8 and difference(middle, plain[after]) > 8, kind

    renderer = FFmpegRenderer(binaries.ffmpeg)
    for number, (kind, _direction) in enumerate(WINDOWS, start=1):
        frame = number * SHOT - LENGTH // 2 + 5  # antes do meio, com o efeito já forte
        still = renderer.render_still(build_still_plan(project, frame), tmp_path / "quadros")
        (paused,) = gray(binaries, still)
        error = difference(paused, result[frame])
        assert error < 5, (kind, error)
        if kind is not TransitionKind.GLITCH:  # o glitch segura o mesmo desenho por quadros
            assert error < min(difference(paused, result[frame + n]) for n in (-1, 1)), kind

    seen = 0
    for chunk in effect_chunks(project):
        path = renderer.render_preview(chunk_plan(project, chunk), tmp_path / "efeitos")
        for offset, picture in enumerate(gray(binaries, path)[: chunk.end - chunk.start]):
            assert difference(picture, result[chunk.start + offset]) < 6, chunk.start + offset
            seen += 1
    assert seen >= LENGTH * len(WINDOWS)


def test_every_kind_has_a_moving_sample(binaries, make, tmp_path):
    project = shots(binaries, make, Resolution.HD_720, FrameRate.FPS_30)
    renderer = FFmpegRenderer(binaries.ffmpeg)
    clip = videos(project)[0]
    for kind in TransitionKind:
        plan = sample_plan(project, clip.clip_id, kind, Direction.LEFT)
        path = renderer.render_strip(plan, SAMPLE_PICTURES, tmp_path / "amostras")
        image = QImage(str(path))
        assert (image.width(), image.height()) == (320 * SAMPLE_PICTURES, 180), kind
        cells = [image.copy(i * 320, 0, 320, 180) for i in (0, 5, 11)]
        assert cells[0] != cells[1] != cells[2], kind
        assert renderer.render_strip(plan, SAMPLE_PICTURES, tmp_path / "amostras") == path
