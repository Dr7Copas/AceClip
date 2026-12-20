from array import array
from fractions import Fraction
from pathlib import Path

import pytest

from app.domain.media import (
    AudioStreamInfo,
    MediaFingerprint,
    MediaInfo,
    MediaSource,
    ThumbnailError,
    new_media_id,
)
from app.infrastructure.ffmpeg import CommandResult, FFmpegWaveforms
from app.infrastructure.ffmpeg.waveforms import SAMPLES_PER_PEAK, _reduce


def source(path):
    info = MediaInfo(Fraction(1), None, (AudioStreamInfo(0, "aac", 48000, 2),))
    return MediaSource(new_media_id(), path, MediaFingerprint(1, 1), info)


def pcm(*values):
    return array("h", values).tobytes()


def test_reduce_takes_the_largest_level_per_bucket_in_db():
    rest = [0] * (SAMPLES_PER_PEAK - 2)
    silence = pcm(*[0] * SAMPLES_PER_PEAK)
    loud = pcm(100, -32768, *rest)
    half = pcm(16384, 3, *rest)
    floor = pcm(100, -50, *rest)  # ~-50 dB: abaixo da faixa desenhada
    # máximo = 255; metade (-6 dB) = 223; resto incompleto (1/8, -18 dB) = 159
    assert _reduce(silence + loud + half + floor + pcm(4096)) == bytes([0, 255, 223, 0, 159])


def fake_ffmpeg(samples, returncode=0, calls=None):
    def runner(args, timeout, check_cancelled=None):
        if calls is not None:
            calls.append(args)
        Path(args[-1]).write_bytes(samples)
        return CommandResult(returncode, "", "erro")

    return runner


def test_peaks_are_cached_by_file_state_and_stream(tmp_path):
    media = tmp_path / "a.mp4"
    media.write_bytes(b"x")
    calls = []
    waves = FFmpegWaveforms(Path("ffmpeg.exe"), tmp_path / "cache", fake_ffmpeg(
        pcm(*[32767] * (2 * SAMPLES_PER_PEAK)), calls=calls))  # fmt: skip
    item = source(media)

    first = waves.peaks(item, 0)
    assert first == bytes([255, 255])
    assert (
        "aeval=abs(val(0))" in calls[0][calls[0].index("-af") + 1]
        and waves.peaks(item, 0) == first
        and len(calls) == 1
    )
    assert calls[0][calls[0].index("-map") + 1] == "0:0"
    waves.peaks(item, 1)
    media.write_bytes(b"regravado")
    waves.peaks(item, 0)
    assert len(calls) == 3


def test_missing_file_and_failure(tmp_path):
    waves = FFmpegWaveforms(Path("ffmpeg.exe"), tmp_path / "cache", fake_ffmpeg(b"", 1))
    assert waves.peaks(source(tmp_path / "sumiu.mp4"), 0) is None
    media = tmp_path / "a.mp4"
    media.write_bytes(b"x")
    with pytest.raises(ThumbnailError):
        waves.peaks(source(media), 0)
    assert list((tmp_path / "cache" / "waveforms").iterdir()) == []
