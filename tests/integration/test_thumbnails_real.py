"""Gera miniaturas de verdade a partir de vídeos criados no teste."""

import subprocess

import pytest

from app.domain.media import ThumbnailError
from app.infrastructure.ffmpeg import (
    FFmpegNotFoundError,
    FFmpegThumbnailer,
    FFprobeMediaProber,
    find_ffmpeg,
)

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def binaries():
    try:
        return find_ffmpeg().binaries
    except FFmpegNotFoundError as error:
        pytest.skip(f"FFmpeg indisponível: {error}")


def build(binaries, target, *args):
    command = [str(binaries.ffmpeg), "-v", "error", "-y", *args, str(target)]
    subprocess.run(command, check=True, capture_output=True, timeout=60)
    return target


def jpeg_size(path):
    from PySide6.QtGui import QImageReader

    size = QImageReader(str(path)).size()
    return size.width(), size.height()


@pytest.mark.ui
@pytest.mark.parametrize(("rotate", "portrait"), [(None, False), ("90", True)])
def test_thumbnail_fits_the_box_and_respects_rotation(binaries, tmp_path, qapp, rotate, portrait):
    video = build(
        binaries, tmp_path / "base.mp4", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30",
        "-t", "2", "-c:v", "libx264", "-pix_fmt", "yuv420p",
    )  # fmt: skip
    if rotate:
        video = build(
            binaries, tmp_path / "girado.mp4", "-display_rotation", rotate,
            "-i", str(video), "-c", "copy",
        )  # fmt: skip
    source = FFprobeMediaProber(binaries.ffprobe).probe(video)

    result = FFmpegThumbnailer(binaries.ffmpeg, tmp_path / "cache").thumbnail(source)

    width, height = jpeg_size(result)
    assert width <= 320 and height <= 180
    assert (height > width) is portrait


def test_broken_video_raises(binaries, tmp_path):
    video = build(
        binaries, tmp_path / "a.mp4", "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30",
        "-t", "1", "-c:v", "libx264",
    )  # fmt: skip
    source = FFprobeMediaProber(binaries.ffprobe).probe(video)
    video.write_bytes(b"lixo" * 100)

    with pytest.raises(ThumbnailError):
        FFmpegThumbnailer(binaries.ffmpeg, tmp_path / "cache").thumbnail(source)
