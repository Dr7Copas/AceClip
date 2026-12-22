"""Sobreposições gravadas de verdade (Etapa 6.6): imagem com transparência no canto, só nos
quadros pedidos, atravessando partes, texto no ponto escolhido, fonte do usuário, quadro
pausado igual ao exportado e imagem que sumiu.

Vídeos e imagens gerados no teste; tudo fica na pasta temporária do pytest."""

import shutil
import subprocess
from dataclasses import replace

import pytest
from PySide6.QtGui import QImage
from tests.integration.test_captions_render_real import renderer
from tests.integration.test_render_real import binaries, make

from app.application.commands.timeline import AddMediaToTimeline, execute
from app.application.use_cases import ExportService, LibraryUseCases, build_still_plan
from app.core.bootstrap import fonts_folder, library_folder
from app.domain.captions import Caption, CaptionStyle, new_caption_id
from app.domain.export.plan import RenderError
from app.domain.library import LibraryKind
from app.domain.overlays import Overlay, OverlayKind, OverlayPosition, new_overlay_id
from app.domain.project import AceClipProject, FrameRate, Resolution
from app.infrastructure.ffmpeg import FFmpegRenderer, FFprobeMediaProber
from app.infrastructure.fonts import font_family
from app.infrastructure.library import JsonLibraryStore, ManifestPacks

__all__ = ["binaries", "make"]

pytestmark = pytest.mark.integration
W, H = 640, 360


def gray_project(binaries, make, seconds=2):
    path = make("cinza.mp4", "-f", "lavfi", "-i", f"color=gray:s=320x180:d={seconds}:r=30",
                "-c:v", "libx264", "-pix_fmt", "yuv420p")  # fmt: skip
    project = AceClipProject.create(
        "Sobre", frame_rate=FrameRate.FPS_30, resolution=Resolution(W, H)
    )
    source = FFprobeMediaProber(binaries.ffprobe).probe(path)
    project.add_media(source)
    execute(project, AddMediaToTimeline(source.media_id))
    return project, source


def logo(binaries, tmp_path, name="logo.png"):
    """Quadrado vermelho com 50% de transparência."""
    path = tmp_path / name
    subprocess.run(
        [str(binaries.ffmpeg), "-v", "error", "-y", "-f", "lavfi", "-i",
         "color=c=red@0.5:s=80x80,format=rgba", "-frames:v", "1", str(path)],
        check=True, capture_output=True, timeout=60,
    )  # fmt: skip
    return path


def image_overlay(path, start=0, end=60, position=OverlayPosition.TOP_RIGHT):
    return Overlay(new_overlay_id(), OverlayKind.IMAGE, start, end, position, 20, image=path)


def rgb_frames(binaries, video):
    raw = subprocess.run(
        [str(binaries.ffmpeg), "-v", "error", "-i", str(video), "-f", "rawvideo",
         "-pix_fmt", "rgb24", "-"],
        check=True, capture_output=True, timeout=120,
    ).stdout  # fmt: skip
    size = W * H * 3
    return [raw[i : i + size] for i in range(0, len(raw), size)]


def pixel(frame, x, y):
    i = (y * W + x) * 3
    return tuple(frame[i : i + 3])


def export(binaries, project, tmp_path, name, **kwargs):
    service = ExportService(FFmpegRenderer(binaries.ffmpeg, fonts=fonts_folder(), **kwargs))
    plan, output = service.prepare(project, tmp_path / name)
    service.run(plan, output)
    return rgb_frames(binaries, output)


def test_every_bundled_image_opens_with_transparency():
    images = [i for i in ManifestPacks(library_folder()).items() if i.kind is LibraryKind.IMAGE]
    assert len(images) == 66
    for item in images:
        image = QImage(str(item.path)).convertToFormat(QImage.Format.Format_ARGB32)
        assert (image.width(), image.height()) == (512, 512), item.name
        alphas = [
            image.pixelColor(x, y).alpha() for x in range(0, 512, 8) for y in range(0, 512, 8)
        ]
        assert max(alphas) > 60 and min(alphas) < 10, item.name  # aparece, e não é um quadrado


def test_bundled_glow_lightens_only_its_frames(binaries, make, tmp_path):
    project, _ = gray_project(binaries, make)
    library = LibraryUseCases(
        JsonLibraryStore(tmp_path / "biblioteca"), packs=ManifestPacks(library_folder())
    )
    glow = next(i for i in library.items() if i.item_id == "brackeys-ponto-de-luz-1")
    overlay = image_overlay(library.file_for(glow), 15, 45, OverlayPosition.CENTER)
    project.set_overlays((replace(overlay, size=45),))
    frames = export(binaries, project, tmp_path, "brilho.mp4")
    center, corner = (W // 2, H // 2), (10, 10)
    assert min(pixel(frames[30], *center)) > 200
    for number in (14, 45):
        assert max(pixel(frames[number], *center)) < 150
    assert max(pixel(frames[30], *corner)) < 150
    # nenhuma borda escura: o brilho só clareia o cinza
    assert min(pixel(frames[30], x, H // 2)[1] for x in range(W)) >= pixel(frames[0], 5, 5)[1] - 4


def reddish(rgb):
    red, green, blue = rgb
    return red > green + 60 and red > blue + 60


# canto de cima à direita: margem de 4% de 360 = 14 px; imagem de 20% de 360 = 72 px
CORNER = (W - 14 - 36, 14 + 36)


def test_transparent_logo_in_the_corner_only_in_its_frames(binaries, make, tmp_path):
    project, _ = gray_project(binaries, make)
    project.set_overlays((image_overlay(logo(binaries, tmp_path), 10, 40),))
    frames = export(binaries, project, tmp_path, "logo")
    assert len(frames) == 60
    red, green, _ = pixel(frames[20], *CORNER)
    assert reddish((red, green, 0)) and 150 < red < 230 and 40 < green < 100  # meio a meio
    assert not reddish(pixel(frames[20], W // 2, H // 2))  # o resto do vídeo continua
    assert not reddish(pixel(frames[9], *CORNER)) and not reddish(pixel(frames[40], *CORNER))
    assert reddish(pixel(frames[10], *CORNER)) and reddish(pixel(frames[39], *CORNER))


def test_overlay_crosses_the_parts(binaries, make, tmp_path):
    project, source = gray_project(binaries, make, 3)
    execute(project, AddMediaToTimeline(source.media_id, start=90))  # dois clipes
    project.set_overlays((image_overlay(logo(binaries, tmp_path), 60, 150),))
    frames = export(binaries, project, tmp_path, "partes", max_inputs=1)
    assert len(frames) == 180
    for frame in (59, 150):
        assert not reddish(pixel(frames[frame], *CORNER))
    for frame in (60, 89, 90, 149):  # os dois lados do corte entre as partes
        assert reddish(pixel(frames[frame], *CORNER)), frame


def test_text_at_its_point_and_paused_frame_matches(binaries, make, tmp_path):
    project, _ = gray_project(binaries, make)
    text = Overlay(new_overlay_id(), OverlayKind.TEXT, 0, 60, OverlayPosition.BOTTOM_LEFT, 12,
                   text="SIGA", color="#00FF00")  # fmt: skip
    project.set_overlays((image_overlay(logo(binaries, tmp_path)), text))
    frames = export(binaries, project, tmp_path, "texto")
    green = [(x, y) for y in range(0, H, 2) for x in range(0, W, 2)
             if (p := pixel(frames[30], x, y))[1] > 200 and p[0] < 80]  # fmt: skip
    assert green and all(x < W // 2 and y > H // 2 for x, y in green)  # embaixo à esquerda
    picture = QImage(str(ExportService(renderer(binaries)).still(
        build_still_plan(project, 30), tmp_path / "q")))  # fmt: skip
    scaled = picture.scaled(W, H)
    difference = sum(
        abs(scaled.pixelColor(x, y).red() - pixel(frames[30], x, y)[0])
        + abs(scaled.pixelColor(x, y).green() - pixel(frames[30], x, y)[1])
        for y in range(0, H, 4) for x in range(0, W, 4)
    ) / (2 * (W // 4) * (H // 4))  # fmt: skip
    assert difference < 6


def test_user_font_draws_like_the_bundled_one(binaries, make, tmp_path):
    project, source = gray_project(binaries, make, 1)
    copy = tmp_path / "fontes do usuário" / "qualquer nome.ttf"
    copy.parent.mkdir()
    shutil.copyfile(fonts_folder() / "Anton-Regular.ttf", copy)
    project.replace_captions(
        {source.media_id}, (Caption(new_caption_id(), source.media_id, 0, 1000, "Jogada"),)
    )
    bundled = export(binaries, project, tmp_path, "anton")[15]
    family = font_family(copy)
    project.set_caption_style(CaptionStyle(font=family, font_path=copy))
    user = export(binaries, project, tmp_path, "usuario")[15]
    assert family == "Anton" and user == bundled
    project.set_caption_style(CaptionStyle(font="Impact"))
    assert export(binaries, project, tmp_path, "impact")[15] != bundled


@pytest.mark.parametrize("extension", ["jpg", "webp"])
def test_jpg_and_webp_images(binaries, make, tmp_path, extension):
    project, _ = gray_project(binaries, make, 1)
    project.set_overlays((image_overlay(logo(binaries, tmp_path, f"logo.{extension}")),))
    assert reddish(pixel(export(binaries, project, tmp_path, extension)[10], *CORNER))


def test_missing_image_or_font_is_refused_before_starting(binaries, make, tmp_path):
    project, source = gray_project(binaries, make, 1)
    gone = logo(binaries, tmp_path, "sumiu.png")
    project.set_overlays((image_overlay(gone),))
    gone.unlink()
    service = ExportService(renderer(binaries))
    with pytest.raises(RenderError, match=r"sumiu\.png"):
        plan, output = service.prepare(project, tmp_path / "x")
        service.run(plan, output)
    with pytest.raises(RenderError, match=r"sumiu\.png"):
        service.still(build_still_plan(project, 5), tmp_path / "q")
    project.set_overlays(())
    project.replace_captions(
        {source.media_id}, (Caption(new_caption_id(), source.media_id, 0, 500, "Oi"),)
    )
    font = tmp_path / "minha.ttf"
    project.set_caption_style(CaptionStyle(font="Anton", font_path=font))  # não existe
    with pytest.raises(RenderError, match=r"fonte minha\.ttf"):
        plan, output = service.prepare(project, tmp_path / "y")
        service.run(plan, output)
    assert not list(tmp_path.glob("x*.mp4")) and not list(tmp_path.glob("y*.mp4"))


def test_text_overlay_does_not_push_the_caption(binaries, make, tmp_path):
    project, source = gray_project(binaries, make, 1)
    project.replace_captions(
        {source.media_id}, (Caption(new_caption_id(), source.media_id, 0, 1000, "Jogada"),)
    )
    alone = export(binaries, project, tmp_path, "so_legenda")[15]
    text = Overlay(new_overlay_id(), OverlayKind.TEXT, 0, 30, OverlayPosition.BOTTOM, 8,
                   text="SIGA", color="#00FF00")  # fmt: skip
    project.set_overlays((text,))
    both = export(binaries, project, tmp_path, "legenda_e_texto")[15]

    def white_rows(frame):
        return {y for y in range(H) for x in range(0, W, 2) if min(pixel(frame, x, y)) > 220}

    assert white_rows(alone) and white_rows(both) == white_rows(alone)  # a legenda não se move
