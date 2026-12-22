"""Depois de limpar o cache (Etapa 7.3), tudo é refeito sem erro: miniatura, onda do som,
leitura da música e quadro do preview pausado."""

import pytest
from tests.integration.test_render_real import binaries, make, project_with

from app.application.commands.timeline import SetColor, execute
from app.application.use_cases import build_still_plan
from app.domain.project import FrameRate, Resolution
from app.infrastructure.ffmpeg import FFmpegRenderer, FFprobeMediaProber
from app.infrastructure.ffmpeg.music import FFmpegMusicAnalyzer
from app.infrastructure.ffmpeg.thumbnails import FFmpegThumbnailer
from app.infrastructure.ffmpeg.waveforms import FFmpegWaveforms
from app.infrastructure.filesystem.cache_store import FileCacheStore

__all__ = ["binaries", "make"]
pytestmark = pytest.mark.integration


def test_everything_is_rebuilt_after_clearing(binaries, make, tmp_path):
    clip = make("c.mp4", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=3",
                "-f", "lavfi", "-i", "sine=f=440:d=3", "-c:v", "libx264",
                "-pix_fmt", "yuv420p", "-c:a", "aac")  # fmt: skip
    cache = tmp_path / "cache"
    source = FFprobeMediaProber(binaries.ffprobe).probe(clip)
    thumbs = FFmpegThumbnailer(binaries.ffmpeg, cache)
    waves = FFmpegWaveforms(binaries.ffmpeg, cache)
    music = FFmpegMusicAnalyzer(binaries.ffmpeg, cache)
    renderer = FFmpegRenderer(binaries.ffmpeg)
    project = project_with(binaries, [(clip, 60)], rate=FrameRate.FPS_30,
                           resolution=Resolution(320, 180))  # fmt: skip
    execute(project, SetColor(next(project.timeline.clips()).clip_id, 20, 0, 0))  # pede o quadro

    def build():
        thumb = thumbs.thumbnail(source)
        peaks = waves.peaks(source, source.info.audio[0].index)
        beats = music.analyze(source)
        still = renderer.render_still(build_still_plan(project, 10), cache / "preview_frames")
        return thumb, peaks, beats, still

    first = build()
    store = FileCacheStore(cache)
    usage = store.usage()
    assert usage.quick > 0 and usage.slow > 0
    assert store.clear(everything=True) > 0
    assert store.usage().quick == store.usage().slow == 0
    thumb, peaks, beats, still = build()
    assert thumb.is_file() and still.is_file() and peaks == first[1] and beats == first[2]
