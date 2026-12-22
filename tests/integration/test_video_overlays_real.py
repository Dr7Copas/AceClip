"""Vídeos por cima gravados de verdade (9.13): cada quadro do arquivo no quadro certo, também
repetindo e atravessando as partes da exportação; transparência; e fundo preto que some."""

from fractions import Fraction
from math import ceil

import pytest
from PySide6.QtGui import QImage
from tests.integration.test_captions_render_real import renderer
from tests.integration.test_overlays_real import H, W, gray_project, logo, pixel, rgb_frames
from tests.integration.test_render_real import binaries, make, project_with

from app.application.commands.timeline import SplitClip, execute
from app.application.use_cases import ExportService, build_render_plan, build_still_plan
from app.application.use_cases.effect_preview import chunk_plan, effect_chunks
from app.domain.overlays import (
    Overlay,
    OverlayBlend,
    OverlayKind,
    OverlayPosition,
    new_overlay_id,
)
from app.domain.project import FrameRate, Resolution
from app.infrastructure.ffmpeg import FFmpegRenderer, FFprobeMediaProber
from app.infrastructure.ffmpeg.render_parts import split_video

__all__ = ["binaries", "make"]
pytestmark = pytest.mark.integration
LAP = 40  # quadros do arquivo; o som dele é mais comprido


def add(binaries, project, path):
    source = FFprobeMediaProber(binaries.ffprobe).probe(path)
    project.add_media(source)
    return source


def over(source, start, end, **kwargs):
    return Overlay(
        new_overlay_id(), OverlayKind.VIDEO, start, end, media_id=source.media_id, **kwargs
    )


def counter(make, name="conta d'água é.mp4"):
    """Cada quadro tem o seu cinza: 20, 25, 30… Um só quadro-chave e quadros B."""
    return make(
        name, "-f", "lavfi", "-i",
        f"color=black:s=64x64:r=30:d={LAP / 30:.4f},format=gray,geq=lum='20+5*N',format=yuv420p",
        "-f", "lavfi", "-i", "sine=d=1.5", "-c:v", "libx264", "-g", "250", "-bf", "3",
        "-crf", "1", "-c:a", "aac",
    )  # fmt: skip


@pytest.mark.parametrize("loop", [False, True])
def test_every_frame_of_the_file_is_in_its_place(binaries, make, tmp_path, loop):
    project, _gray = gray_project(binaries, make, seconds=6)
    source = add(binaries, project, counter(make))
    for frame in (150, 95, 50):  # vários clipes: com 2 entradas, várias partes
        clip = project.timeline.tracks[0].clips[0]
        execute(project, SplitClip(clip.clip_id, frame))
    first = 10
    item = over(source, 20, 170, source_in=Fraction(first, 30), loop=loop, fill=True)
    project.set_overlays((item,))
    plan = build_render_plan(project)
    assert len(split_video(plan, 2)) >= 3
    output = tmp_path / "f.mp4"
    FFmpegRenderer(binaries.ffmpeg, max_inputs=2).render(
        plan, output, lambda _f: None, lambda: None
    )
    result = rgb_frames(binaries, output)
    assert len(result) == 180
    lap = ceil(source.info.duration * 30) if loop else source.info.duration * 30

    def wanted(frame):
        """O quadro do arquivo que deve aparecer (None: nada por cima)."""
        if not 20 <= frame < 170:
            return None
        place = first + frame - 20
        if not loop:
            return min(place, LAP - 1) if place < int(lap) else None
        return min(int(place % lap), LAP - 1)

    def level(value):
        return 20 + 5 * value

    for frame, picture in enumerate(result):
        expected = wanted(frame)
        seen = pixel(picture, W // 2, H // 2)[1]
        if expected is None:
            assert abs(seen - 128) < 6, frame
        else:
            assert abs(seen - level(expected)) < 3, (frame, expected, seen)

    # o preview (em pedaços) e o quadro pausado mostram o mesmo quadro
    engine = FFmpegRenderer(binaries.ffmpeg)
    wrong = []
    for chunk in effect_chunks(project):
        path = engine.render_preview(chunk_plan(project, chunk), tmp_path / "p")
        for offset, picture in enumerate(rgb_frames(binaries, path)[: chunk.end - chunk.start]):
            wrong.append(
                abs(
                    pixel(picture, W // 2, H // 2)[1]
                    - pixel(result[chunk.start + offset], W // 2, H // 2)[1]
                )
            )
    assert max(wrong) < 3, wrong
    assert len(wrong) >= (150 if loop else int(lap) - first)
    for frame in (20, 49, 54) + ((99, 169) if loop else ()):
        image = QImage(str(engine.render_still(build_still_plan(project, frame), tmp_path / "q")))
        seen = image.pixelColor(image.width() // 2, image.height() // 2).green()
        assert abs(seen - pixel(result[frame], W // 2, H // 2)[1]) < 5, frame


@pytest.mark.parametrize("blend", list(OverlayBlend))
@pytest.mark.parametrize("rate", [FrameRate(30), FrameRate(30000, 1001), FrameRate(60)])
def test_cuts_inside_one_part_do_not_delay_the_video(binaries, make, tmp_path, rate, blend):
    """Numa exportação comum, vários clipes ficam na mesma parte: os tempos arredondados
    depois de um corte não podem mostrar o quadro anterior do vídeo de cima."""
    black = make("preto.mp4", "-f", "lavfi", "-i", "color=black:s=320x180:r=30:d=4",
                 "-c:v", "libx264", "-pix_fmt", "yuv420p")  # fmt: skip
    project = project_with(binaries, [(black, 100)], rate=rate, resolution=Resolution(W, H))
    text = f"{rate.numerator}/{rate.denominator}"
    ramp = make("rampa.mp4", "-f", "lavfi", "-i",
                f"color=black:s=64x64:r={text},format=gray,geq=lum='20+5*N',format=yuv420p",
                "-frames:v", "40", "-c:v", "libx264", "-crf", "1")  # fmt: skip
    source = add(binaries, project, ramp)
    for frame in (83, 71, 52, 31, 17):
        execute(project, SplitClip(project.timeline.tracks[0].clips[0].clip_id, frame))
    project.set_overlays((over(source, 5, 100, loop=True, fill=True, blend=blend),))
    plan = build_render_plan(project)
    output = tmp_path / "f.mp4"
    engine = FFmpegRenderer(binaries.ffmpeg)
    engine.render(plan, output, lambda _f: None, lambda: None)
    result = rgb_frames(binaries, output)
    seen = [pixel(picture, W // 2, H // 2)[1] for picture in result]
    wrong = [n for n in range(5, 100) if abs(seen[n] - (20 + 5 * ((n - 5) % 40))) > 3]
    assert len(seen) == 100 and wrong == []


def test_sixty_per_second_never_changes_sides_between_parts(binaries, make, tmp_path):
    """Quadros pares pretos e ímpares brancos: num projeto de 30, ou só uns, ou só outros."""
    project, _gray = gray_project(binaries, make, seconds=6)
    blink = make("pisca.mp4", "-f", "lavfi", "-i",
                 "color=black:s=64x64:r=60:d=1.35,format=gray,geq=lum='16+219*mod(N,2)',"
                 "format=yuv420p", "-c:v", "libx264", "-crf", "1")  # fmt: skip
    source = add(binaries, project, blink)
    for frame in (150, 95, 50):
        execute(project, SplitClip(project.timeline.tracks[0].clips[0].clip_id, frame))
    project.set_overlays((over(source, 0, 180, source_in=Fraction(1, 3), loop=True, fill=True),))
    output = tmp_path / "f.mp4"
    engine = FFmpegRenderer(binaries.ffmpeg, max_inputs=2)
    engine.render(build_render_plan(project), output, lambda _f: None, lambda: None)
    pictures = rgb_frames(binaries, output)
    for chunk in effect_chunks(project):
        path = engine.render_preview(chunk_plan(project, chunk), tmp_path / "p")
        pictures += rgb_frames(binaries, path)[: chunk.end - chunk.start]
    levels = {pixel(picture, W // 2, H // 2)[1] > 128 for picture in pictures}
    assert len(pictures) >= 360 and levels == {False}


ALPHA = "color=red:s=64x64:r=30:d=1,format=rgba,geq=r=255:g=0:b=0:a='if(lt(X,32),0,255)'"


@pytest.mark.parametrize(
    ("name", "codec"),
    [
        ("vp9.webm", ("libvpx-vp9", "-pix_fmt", "yuva420p", "-b:v", "1M")),
        ("vp8.webm", ("libvpx", "-pix_fmt", "yuva420p", "-auto-alt-ref", "0", "-b:v", "1M")),
        ("prores.mov", ("prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le")),
        ("qtrle.mov", ("qtrle", "-pix_fmt", "argb")),
        ("png.mov", ("png", "-pix_fmt", "rgba")),
    ],
)
@pytest.mark.parametrize("loop", [False, True])
def test_transparent_files_stay_transparent(binaries, make, tmp_path, name, codec, loop):
    project, _gray = gray_project(binaries, make)
    source = add(binaries, project, make(name, "-f", "lavfi", "-i", ALPHA, "-c:v", *codec))
    project.set_overlays((
        over(source, 0, 60, loop=loop, position=OverlayPosition.CENTER, size=50),
    ))  # fmt: skip
    plan = build_still_plan(project, 45 if loop else 5)
    image = QImage(str(renderer(binaries).render_still(plan, tmp_path / "q")))
    middle, side = image.height() // 2, image.height() // 8
    left = image.pixelColor(image.width() // 2 - side, middle)
    right = image.pixelColor(image.width() // 2 + side, middle)
    assert max(abs(left.red() - 128), abs(left.green() - 128)) < 6  # o fundo, intacto
    assert right.red() > 230 and right.green() < 30


def test_adding_light_drops_the_black_and_leaves_the_rest_alone(binaries, make, tmp_path):
    project, _gray = gray_project(binaries, make)
    light = make("luz.mp4", "-f", "lavfi", "-i", "color=black:s=160x90:r=30:d=2,"
                 "drawbox=x=80:y=0:w=80:h=90:color=0x804000:t=fill", "-c:v", "libx264",
                 "-pix_fmt", "yuv420p", "-crf", "4")  # fmt: skip
    source = add(binaries, project, light)
    base = rgb_frames(binaries, _export(binaries, project, tmp_path / "a.mp4"))
    image = logo(binaries, tmp_path)
    mark = Overlay(new_overlay_id(), OverlayKind.IMAGE, 0, 60, OverlayPosition.TOP_LEFT, 20,
                   image=image)  # fmt: skip
    project.set_overlays((over(source, 15, 45, blend=OverlayBlend.SCREEN, fill=True), mark))
    result = rgb_frames(binaries, _export(binaries, project, tmp_path / "b.mp4"))
    for frame in (14, 45):  # fora da janela
        pair = zip(pixel(base[frame], 500, 180), pixel(result[frame], 500, 180), strict=True)
        assert max(abs(a - b) for a, b in pair) <= 2
    left, right = pixel(result[30], 160, 180), pixel(result[30], 500, 180)
    assert max(abs(a - b) for a, b in zip(left, pixel(base[30], 160, 180), strict=True)) <= 3
    # 1 - (1 - a)(1 - b): 128 com 128, 64 e 0
    assert abs(right[0] - 192) < 14 and abs(right[1] - 160) < 14 and abs(right[2] - 128) < 14
    assert pixel(result[30], 40, 40)[0] > 160 > pixel(result[30], 40, 40)[1]  # imagem por cima

    small = over(source, 0, 60, blend=OverlayBlend.SCREEN, size=20, opacity=50,
                 position=OverlayPosition.BOTTOM_RIGHT)  # fmt: skip
    project.set_overlays((small,))
    result = rgb_frames(binaries, _export(binaries, project, tmp_path / "c.mp4"))
    corner = pixel(result[30], W - 30, H - 30)
    assert 145 < corner[0] < 175 and abs(pixel(result[30], 300, 100)[0] - 128) < 4


def _export(binaries, project, output):
    service = ExportService(renderer(binaries))
    plan, output = service.prepare(project, output)
    service.run(plan, output)
    return output


def test_a_missing_file_is_named(binaries, make, tmp_path):
    project, _gray = gray_project(binaries, make)
    path = counter(make, "some.mp4")
    project.set_overlays((over(add(binaries, project, path), 0, 30),))
    path.unlink()
    with pytest.raises(Exception, match=r"some\.mp4"):
        _export(binaries, project, tmp_path / "x.mp4")
