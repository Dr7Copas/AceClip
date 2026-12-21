"""Análise musical com o FFmpeg real, sobre batidas sintéticas geradas no teste."""

import math
import os
import random
import struct
import wave

import pytest

from app.core.bootstrap import bootstrap_runtime
from app.domain.music import MusicAnalysisError
from app.infrastructure.ffmpeg import FFmpegMusicAnalyzer, FFprobeMediaProber, find_ffmpeg
from app.infrastructure.ffmpeg.locator import FFmpegNotFoundError
from app.infrastructure.filesystem import APP_HOME_ENV

pytestmark = pytest.mark.integration
RATE = 44100


@pytest.fixture(scope="module")
def binaries():
    try:
        return find_ffmpeg().binaries
    except FFmpegNotFoundError as error:
        pytest.skip(f"FFmpeg indisponível: {error}")


def kicks(path, bpm=128, seconds=20.0):
    """Bumbo em cada batida, chimbal no contratempo e ruído por baixo (estéreo, 44,1 kHz)."""
    rnd = random.Random(5)
    n = int(seconds * RATE)
    samples = [rnd.uniform(-0.02, 0.02) for _ in range(n)]
    beats, t, period = [], 0.5, 60 / bpm
    while t < seconds - 0.3:
        beats.append(t)
        start, phase = int(t * RATE), 0.0
        for i in range(int(0.2 * RATE)):
            phase += 2 * math.pi * (50 + 100 * math.exp(-i / RATE * 30)) / RATE
            samples[start + i] += 0.8 * math.sin(phase) * math.exp(-i / RATE * 12)
        hat = int((t + period / 2) * RATE)
        for i in range(int(0.04 * RATE)):
            if hat + i < n:
                samples[hat + i] += rnd.uniform(-0.2, 0.2) * math.exp(-i / RATE * 80)
        t += period
    with wave.open(str(path), "wb") as out:
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(RATE)
        frames = (
            struct.pack("<hh", v, v) for v in (int(max(-1, min(1, s)) * 32767) for s in samples)
        )
        out.writeframes(b"".join(frames))
    return beats


def test_finds_tempo_and_beats_and_caches(binaries, tmp_path):
    path = tmp_path / "Música de teste.wav"
    truth = kicks(path)
    source = FFprobeMediaProber(binaries.ffprobe).probe(path)
    analyzer = FFmpegMusicAnalyzer(binaries.ffmpeg, tmp_path / "cache")
    progress = []
    music = analyzer.analyze(source, progress.append)
    assert music.bpm == pytest.approx(128, rel=0.02)
    found = [ms / 1000 for ms in music.beats_ms]
    hits = sum(any(abs(f - b) <= 0.07 for f in found) for b in truth)
    assert hits / len(truth) >= 0.95 and len(found) <= len(truth) + 1
    offsets = sorted(min(found, key=lambda f, b=b: abs(f - b)) - b for b in truth)
    assert abs(offsets[len(offsets) // 2]) < 0.02
    assert progress[-1] == 1.0
    assert analyzer.analyze(source) == music  # do cache


def test_cancel_stops_ffmpeg(binaries, tmp_path):
    path = tmp_path / "musica.wav"
    kicks(path, seconds=10)
    source = FFprobeMediaProber(binaries.ffprobe).probe(path)

    class Stop(Exception):
        pass

    def cancel():
        raise Stop

    with pytest.raises((Stop, MusicAnalysisError)):
        FFmpegMusicAnalyzer(binaries.ffmpeg, tmp_path / "cache").analyze(
            source, check_cancelled=cancel
        )
    assert not list((tmp_path / "cache").glob("music/*.json"))


def test_app_services_analyze_into_the_app_cache(binaries, tmp_path, isolated_logging):
    path = tmp_path / "musica.wav"
    kicks(path, seconds=10)
    context = bootstrap_runtime({**os.environ, APP_HOME_ENV: str(tmp_path / "home")})
    managers = (context.tasks, context.thumbnail_tasks, context.visual_tasks,
                context.analysis_tasks, context.export_tasks, context.model_tasks)  # fmt: skip
    try:
        assert context.music.available
        source = context.media_import.read([path]).sources[0]
        music = context.music.analyze(source)
        assert music.bpm == pytest.approx(128, rel=0.02)
        assert len(list((tmp_path / "home").rglob("music/*.json"))) == 1
    finally:
        for manager in managers:
            manager.shutdown(wait=True, timeout=10)
