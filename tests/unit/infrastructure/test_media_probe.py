import json
from fractions import Fraction
from pathlib import Path

import pytest

from app.domain.media import MediaProbeError
from app.domain.project import FrameRate
from app.infrastructure.ffmpeg import CommandError, CommandResult, FFprobeMediaProber
from app.infrastructure.ffmpeg.probe import parse_media_info

PATH = Path(r"C:\midia\clipe.mp4")


def video(**changes):
    stream = {
        "index": 0,
        "codec_type": "video",
        "codec_name": "h264",
        "width": 1920,
        "height": 1080,
        "r_frame_rate": "30/1",
        "avg_frame_rate": "30/1",
    }
    return {**stream, **changes}


def audio(index=1, **changes):
    stream = {
        "index": index,
        "codec_type": "audio",
        "codec_name": "aac",
        "sample_rate": "48000",
        "channels": 2,
    }
    return {**stream, **changes}


def document(*streams, format_name="mov,mp4,m4a,3gp,3g2,mj2", duration="79.411995"):
    return {
        "format": {"format_name": format_name, "duration": duration},
        "streams": list(streams),
    }


def parse(*streams, **kwargs):
    return parse_media_info(document(*streams, **kwargs), PATH)


def test_constant_frame_rate():
    info = parse(video(), audio())

    assert info.duration == Fraction(79411995, 1000000)
    assert info.video.frame_rate == FrameRate.FPS_30
    assert not info.video.variable_frame_rate
    assert info.audio[0].sample_rate == 48000


@pytest.mark.parametrize(
    ("nominal", "average", "variable"),
    [
        ("60/1", "1772000000/29726377", True),  # perfil de gravação com taxa variável
        ("30000/1001", "30000/1001", False),
        ("30/1", "29999/1000", False),  # diferença menor que 0,1%
        ("30/1", "1530/89", True),
    ],
)
def test_variable_frame_rate_detection(nominal, average, variable):
    stream = video(r_frame_rate=nominal, avg_frame_rate=average)
    assert parse(stream).video.variable_frame_rate is variable


@pytest.mark.parametrize("average", ["0/0", "90000/1", "abc", None])
def test_unusable_average_rate_means_unknown_and_variable(average):
    stream = video(avg_frame_rate=average)

    parsed = parse(stream).video

    assert parsed.frame_rate is None
    assert parsed.variable_frame_rate


@pytest.mark.parametrize(
    ("side_data", "rotation"),
    [([{"rotation": 90}], 90), ([{"rotation": -90}], 270), ([{"rotation": 0.4}], 0), ([], 0)],
)
def test_rotation(side_data, rotation):
    assert parse(video(side_data_list=side_data)).video.rotation == rotation


def test_cover_art_is_not_video():
    cover = video(index=1, codec_name="png", disposition={"attached_pic": 1})

    info = parse(audio(0), cover, format_name="mp3")

    assert info.video is None


def test_multiple_audio_tracks_keep_titles_and_skip_broken_ones():
    info = parse(
        video(),
        audio(1, tags={"title": "Jogo"}),
        audio(2, tags={"title": "Microfone", "handler_name": "x"}, channels=1),
        audio(3, sample_rate="0"),
    )

    assert [(a.index, a.title, a.channels) for a in info.audio] == [
        (1, "Jogo", 2),
        (2, "Microfone", 1),
    ]


def test_stream_duration_used_when_file_has_none():
    info = parse(video(duration="2.5"), duration=None)
    assert info.duration == Fraction(5, 2)


@pytest.mark.parametrize("name", ["png_pipe", "image2", "gif", "webp_pipe"])
def test_images_are_rejected(name):
    with pytest.raises(MediaProbeError, match="JPG ou PNG"):
        parse(video(), format_name=name)


@pytest.mark.parametrize(
    ("streams", "duration", "message"),
    [
        ((), "1", "nem áudio"),
        (({"index": 0, "codec_type": "data"},), "1", "nem áudio"),
        ((video(),), None, "duração"),
        ((video(),), "0", "duração"),
    ],
)
def test_unusable_media(streams, duration, message):
    with pytest.raises(MediaProbeError, match=message):
        parse(*streams, duration=duration)


# --- execução ------------------------------------------------------------------------


def prober_returning(result):
    def runner(args, timeout, check_cancelled=None):
        if isinstance(result, Exception):
            raise result
        return result

    return FFprobeMediaProber(Path("ffprobe.exe"), runner=runner)


def test_probe_builds_media_source(tmp_path):
    media = tmp_path / "Vídeo com acento.mp4"
    media.write_bytes(b"123")
    calls = []

    def runner(args, timeout, check_cancelled=None):
        calls.append(args)
        return CommandResult(0, json.dumps(document(video())), "")

    source = FFprobeMediaProber(Path("ffprobe.exe"), runner=runner).probe(media)

    assert source.path == media
    assert source.fingerprint.size_bytes == 3
    assert source.fingerprint.modified_ns > 0
    assert calls[0][-1] == str(media)
    assert calls[0][calls[0].index("-protocol_whitelist") + 1] == "file"


@pytest.mark.parametrize(
    "result",
    [
        CommandResult(1, "", "moov atom not found"),
        CommandResult(0, "{quebrado", ""),
        CommandResult(0, "[]", ""),
        CommandError("Tempo limite"),
    ],
)
def test_probe_failures_become_media_errors(tmp_path, result):
    media = tmp_path / "a.mp4"
    media.write_bytes(b"x")

    with pytest.raises(MediaProbeError) as info:
        prober_returning(result).probe(media)

    assert info.value.path == media


def test_missing_file_and_folder_are_reported(tmp_path):
    prober = prober_returning(CommandResult(0, "{}", ""))
    for target in (tmp_path / "sumiu.mp4", tmp_path):
        with pytest.raises(MediaProbeError, match="não encontrado"):
            prober.probe(target)
