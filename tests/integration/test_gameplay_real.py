"""Fluxo Gameplay Clips de verdade: gravação 16:9 com fala → destaque → clipe 9:16 legendado.

Voz sintética do Windows com texto inventado; pulado sem FFmpeg, modelo ou voz pt-BR.
"""

import json
import os
import subprocess
import time

import pytest
from tests.integration.test_captions_render_real import gray_frames, lit
from tests.integration.test_transcription_real import FALA, binaries, speech

from app.application.commands.timeline import execute
from app.application.use_cases import (
    CaptionGenerator,
    HighlightFinder,
    build_render_plan,
    caption_requests,
    gameplay_clips,
)
from app.core.bootstrap import fonts_folder, model_manager
from app.domain.models import WHISPER_TURBO
from app.domain.project import AceClipProject, FrameRate
from app.infrastructure.ffmpeg import FFmpegRenderer, FFmpegTranscriber, FFprobeMediaProber
from app.infrastructure.filesystem import paths_under

__all__ = ["binaries"]

pytestmark = pytest.mark.integration


def test_recording_to_vertical_captioned_clip(binaries, tmp_path):
    model = model_manager(os.environ, paths_under(tmp_path / "home")).path(WHISPER_TURBO)
    if model is None:
        pytest.skip("modelo do Whisper não instalado")
    wav = speech(tmp_path, FALA)
    recording = tmp_path / "Minha live.mp4"
    subprocess.run(
        [str(binaries.ffmpeg), "-v", "error", "-y",
         "-f", "lavfi", "-i", "color=black:s=640x360:r=30:d=20",
         "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo:d=5", "-i", str(wav),
         "-filter_complex", "[1][2]concat=n=2:v=0:a=1,apad[a]", "-map", "0:v", "-map", "[a]",
         "-t", "20", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(recording)],
        check=True, capture_output=True, timeout=120,
    )  # fmt: skip
    source = FFprobeMediaProber(binaries.ffprobe).probe(recording)
    project = AceClipProject.create(
        gameplay_clips.project_name_for(recording),
        FrameRate.FPS_30,
        gameplay_clips.GAMEPLAY_RESOLUTION,
    )
    project.add_media(source)

    finder = HighlightFinder(FFmpegTranscriber(binaries.ffmpeg, model, tmp_path / "cache"))
    best, *_ = finder.find(source)
    execute(project, gameplay_clips.clip_command(source.media_id, [best]))
    began = time.perf_counter()
    captions = CaptionGenerator(finder).generate(caption_requests(project))
    assert time.perf_counter() - began < 2  # a transcrição da análise está em cache
    project.replace_captions({source.media_id}, captions)
    assert captions and all(best.start * 1000 <= c.start_ms < best.end * 1000 for c in captions)

    plan = build_render_plan(project)
    output = gameplay_clips.clip_output(source)
    FFmpegRenderer(binaries.ffmpeg, fonts=fonts_folder()).render(
        plan, output, lambda _f: None, lambda: None
    )
    probe = json.loads(subprocess.run(
        [str(binaries.ffprobe), "-v", "error", "-of", "json", "-show_streams", str(output)],
        check=True, capture_output=True, timeout=60,
    ).stdout)  # fmt: skip
    video = next(s for s in probe["streams"] if s["codec_type"] == "video")
    assert (video["width"], video["height"]) == (1080, 1920)
    frames, _ = gray_frames(binaries, output, 1080, 1920)
    cue = plan.captions[0]
    assert lit(frames[(cue.start + cue.end) // 2]) > 0  # legenda gravada no clipe
    assert output.name == "Minha live - clipe.mp4"
