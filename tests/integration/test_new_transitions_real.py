"""Transições da 9.11 e da 9.25 no vídeo exportado: começam no clipe que sai, terminam no que
entra, não mexem nos vizinhos, e o preview mostra o mesmo que a exportação."""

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
K, D = TransitionKind, Direction
WIDE = (Resolution.HD_720, FrameRate.FPS_30)
TALL = (Resolution.VERTICAL_FULL_HD, FrameRate.NTSC_29_97)
FIRST = (
    (K.WHIP, D.DOWN), (K.SPIN, D.RIGHT), (K.GLITCH, D.LEFT), (K.RGB_SPLIT, D.LEFT),
    (K.LIGHT, D.RIGHT), (K.DISTORT, D.LEFT),
)  # fmt: skip
NEW = (
    ((K.GRAY, D.LEFT), (K.DISSOLVE, D.LEFT), (K.CIRCLE_CLOSE, D.LEFT), (K.CLOCK, D.LEFT),
     (K.DIAGONAL, D.LEFT), (K.DOORS_OPEN, D.LEFT), (K.DOORS_CLOSE, D.LEFT)),
    ((K.SQUEEZE, D.LEFT), (K.WINDOW, D.LEFT), (K.SMOOTH, D.UP), (K.COVER, D.RIGHT),
     (K.REVEAL, D.DOWN), (K.WIND, D.UP), (K.BLINDS, D.RIGHT)),
    ((K.PUNCH, D.LEFT), (K.SHAKE, D.LEFT), (K.FLIP, D.LEFT), (K.TV_OFF, D.LEFT),
     (K.SPLIT, D.LEFT), (K.FILM_BURN, D.LEFT), (K.LIQUID, D.RIGHT)),
    ((K.DIAMOND, D.LEFT), (K.HEART, D.LEFT), (K.STAR, D.LEFT), (K.CHECKER, D.LEFT),
     (K.DOTS, D.LEFT), (K.SPIRAL, D.LEFT), (K.INK, D.LEFT)),
)  # fmt: skip


def shots(binaries, make, resolution, rate, cuts=6):
    """Tomadas de 40 quadros, alternando dois vídeos bem diferentes."""
    first = moving(make, "a.mp4", 8)
    other = make(
        "b.mp4", "-f", "lavfi", "-i", "mandelbrot=s=640x360:r=30:start_scale=0.05", "-t", "8",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
    )  # fmt: skip
    project = project_with(binaries, [(first, SHOT)], rate=rate, resolution=resolution)
    second = FFprobeMediaProber(binaries.ffprobe).probe(other)
    project.add_media(second)
    for index in range(1, cuts + 1):
        media = second if index % 2 else project.media[0]
        place = AddMediaToTimeline(
            media.media_id, start=index * SHOT, source_in=Fraction(index, 2), duration=SHOT
        )
        execute(project, place)
    return project


@pytest.mark.parametrize(
    ("screen", "chosen"),
    [(WIDE, FIRST), (TALL, FIRST), *zip((WIDE, TALL, TALL, WIDE), NEW, strict=True)],
)
def test_windows_start_and_end_clean_and_match_the_preview(
    binaries, make, tmp_path, screen, chosen
):
    project = shots(binaries, make, *screen, len(chosen))
    plain = gray(binaries, export(binaries, project, tmp_path / "seco.mp4"))
    for clip, (kind, direction) in zip(videos(project), chosen, strict=False):
        execute(project, SetTransition(clip.clip_id, Transition(kind, LENGTH, direction)))
    result = gray(binaries, export(binaries, project, tmp_path / "com.mp4"))

    assert len(result) == len(plain) == (len(chosen) + 1) * SHOT
    for number, (kind, _direction) in enumerate(chosen, start=1):
        first, after = number * SHOT - LENGTH // 2, number * SHOT + (LENGTH + 1) // 2
        for frame in (first - 1, first, after, after + 1):
            assert difference(result[frame], plain[frame]) < 2.5, (kind, frame - first)
        middle = result[(first + after) // 2]
        assert difference(middle, plain[first]) > 4 and difference(middle, plain[after]) > 4, kind

    renderer = FFmpegRenderer(binaries.ffmpeg)
    for number, (kind, _direction) in enumerate(chosen, start=1):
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
    assert seen >= LENGTH * len(chosen)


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


def test_no_kind_was_left_out():
    tested = {kind for group in (FIRST, *NEW) for kind, _direction in group}
    old = {"fade", "wipe", "slide", "fade_black", "flash", "zoom", "pixelate", "circle", "blur"}
    assert {kind.value for kind in TransitionKind} == {kind.value for kind in tested} | old


def test_shapes_keep_the_colors_of_both_clips(binaries, make, tmp_path):
    """A máscara vale igual para o brilho e para a cor: nada de cor fora do lugar."""
    paths = [
        make(f"{name}.mp4", "-f", "lavfi", "-i", f"color=c={name}:s=640x360:r=30:d=4",
             "-c:v", "libx264", "-pix_fmt", "yuv420p")
        for name in ("red", "blue")
    ]  # fmt: skip
    project = project_with(
        binaries, [(paths[0], SHOT)], rate=FrameRate.FPS_30, resolution=Resolution.HD_720
    )
    second = FFprobeMediaProber(binaries.ffprobe).probe(paths[1])
    project.add_media(second)
    execute(project, AddMediaToTimeline(
        second.media_id, start=SHOT, source_in=Fraction(1), duration=SHOT))  # fmt: skip
    clip = videos(project)[0]
    for kind in (K.DIAMOND, K.HEART, K.STAR, K.LIQUID):
        execute(project, SetTransition(clip.clip_id, Transition(kind, LENGTH, D.LEFT)))
        still = FFmpegRenderer(binaries.ffmpeg).render_still(
            build_still_plan(project, SHOT - 2), tmp_path / "quadros"
        )
        image = QImage(str(still)).scaled(96, 54)
        colors = [image.pixelColor(x, y) for x in range(96) for y in range(54)]
        pure = [max(c.red(), c.blue()) > 190 and min(c.red(), c.blue()) < 60 for c in colors]
        assert sum(pure) > 0.85 * len(pure), kind  # só a borda da forma mistura
        assert any(c.red() > 190 for c in colors) and any(c.blue() > 190 for c in colors), kind
