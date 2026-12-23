from fractions import Fraction
from pathlib import Path

import pytest

from app.domain.media import (
    AudioStreamInfo,
    MediaFingerprint,
    MediaInfo,
    MediaSource,
    ThumbnailError,
    VideoStreamInfo,
    new_media_id,
)
from app.infrastructure.ffmpeg import CommandError, CommandResult, FFmpegThumbnailer


@pytest.fixture
def media_file(tmp_path):
    path = tmp_path / "Vídeo.mp4"
    path.write_bytes(b"x")
    return path


def source(path, *, video=True):
    return MediaSource(
        new_media_id(),
        path,
        MediaFingerprint(1, 1),
        MediaInfo(
            Fraction(10),
            VideoStreamInfo(0, "h264", 320, 240) if video else None,
            () if video else (AudioStreamInfo(0, "mp3", 44100, 2),),
        ),
    )


class FakeFFmpeg:
    """Escreve o arquivo de saída; ``empty_first`` faz a primeira tentativa não gerar nada."""

    def __init__(self, returncode=0, empty_first=False):
        self.calls = []
        self.returncode = returncode
        self.empty_first = empty_first

    def __call__(self, args, timeout, check_cancelled=None):
        self.calls.append(args)
        if not (self.empty_first and len(self.calls) == 1) and self.returncode == 0:
            Path(args[-1]).write_bytes(b"jpeg")
        return CommandResult(self.returncode, "", "erro")


def thumbnailer(tmp_path, runner):
    return FFmpegThumbnailer(Path("ffmpeg.exe"), tmp_path / "cache", runner=runner)


def cache_files(tmp_path):
    folder = tmp_path / "cache" / "thumbnails"
    return sorted(p.name for p in folder.iterdir()) if folder.exists() else []


def test_generates_once_from_the_middle_and_reuses_cache(tmp_path, media_file):
    runner = FakeFFmpeg()
    provider = thumbnailer(tmp_path, runner)

    first = provider.thumbnail(source(media_file))
    second = provider.thumbnail(source(media_file))  # outro media_id, mesmo arquivo

    assert first == second and first.read_bytes() == b"jpeg"
    assert len(runner.calls) == 1
    args = runner.calls[0]
    assert args[args.index("-ss") + 1] == "5.000"
    assert cache_files(tmp_path) == [first.name]


def test_rewritten_file_gets_new_thumbnail(tmp_path, media_file):
    provider = thumbnailer(tmp_path, FakeFFmpeg())
    media = source(media_file)
    first = provider.thumbnail(media)

    media_file.write_bytes(b"outro conteudo")  # mesmo MediaSource, arquivo regravado

    assert provider.thumbnail(media) != first


def test_falls_back_to_the_start(tmp_path, media_file):
    runner = FakeFFmpeg(empty_first=True)

    assert thumbnailer(tmp_path, runner).thumbnail(source(media_file)) is not None
    assert [call[call.index("-ss") + 1] for call in runner.calls] == ["5.000", "0.000"]


def test_failure_raises_and_leaves_no_partial_file(tmp_path, media_file):
    with pytest.raises(ThumbnailError):
        thumbnailer(tmp_path, FakeFFmpeg(returncode=1)).thumbnail(source(media_file))

    assert cache_files(tmp_path) == []


def test_cancel_and_timeout_leave_no_partial_file(tmp_path, media_file):
    class Stop(Exception):
        pass

    def cancelled(args, timeout, check_cancelled=None):
        Path(args[-1]).write_bytes(b"meio")
        raise Stop

    with pytest.raises(Stop):
        thumbnailer(tmp_path, cancelled).thumbnail(source(media_file))
    assert cache_files(tmp_path) == []

    def timed_out(args, timeout, check_cancelled=None):
        raise CommandError("Tempo limite")

    with pytest.raises(ThumbnailError, match="Tempo limite"):
        thumbnailer(tmp_path, timed_out).thumbnail(source(media_file))


def test_audio_only_and_missing_file_have_no_thumbnail(tmp_path, media_file):
    runner = FakeFFmpeg()
    provider = thumbnailer(tmp_path, runner)

    assert provider.thumbnail(source(media_file, video=False)) is None
    assert provider.thumbnail(source(tmp_path / "sumiu.mp4")) is None
    assert runner.calls == []


def test_frame_at_uses_the_requested_instant_and_small_size(tmp_path, media_file):
    runner = FakeFFmpeg()
    provider = thumbnailer(tmp_path, runner)
    item = source(media_file)

    first = provider.frame_at(item, Fraction(3))
    assert provider.frame_at(item, Fraction(3)) == first and len(runner.calls) == 1
    assert provider.frame_at(item, Fraction(4)) != first
    args = runner.calls[0]
    assert args[args.index("-ss") + 1] == "3.000"
    assert "w=160:h=90" in args[args.index("-vf") + 1]
    assert provider.frame_at(source(media_file, video=False), Fraction(1)) is None


def test_picture_is_large_and_kept_apart_from_the_strip(tmp_path, media_file):
    runner = FakeFFmpeg()
    provider = thumbnailer(tmp_path, runner)
    item = source(media_file)
    strip = provider.frame_at(item, Fraction(3))
    large = provider.picture(item, Fraction(3))
    assert large != strip and provider.picture(item, Fraction(3)) == large
    assert len(runner.calls) == 2
    assert "w=1280:h=1280" in runner.calls[1][runner.calls[1].index("-vf") + 1]
