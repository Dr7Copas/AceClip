"""Leitura real dos trechos ruins pelo FFmpeg: escuro, parado, cache e cancelamento."""

import pytest
from tests.integration.test_render_real import binaries, make

from app.domain.footage import FootageAnalysisError
from app.infrastructure.ffmpeg import FFmpegFootageAnalyzer, FFprobeMediaProber

__all__ = ["binaries", "make"]

pytestmark = pytest.mark.integration


@pytest.fixture
def recording(make):
    """4 s de imagem que muda, 2 s de preto, 4 s que muda, 3 s parados (um quadro congelado),
    3 s que muda: 16 s a 30 quadros/s."""

    def moving(seconds):
        return f"testsrc2=s=320x180:r=30:d={seconds}"

    return make(
        "gravacao.mp4",
        "-f", "lavfi", "-i", moving(4),
        "-f", "lavfi", "-i", "color=black:s=320x180:r=30:d=2",
        "-f", "lavfi", "-i", moving(4),
        "-f", "lavfi", "-i", f"{moving(0.04)},loop=loop=90:size=1,trim=duration=3",
        "-f", "lavfi", "-i", moving(3),
        "-filter_complex", "[0][1][2][3][4]concat=n=5:v=1:a=0,format=yuv420p,setpts=N/30/TB",
        "-r", "30", "-c:v", "libx264", "-g", "60",
    )  # fmt: skip


def test_dark_and_still_stretches_are_found_and_cached(binaries, recording, tmp_path):
    source = FFprobeMediaProber(binaries.ffprobe).probe(recording)
    calls = []

    def streamer(*args, **kwargs):
        from app.infrastructure.ffmpeg import run_streaming

        calls.append(1)
        return run_streaming(*args, **kwargs)

    analyzer = FFmpegFootageAnalyzer(binaries.ffmpeg, tmp_path / "cache", streamer)
    progress = []
    found = analyzer.analyze(source, progress.append)
    assert len(found.dark) == 1
    start, end = found.dark[0]
    assert 3.0 <= start <= 4.0 and 6.0 <= end <= 7.0  # 4–6 s, com folga
    assert any(a >= 9.5 and b <= 13.5 and b - a >= 2 for a, b in found.still)
    assert not any(a < 3.5 for a, _ in found.still)  # o começo, que muda, não é "parado"
    assert progress and progress[-1] > 0.5

    again = FFmpegFootageAnalyzer(binaries.ffmpeg, tmp_path / "cache", streamer)
    assert again.cached(source) == found
    assert again.analyze(source) == found and len(calls) == 1  # do cache, sem FFmpeg


def test_cancel_leaves_no_cache(binaries, recording, tmp_path):
    source = FFprobeMediaProber(binaries.ffprobe).probe(recording)

    class Stop(Exception):
        pass

    def cancel():
        raise Stop

    with pytest.raises((Stop, FootageAnalysisError)):
        FFmpegFootageAnalyzer(binaries.ffmpeg, tmp_path / "cache").analyze(
            source, check_cancelled=cancel
        )
    assert not list((tmp_path / "cache").glob("footage/*.json"))
