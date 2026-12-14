from fractions import Fraction
from pathlib import Path

import pytest

from app.domain.errors import DomainValidationError
from app.domain.media import (
    AudioStreamInfo,
    MediaFingerprint,
    MediaInfo,
    MediaSource,
    VideoStreamInfo,
    new_media_id,
)
from app.domain.project import FrameRate

MEDIA_PATH = Path(r"C:\Vídeos\Jogo 2026.12.14.mp4")


def video(**changes):
    values = {"index": 0, "codec_name": "h264", "width": 1920, "height": 1080}
    return VideoStreamInfo(**{**values, **changes})


def audio(index=1, **changes):
    values = {"codec_name": "aac", "sample_rate": 48000, "channels": 2}
    return AudioStreamInfo(index=index, **{**values, **changes})


def source(**changes):
    values = {
        "media_id": new_media_id(),
        "path": MEDIA_PATH,
        "fingerprint": MediaFingerprint(1024, 1),
        "info": MediaInfo(Fraction(10), video(), (audio(),)),
    }
    return MediaSource(**{**values, **changes})


@pytest.mark.parametrize(
    ("rotation", "normalized", "size"),
    [
        (0, 0, (1920, 1080)),
        (90, 90, (1080, 1920)),
        (-90, 270, (1080, 1920)),
        (180, 180, (1920, 1080)),
        (450, 90, (1080, 1920)),
    ],
)
def test_rotation_is_normalized_and_swaps_display_size(rotation, normalized, size):
    stream = video(rotation=rotation)
    assert stream.rotation == normalized
    assert stream.display_size == size


@pytest.mark.parametrize(
    "changes",
    [
        {"rotation": 45},
        {"rotation": 90.0},
        {"width": 0},
        {"height": -2},
        {"index": -1},
        {"codec_name": " "},
        {"frame_rate": 30},
    ],
)
def test_invalid_video_stream(changes):
    with pytest.raises(DomainValidationError):
        video(**changes)


def test_odd_source_dimensions_are_allowed():
    # O projeto exige dimensões pares; a mídia de origem pode ter qualquer tamanho.
    assert video(width=1919, height=1079).display_size == (1919, 1079)


def test_variable_frame_rate_is_recorded():
    stream = video(frame_rate=FrameRate(60), variable_frame_rate=True)
    assert stream.variable_frame_rate


@pytest.mark.parametrize("changes", [{"sample_rate": 0}, {"channels": 0}, {"title": None}])
def test_invalid_audio_stream(changes):
    with pytest.raises(DomainValidationError):
        audio(**changes)


def test_several_audio_tracks_game_and_microphone():
    info = MediaInfo(Fraction(10), video(), [audio(1), audio(2, channels=1, title="Microfone")])

    assert info.has_video and info.has_audio
    assert [a.index for a in info.audio] == [1, 2]
    assert isinstance(info.audio, tuple)


def test_video_without_audio_and_audio_only():
    assert not MediaInfo(1, video()).has_audio
    assert not MediaInfo(1, audio=(audio(0),)).has_video


@pytest.mark.parametrize(
    ("duration", "streams"),
    [
        (0, {"video": video()}),
        (1.5, {"video": video()}),
        (1, {}),
        (1, {"video": video(index=1), "audio": (audio(1),)}),
    ],
)
def test_invalid_media_info(duration, streams):
    with pytest.raises(DomainValidationError):
        MediaInfo(duration, **streams)


@pytest.mark.parametrize("fingerprint", [(-1, 0), (0, -1), (1.0, 0), (True, 0)])
def test_invalid_fingerprint(fingerprint):
    with pytest.raises(DomainValidationError):
        MediaFingerprint(*fingerprint)


def test_media_source_identity_is_the_id():
    first = source()
    moved = source(media_id=first.media_id.upper(), path=Path(r"D:\outro\lugar.mp4"))

    assert first == moved
    assert hash(first) == hash(moved)
    assert first != source()
    assert first.display_name == "Jogo 2026.12.14.mp4"


@pytest.mark.parametrize(
    "changes",
    [
        {"media_id": "abc"},
        {"media_id": 1},
        {"path": Path("relativo.mp4")},
        {"path": r"C:\a.mp4"},
        {"fingerprint": None},
        {"info": None},
    ],
)
def test_invalid_media_source(changes):
    with pytest.raises(DomainValidationError):
        source(**changes)
