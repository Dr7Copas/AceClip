"""Usa o FFmpeg instalado na máquina. Pulado se não estiver disponível."""

import pytest

from app.infrastructure.ffmpeg import FFmpegNotFoundError, find_ffmpeg

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def installation():
    try:
        return find_ffmpeg()
    except FFmpegNotFoundError as error:
        pytest.skip(f"FFmpeg indisponível: {error}")


def test_real_ffmpeg_reports_version(installation):
    assert installation.version
    assert installation.binaries.ffmpeg.is_file()
    assert installation.binaries.ffprobe.is_file()
    assert installation.configuration, "linha 'configuration:' não encontrada"
