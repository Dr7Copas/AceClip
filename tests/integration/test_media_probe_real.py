"""Lê com o ffprobe instalado mídias geradas na hora (nada é versionado)."""

import subprocess
from fractions import Fraction

import pytest

from app.domain.highlights import score_highlights
from app.domain.media import MediaProbeError
from app.domain.project import FrameRate
from app.infrastructure.ffmpeg import FFmpegNotFoundError, FFprobeMediaProber, find_ffmpeg

pytestmark = pytest.mark.integration

VIDEO = "testsrc2=size=320x240:rate=30"


@pytest.fixture(scope="module")
def binaries():
    try:
        return find_ffmpeg().binaries
    except FFmpegNotFoundError as error:
        pytest.skip(f"FFmpeg indisponível: {error}")


@pytest.fixture
def make(binaries, tmp_path):
    folder = tmp_path / "Mídia de teste"
    folder.mkdir()

    def build(name, *args):
        target = folder / name
        command = [str(binaries.ffmpeg), "-v", "error", "-y", *args, str(target)]
        subprocess.run(command, check=True, capture_output=True, timeout=60)
        return target

    return build


@pytest.fixture
def prober(binaries):
    return FFprobeMediaProber(binaries.ffprobe)


def lavfi(source):
    return ["-f", "lavfi", "-i", source]


@pytest.mark.parametrize(
    ("name", "rate", "expected"),
    [
        ("cfr.mp4", "30000/1001", FrameRate.NTSC_29_97),
        ("cfr.mkv", "60", FrameRate.FPS_60),
        ("cfr_ntsc.mkv", "30000/1001", FrameRate.NTSC_29_97),
    ],
)
def test_constant_rate_is_not_flagged(make, prober, name, rate, expected):
    path = make(name, *lavfi(f"testsrc2=size=320x240:rate={rate}"), "-t", "2", "-c:v", "libx264")

    video = prober.probe(path).info.video

    assert not video.variable_frame_rate
    assert video.frame_rate == expected


def test_variable_rate_is_flagged(make, prober):
    path = make(
        "vfr.mp4", *lavfi(VIDEO), "-t", "3",
        "-vf", r"select='not(mod(n\,7))+not(mod(n\,2))'", "-fps_mode", "vfr", "-c:v", "libx264",
    )  # fmt: skip

    assert prober.probe(path).info.video.variable_frame_rate


def test_rotation_convention(make, prober):
    base = make("base.mp4", *lavfi(VIDEO), "-t", "1", "-c:v", "libx264")
    rotated = make("rot.mp4", "-display_rotation", "90", "-i", str(base), "-c", "copy")

    video = prober.probe(rotated).info.video

    assert video.rotation == 90
    assert video.display_size == (240, 320)


def test_two_named_audio_tracks(make, prober):
    path = make(
        "duas.mkv", *lavfi(VIDEO), *lavfi("sine"), *lavfi("sine=frequency=300"),
        "-t", "1", "-map", "0", "-map", "1", "-map", "2",
        "-metadata:s:a:0", "title=Jogo", "-metadata:s:a:1", "title=Microfone",
        "-c:v", "libx264", "-c:a", "aac",
    )  # fmt: skip

    info = prober.probe(path).info

    assert [a.title for a in info.audio] == ["Jogo", "Microfone"]
    assert info.duration > Fraction(9, 10)


def test_audio_only_with_cover_art(make, prober):
    cover = make("capa.png", *lavfi(VIDEO), "-frames:v", "1")
    path = make(
        "musica.mp3", *lavfi("sine"), "-i", str(cover), "-t", "1",
        "-map", "0", "-map", "1", "-c:a", "libmp3lame", "-c:v", "copy",
        "-disposition:v", "attached_pic",
    )  # fmt: skip

    info = prober.probe(path).info

    assert info.video is None
    assert info.has_audio


@pytest.mark.parametrize("name", ["imagem.png", "imagem.jpg"])
def test_photos_are_recognized(make, prober, name):
    info = prober.probe(make(name, *lavfi(VIDEO), "-frames:v", "1")).info

    assert info.is_photo and info.video.frame_rate is None and not info.has_audio


@pytest.mark.parametrize("name", ["imagem.gif", "imagem.tiff"])
def test_other_images_are_rejected(make, prober, name):
    path = make(name, *lavfi(VIDEO), "-frames:v", "1")

    with pytest.raises(MediaProbeError, match="JPG ou PNG"):
        prober.probe(path)


def test_corrupt_file(prober, tmp_path):
    path = tmp_path / "quebrado.mp4"
    path.write_bytes(b"isto nao e um video" * 100)

    with pytest.raises(MediaProbeError, match="corrompido"):
        prober.probe(path)


@pytest.mark.parametrize("frequency", [300, 4000])  # agudos não podem sumir na reamostragem
def test_real_waveform_follows_silence_and_tone(frequency, make, prober, binaries, tmp_path):
    from app.infrastructure.ffmpeg import FFmpegWaveforms

    path = make(
        "onda.m4a", *lavfi("anullsrc=r=48000:cl=stereo"), *lavfi(f"sine=frequency={frequency}"),
        "-filter_complex", "[0]atrim=0:1[a];[1]atrim=0:1[b];[a][b]concat=n=2:v=0:a=1",
        "-c:a", "aac",
    )  # fmt: skip
    source = prober.probe(path)

    peaks = FFmpegWaveforms(binaries.ffmpeg, tmp_path / "cache").peaks(source, 0)

    assert abs(len(peaks) - 200) <= 5  # 100 por segundo
    assert max(peaks[10:90]) == 0  # silêncio
    assert min(peaks[120:190]) > 120  # tom a -18 dB bem visível na escala em dB


def test_real_analysis_finds_the_loud_moment_and_the_cut(make, prober, binaries, tmp_path):
    from app.infrastructure.ffmpeg import FFmpegMediaAnalyzer

    # 90 s: tom baixo com uma rajada alta em 60 s; a imagem muda de cor em 58 s
    path = make(
        "jogo.mp4",
        *lavfi("color=c=0x204060:size=320x180:rate=30:d=58"),
        *lavfi("color=c=0xe0c040:size=320x180:rate=30:d=32"),
        *lavfi("sine=frequency=220:duration=90"),
        "-filter_complex",
        "[0][1]concat=n=2:v=1:a=0[v];[2]volume='if(between(t,60,63),1,0.05)':eval=frame[a]",
        "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-g", "30", "-pix_fmt", "yuv420p",
        "-c:a", "aac",
    )  # fmt: skip
    source = prober.probe(path)
    analyzer = FFmpegMediaAnalyzer(binaries.ffmpeg, binaries.ffprobe, tmp_path / "cache")

    (best, *_rest) = score_highlights(analyzer.analyze(source))

    assert 60 <= float(best.peak) <= 63
    assert "Troca de cena" in best.reasons  # o corte em 58 s cai na janela
    assert best.start >= 50 and best.end <= 70
