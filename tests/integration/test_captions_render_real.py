"""Legendas gravadas de verdade pelo libass: quadros exatos, texto literal, margens, preview.

Vídeos pretos gerados no teste e texto inventado; tudo fica na pasta temporária do pytest.
"""

import os
import subprocess

import pytest
from PySide6.QtGui import QImage
from tests.integration.test_render_real import binaries, make

from app.application.commands.timeline import AddMediaToTimeline, execute
from app.application.use_cases import ExportService, build_render_plan, build_still_plan
from app.core.bootstrap import bootstrap_runtime, fonts_folder
from app.domain.captions import Caption, CaptionWord, new_caption_id
from app.domain.export.plan import CaptionCue, RenderError, RenderPlan, VideoSegment
from app.domain.project import AceClipProject, FrameRate, Resolution
from app.infrastructure.ffmpeg import FFmpegRenderer, FFprobeMediaProber
from app.infrastructure.ffmpeg.captions_ass import FONT_FILE, ass_document
from app.infrastructure.filesystem import APP_HOME_ENV

__all__ = ["binaries", "make"]

pytestmark = pytest.mark.integration
SMALL = 4  # os quadros são lidos em 1/4 do tamanho


def renderer(binaries):
    return FFmpegRenderer(binaries.ffmpeg, fonts=fonts_folder())


def black_project(binaries, make, rate, resolution, seconds=3):
    path = make("preto.mp4", "-f", "lavfi", "-i", f"color=black:s=320x240:d={seconds}:r=30",
                "-c:v", "libx264", "-pix_fmt", "yuv420p")  # fmt: skip
    project = AceClipProject.create("Legendas", frame_rate=rate, resolution=resolution)
    source = FFprobeMediaProber(binaries.ffprobe).probe(path)
    project.add_media(source)
    execute(project, AddMediaToTimeline(source.media_id))
    return project, source


def gray_frames(binaries, video, width, height):
    w, h = width // SMALL, height // SMALL
    raw = subprocess.run(
        [str(binaries.ffmpeg), "-v", "error", "-i", str(video), "-vf", f"scale={w}:{h}",
         "-f", "rawvideo", "-pix_fmt", "gray", "-"],
        check=True, capture_output=True, timeout=120,
    ).stdout  # fmt: skip
    size = w * h
    return [raw[i : i + size] for i in range(0, len(raw), size)], w


def lit(frame: bytes) -> int:
    return sum(1 for value in frame if value > 128)


@pytest.mark.parametrize(
    ("rate", "resolution"),
    [(FrameRate.NTSC_29_97, Resolution.HD_720), (FrameRate.FPS_30, Resolution(1080, 1920))],
)
def test_captions_cover_exactly_their_frames(binaries, make, tmp_path, rate, resolution):
    project, source = black_project(binaries, make, rate, resolution)
    words = (CaptionWord(500, 900, "Que"), CaptionWord(900, 1500, "jogada!"))
    project.replace_captions({source.media_id}, (
        Caption(new_caption_id(), source.media_id, 500, 1500, "Que jogada!", words),
        Caption(new_caption_id(), source.media_id, 2000, 2400, "Vamos nessa"),
    ))  # fmt: skip
    plan = build_render_plan(project)
    output = tmp_path / "saida.mp4"
    renderer(binaries).render(plan, output, lambda _f: None, lambda: None)

    frames, _ = gray_frames(binaries, output, resolution.width, resolution.height)
    assert len(frames) == plan.total_frames
    for cue in plan.captions:
        assert lit(frames[cue.start - 1]) == 0, cue
        assert lit(frames[cue.start]) > 0, cue
        assert lit(frames[cue.end - 1]) > 0, cue
        assert lit(frames[cue.end]) == 0, cue


def test_longest_caption_stays_inside_the_vertical_frame(binaries, make, tmp_path):
    resolution = Resolution(1080, 1920)
    project, source = black_project(binaries, make, FrameRate.FPS_30, resolution, seconds=1)
    text = "QUE JOGADA ABSURDA, MEU DEUS!!!!"  # 32 caracteres, os mais largos
    assert len(text) == 32
    project.replace_captions(
        {source.media_id}, (Caption(new_caption_id(), source.media_id, 0, 900, text),)
    )
    still = renderer(binaries).render_still(build_still_plan(project, 10), tmp_path / "q")
    image = QImage(str(still))  # reduzido para caber em 960x540, mantendo a proporção
    xs = [x for x in range(image.width()) for y in range(image.height())
          if image.pixelColor(x, y).lightness() > 128]  # fmt: skip
    assert xs, "legenda não apareceu no quadro do preview"
    assert min(xs) > 0.04 * image.width() and max(xs) < 0.96 * image.width()


def test_typed_text_is_literal_and_every_glyph_exists(binaries, tmp_path):
    """Chaves, barra invertida, acentos e quebra manual: nada vira comando nem falta letra."""
    plan = RenderPlan(FrameRate.FPS_30, 640, 360, 3, (VideoSegment(3),), (),
                      captions=(CaptionCue(0, 3, "{x} ação \\N ok\nÇÃO é já"),))  # fmt: skip
    (tmp_path / "fontes").mkdir()
    (tmp_path / "fontes" / FONT_FILE).write_bytes((fonts_folder() / FONT_FILE).read_bytes())
    (tmp_path / "l.ass").write_text(ass_document(plan), encoding="utf-8")
    result = subprocess.run(
        [str(binaries.ffmpeg), "-v", "verbose", "-f", "lavfi", "-i", "color=black:s=640x360:d=0.1",
         "-vf", "ass=filename=l.ass:fontsdir=fontes", "-frames:v", "1", "-f", "null", "-"],
        cwd=tmp_path, capture_output=True, text=True, errors="replace", timeout=60,
    )  # fmt: skip
    assert result.returncode == 0, result.stderr[-500:]
    problems = [line for line in result.stderr.splitlines()
                if "glyph" in line.lower() or "fallback" in line.lower()]  # fmt: skip
    assert problems == []
    assert "Anton-Regular.ttf" in result.stderr


def test_spoken_word_is_golden_in_the_paused_preview(binaries, make, tmp_path):
    project, source = black_project(binaries, make, FrameRate.FPS_30, Resolution.HD_720, 2)
    words = (CaptionWord(0, 500, "Boa"), CaptionWord(500, 1500, "demais"))
    project.replace_captions(
        {source.media_id},
        (Caption(new_caption_id(), source.media_id, 0, 1500, "Boa demais", words),),
    )
    export = ExportService(renderer(binaries))

    def golden(frame):
        image = QImage(str(export.still(build_still_plan(project, frame), tmp_path / "q")))
        return sum(1 for x in range(0, image.width(), 2) for y in range(0, image.height(), 2)
                   if (c := image.pixelColor(x, y)).red() > 200 and c.blue() < 90)  # fmt: skip

    assert golden(5) > 0 and golden(30) > 0
    assert build_still_plan(project, 50).captions == ()  # (4:3 em 16:9: quadro exato pelas bordas)
    # editar o texto troca a imagem (o cache olha o conteúdo das legendas)
    first = export.still(build_still_plan(project, 30), tmp_path / "q")
    caption = project.captions[0]
    project.update_caption(Caption(caption.caption_id, caption.media_id, 0, 1500, "Outra"))
    assert export.still(build_still_plan(project, 30), tmp_path / "q") != first


def test_missing_font_is_a_clear_error(binaries, make, tmp_path):
    project, source = black_project(binaries, make, FrameRate.FPS_30, Resolution.HD_720, 1)
    project.replace_captions(
        {source.media_id}, (Caption(new_caption_id(), source.media_id, 0, 500, "Oi"),)
    )
    broken = FFmpegRenderer(binaries.ffmpeg, fonts=tmp_path / "nada")
    with pytest.raises(RenderError, match="fonte"):
        broken.render(build_render_plan(project), tmp_path / "x.mp4", lambda _f: None, lambda: None)
    assert not (tmp_path / "x.mp4").exists()


def test_app_export_service_burns_captions(binaries, make, tmp_path, isolated_logging):
    """Pelo serviço montado na abertura do app (fonte e verificação do libass de verdade)."""
    context = bootstrap_runtime({**os.environ, APP_HOME_ENV: str(tmp_path / "home")})
    try:
        project, source = black_project(binaries, make, FrameRate.FPS_30, Resolution.HD_720, 1)
        project.replace_captions(
            {source.media_id}, (Caption(new_caption_id(), source.media_id, 300, 700, "Oi!"),)
        )
        plan, output = context.export.prepare(project, tmp_path / "app")
        context.export.run(plan, output)
        frames, _ = gray_frames(binaries, output, 1280, 720)
        assert lit(frames[5]) == 0 and lit(frames[12]) > 0 and lit(frames[25]) == 0
    finally:
        managers = (context.tasks, context.thumbnail_tasks, context.visual_tasks)
        managers += (context.analysis_tasks, context.export_tasks, context.model_tasks)
        for manager in managers:
            manager.shutdown(wait=True, timeout=5)


def test_long_word_without_spaces_in_vertical_video(binaries, make, tmp_path):
    """Uma palavra só não tem onde quebrar: confere se ainda cabe na largura do vídeo em pé."""
    resolution = Resolution(1080, 1920)
    project, source = black_project(binaries, make, FrameRate.FPS_30, resolution, seconds=1)
    text = "KKKKKKKKKKKKKKKKKKKKKKKKKKKKKKKK"  # 32 letras, sem espaço
    project.replace_captions(
        {source.media_id}, (Caption(new_caption_id(), source.media_id, 0, 900, text),)
    )
    still = renderer(binaries).render_still(build_still_plan(project, 10), tmp_path / "q")
    image = QImage(str(still))
    xs = [x for x in range(image.width()) for y in range(image.height())
          if image.pixelColor(x, y).lightness() > 128]  # fmt: skip
    assert xs and min(xs) > 0 and max(xs) < image.width() - 1
