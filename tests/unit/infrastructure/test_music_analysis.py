"""Leitura do volume por faixa e cache da análise musical, com um FFmpeg falso."""

from fractions import Fraction
from pathlib import Path

import pytest

from app.domain.media import (
    AudioStreamInfo,
    MediaFingerprint,
    MediaInfo,
    MediaSource,
    VideoStreamInfo,
    new_media_id,
)
from app.domain.music import FLOOR_DB, HOP, SAMPLE_RATE, MusicAnalysisError
from app.infrastructure.ffmpeg import CommandError, CommandResult, FFmpegMusicAnalyzer
from app.infrastructure.ffmpeg.music import (
    FILTERS,
    MAX_SECONDS,
    build_graph,
    from_json,
    read_levels,
    to_json,
)

H = HOP / SAMPLE_RATE
KEY = "lavfi.astats.1.RMS_level"


def source(path, *, audio=1, seconds=20):
    streams = tuple(AudioStreamInfo(i + 3, "mp3", 44100, 2) for i in range(audio))
    video = None if audio else VideoStreamInfo(0, "h264", 1920, 1080)
    info = MediaInfo(Fraction(seconds), video, streams)
    return MediaSource(new_media_id(), path, MediaFingerprint(1, 1), info)


def clicks(seconds=20.0, bpm=120):
    """dB por quadro: um ataque a cada batida, igual em todas as faixas."""
    n = int(seconds / H)
    values = [-60.0] * n
    t = 0.5
    while t < seconds - 0.3:
        start = round(t / H)
        for k in range(8):
            if start + k < n:
                values[start + k] = max(values[start + k], -10.0 - 6 * k)
        t += 60 / bpm
    return values


class FakeFFmpeg:
    def __init__(self, returncode=0, values=None):
        self.calls = []
        self.returncode = returncode
        self.values = values if values is not None else clicks()

    def __call__(self, args, on_line, check_cancelled=None, cwd=None):
        self.calls.append(args)
        assert (Path(cwd) / "grafo.txt").is_file()
        for name in FILTERS:
            text = "".join(
                f"frame:{i} pts:{i * HOP} pts_time:{i * H}\n{KEY}={v}\n"
                for i, v in enumerate(self.values)
            )
            (Path(cwd) / f"{name}.txt").write_text(text, encoding="utf-8")
        on_line("out_time_us=10000000")
        on_line("progress=end")
        return CommandResult(self.returncode, "", "erro de teste")


@pytest.fixture
def media(tmp_path):
    path = tmp_path / "musica.mp3"
    path.write_bytes(b"x")
    return path


def test_analyzes_reports_progress_and_caches(tmp_path, media):
    fake = FakeFFmpeg()
    analyzer = FFmpegMusicAnalyzer(Path("ffmpeg"), tmp_path / "cache", streamer=fake)
    seen = []
    music = analyzer.analyze(source(media), seen.append)
    assert music.bpm == pytest.approx(120, rel=0.02)
    assert 35 <= len(music.beats_ms) <= 40
    assert seen == sorted(seen) and seen[-1] == 1.0
    assert 0.3 < seen[0] < 0.75  # metade do áudio lido pelo FFmpeg
    args = fake.calls[0]
    assert args[args.index("-/filter_complex") + 1] == "grafo.txt"
    assert args.count("-map") == len(FILTERS)
    again = analyzer.analyze(source(media))
    assert again == music and len(fake.calls) == 1
    assert len(list((tmp_path / "cache" / "music").glob("*.json"))) == 1


def test_cached_only_reads_and_never_runs_ffmpeg(tmp_path, media):
    fake = FakeFFmpeg()
    analyzer = FFmpegMusicAnalyzer(Path("ffmpeg"), tmp_path / "cache", streamer=fake)
    assert analyzer.cached(source(media)) is None
    assert fake.calls == []
    music = analyzer.analyze(source(media))
    assert analyzer.cached(source(media)) == music and len(fake.calls) == 1
    media.write_bytes(b"outro conteudo")
    assert analyzer.cached(source(media)) is None  # arquivo mudou
    assert analyzer.cached(source(tmp_path / "sumiu.mp3")) is None
    assert analyzer.cached(source(media, audio=0)) is None


def test_cache_follows_the_file_and_the_audio_stream(tmp_path, media):
    fake = FakeFFmpeg()
    analyzer = FFmpegMusicAnalyzer(Path("ffmpeg"), tmp_path / "cache", streamer=fake)
    analyzer.analyze(source(media))
    media.write_bytes(b"outro conteudo")
    analyzer.analyze(source(media))
    assert len(fake.calls) == 2


def test_refuses_media_without_audio_or_too_long(tmp_path, media):
    analyzer = FFmpegMusicAnalyzer(Path("ffmpeg"), tmp_path, streamer=FakeFFmpeg())
    with pytest.raises(MusicAnalysisError, match="não tem áudio"):
        analyzer.analyze(source(media, audio=0))
    with pytest.raises(MusicAnalysisError, match="60 minutos"):
        analyzer.analyze(source(media, seconds=MAX_SECONDS + 1))
    with pytest.raises(MusicAnalysisError, match="não encontrado"):
        analyzer.analyze(source(tmp_path / "sumiu.mp3"))


def test_ffmpeg_failures_become_music_errors(tmp_path, media):
    analyzer = FFmpegMusicAnalyzer(Path("ffmpeg"), tmp_path, streamer=FakeFFmpeg(returncode=1))
    with pytest.raises(MusicAnalysisError, match="não conseguiu"):
        analyzer.analyze(source(media))

    def broken(args, on_line, check_cancelled=None, cwd=None):
        raise CommandError("sem resposta")

    analyzer = FFmpegMusicAnalyzer(Path("ffmpeg"), tmp_path, streamer=broken)
    with pytest.raises(MusicAnalysisError, match="sem resposta"):
        analyzer.analyze(source(media))
    assert not (tmp_path / "music").exists()


def test_cancel_propagates_without_cache(tmp_path, media):
    class Stop(Exception):
        pass

    def cancel():
        raise Stop

    analyzer = FFmpegMusicAnalyzer(Path("ffmpeg"), tmp_path, streamer=FakeFFmpeg())
    with pytest.raises(Stop):
        analyzer.analyze(source(media), check_cancelled=cancel)
    assert not list(tmp_path.glob("music/*.json"))


def test_graph_uses_the_first_audio_stream_and_frames_before_splitting():
    graph = build_graph(3)
    assert graph.startswith("[0:3]aformat=sample_rates=22050:channel_layouts=mono,")
    assert graph.index("asetnsamples=n=256") < graph.index("asplit=4")
    for name in FILTERS:
        assert f"file={name}.txt[{name}]" in graph


def test_read_levels_floors_silence(tmp_path):
    path = tmp_path / "low.txt"
    path.write_text(
        f"frame:0 pts:0 pts_time:0\n{KEY}=-12.5\nframe:1 pts:256 pts_time:0.0116\n{KEY}=-inf\n"
        f"frame:2 pts:512 pts_time:0.0232\n{KEY}=nan\nframe:3 pts:768 pts_time:0.03\n{KEY}=-99\n",
        encoding="utf-8",
    )
    assert read_levels(path) == (-12.5, FLOOR_DB, FLOOR_DB, FLOOR_DB)
    assert read_levels(tmp_path / "sumiu.txt") == ()


def test_json_round_trip(tmp_path, media):
    music = FFmpegMusicAnalyzer(Path("ffmpeg"), tmp_path, streamer=FakeFFmpeg()).analyze(
        source(media)
    )
    assert from_json(to_json(music)) == music
