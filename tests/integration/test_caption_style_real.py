"""Estilo das legendas gravado de verdade pelo libass (Etapa 6.5): posição, caixa, cor da
palavra falada, fonte do Windows e o quadro pausado igual ao exportado.

Vídeos gerados no teste e texto inventado; tudo fica na pasta temporária do pytest."""

import subprocess

import pytest
from PySide6.QtGui import QImage
from tests.integration.test_captions_render_real import gray_frames, lit, renderer
from tests.integration.test_render_real import binaries, make

from app.application.commands.timeline import AddMediaToTimeline, execute
from app.application.use_cases import ExportService, build_still_plan
from app.domain.captions import (
    Caption,
    CaptionBackground,
    CaptionPosition,
    CaptionStyle,
    CaptionWord,
    new_caption_id,
)
from app.domain.project import AceClipProject, FrameRate, Resolution
from app.infrastructure.ffmpeg import FFprobeMediaProber

__all__ = ["binaries", "make"]

pytestmark = pytest.mark.integration
W, H = 1280, 720


def captioned(binaries, make, color="black"):
    path = make(f"{color}.mp4", "-f", "lavfi", "-i", f"color={color}:s=320x180:d=2:r=30",
                "-c:v", "libx264", "-pix_fmt", "yuv420p")  # fmt: skip
    project = AceClipProject.create(
        "Estilo", frame_rate=FrameRate.FPS_30, resolution=Resolution.HD_720
    )
    source = FFprobeMediaProber(binaries.ffprobe).probe(path)
    project.add_media(source)
    execute(project, AddMediaToTimeline(source.media_id))
    words = (CaptionWord(0, 500, "Boa"), CaptionWord(500, 1500, "demais"))
    project.replace_captions(
        {source.media_id},
        (Caption(new_caption_id(), source.media_id, 0, 1500, "Boa demais", words),),
    )
    return project


def still(binaries, project, frame, folder):
    return QImage(
        str(ExportService(renderer(binaries)).still(build_still_plan(project, frame), folder))
    )


def count(image, test):
    return sum(1 for x in range(0, image.width(), 2) for y in range(0, image.height(), 2)
               if test(image.pixelColor(x, y)))  # fmt: skip


def export_frame(binaries, project, tmp_path, name, frame):
    plan, output = ExportService(renderer(binaries)).prepare(project, tmp_path / name)
    ExportService(renderer(binaries)).run(plan, output)
    frames, width = gray_frames(binaries, output, W, H)
    return frames[frame], width


def test_top_position_moves_the_caption_up(binaries, make, tmp_path):
    project = captioned(binaries, make)
    frame, width = export_frame(binaries, project, tmp_path, "baixo", 30)
    rows = len(frame) // width
    third = rows // 3 * width
    assert lit(frame[-third:]) > 50 and lit(frame[:third]) == 0  # padrão: embaixo
    project.set_caption_style(CaptionStyle(position=CaptionPosition.TOP))
    frame, _ = export_frame(binaries, project, tmp_path, "cima", 30)
    assert lit(frame[:third]) > 50 and lit(frame[-third:]) == 0


def test_box_darkens_behind_the_text(binaries, make, tmp_path):
    project = captioned(binaries, make, "gray")
    darker = lambda c: c.red() < 100 and c.green() < 100  # noqa: E731 (fundo cinza ~128)
    plain = count(still(binaries, project, 30, tmp_path / "a"), darker)
    project.set_caption_style(CaptionStyle(background=CaptionBackground.BOX))
    boxed = count(still(binaries, project, 30, tmp_path / "b"), darker)
    assert boxed > 2.5 * plain and boxed > 900  # contorno: ~400 pontos; caixa: ~1.300


def test_spoken_word_color_follows_the_style(binaries, make, tmp_path):
    project = captioned(binaries, make)
    gold = lambda c: c.red() > 200 and 120 < c.green() < 200 and c.blue() < 90  # noqa: E731
    green = lambda c: c.green() > 180 and c.red() < 80 and c.blue() < 160  # noqa: E731
    image = still(binaries, project, 5, tmp_path / "a")
    assert count(image, gold) > 0 and count(image, green) == 0
    project.set_caption_style(CaptionStyle(highlight="#00E676"))
    image = still(binaries, project, 5, tmp_path / "b")
    assert count(image, green) > 0 and count(image, gold) == 0
    project.set_caption_style(CaptionStyle(highlight=None))
    image = still(binaries, project, 5, tmp_path / "c")
    assert count(image, green) == 0 and count(image, gold) == 0


def test_windows_font_draws_differently_from_anton(binaries, make, tmp_path):
    project = captioned(binaries, make)
    white = lambda c: c.red() > 200 and c.green() > 200 and c.blue() > 200  # noqa: E731
    anton = count(still(binaries, project, 30, tmp_path / "a"), white)
    project.set_caption_style(CaptionStyle(font="Arial Black"))
    arial = count(still(binaries, project, 30, tmp_path / "b"), white)
    assert anton > 50 and abs(arial - anton) > anton * 0.15


def test_paused_frame_matches_the_export_with_a_custom_style(binaries, make, tmp_path):
    project = captioned(binaries, make, "gray")
    project.set_caption_style(CaptionStyle(
        "Impact", position=CaptionPosition.TOP, text_color="#FFE600",
        background=CaptionBackground.BOX, uppercase=True,
    ))  # fmt: skip
    frame, width = export_frame(binaries, project, tmp_path, "estilo", 30)
    plan = build_still_plan(project, 30)
    picture = ExportService(renderer(binaries)).still(plan, tmp_path / "q")
    w, h = W // 4, H // 4
    raw = subprocess.run(
        [str(binaries.ffmpeg), "-v", "error", "-i", str(picture), "-vf", f"scale={w}:{h}",
         "-f", "rawvideo", "-pix_fmt", "gray", "-"],
        check=True, capture_output=True,
    ).stdout  # fmt: skip
    assert len(raw) == len(frame) and width == w
    difference = sum(abs(a - b) for a, b in zip(raw, frame, strict=True)) / len(raw)
    assert difference < 4 and lit(frame[: len(frame) // 3]) > 20  # texto amarelo em cima
