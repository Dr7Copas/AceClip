from fractions import Fraction
from pathlib import Path

import pytest

from app.domain.highlights import AnalysisError
from app.domain.media import (
    AudioStreamInfo,
    MediaFingerprint,
    MediaInfo,
    MediaSource,
    VideoStreamInfo,
    new_media_id,
)
from app.infrastructure.ffmpeg import CommandError, CommandResult, FFmpegMediaAnalyzer
from app.infrastructure.ffmpeg.analysis import build_graph


def source(path, *, audio=1, video=True, seconds=2):
    streams = tuple(AudioStreamInfo(i + 1, "aac", 48000, 2) for i in range(audio))
    info = MediaInfo(
        Fraction(seconds), VideoStreamInfo(0, "h264", 1920, 1080) if video else None, streams
    )
    return MediaSource(new_media_id(), path, MediaFingerprint(1, 1), info)


def metadata(pairs, key):
    return "".join(f"frame:{i} pts:{i} pts_time:{t}\n{key}={v}\n" for i, (t, v) in enumerate(pairs))


class FakeFFmpeg:
    """Grava os arquivos que o FFmpeg gravaria na pasta de trabalho e emite progresso."""

    def __init__(self, keyframes="0\n2\n4\n6\n", returncode=0):
        self.keyframes, self.returncode = keyframes, returncode
        self.streams, self.probes, self.graphs = [], [], []

    def probe(self, args, timeout, check_cancelled=None):
        self.probes.append(args)
        return CommandResult(0, self.keyframes, "")

    def stream(self, args, on_line, check_cancelled=None, cwd=None):
        self.streams.append(args)
        self.graphs.append((cwd / "grafo.txt").read_text(encoding="utf-8"))
        (cwd / "volume0.txt").write_text(
            metadata([(0.0, -40), (0.1, "-inf"), (1.0, -20.5)], "lavfi.r128.M"), encoding="utf-8"
        )
        (cwd / "volume1.txt").write_text(metadata([(0.1, -30)], "lavfi.r128.M"), encoding="utf-8")
        (cwd / "silencio_inicio.txt").write_text(
            metadata([(0.5, 0.4)], "lavfi.silence_start"), encoding="utf-8"
        )
        (cwd / "silencio_fim.txt").write_text(
            metadata([(0.9, 0.9)], "lavfi.silence_end"), encoding="utf-8"
        )
        (cwd / "cenas.txt").write_text(
            metadata([(0.0, 0.0), (1.5, 33.33)], "lavfi.scd.score"), encoding="utf-8"
        )
        for line in ("out_time_us=1000000", "out_time_us=N/A", "progress=end"):
            on_line(line)
        return CommandResult(self.returncode, "", "erro do ffmpeg")


def analyzer(tmp_path, fake):
    return FFmpegMediaAnalyzer(
        Path("ffmpeg.exe"), Path("ffprobe.exe"), tmp_path / "cache", fake.probe, fake.stream
    )


@pytest.fixture
def media(tmp_path):
    path = tmp_path / "live.mp4"
    path.write_bytes(b"x")
    return path


def test_reads_signals_reports_progress_and_caches(tmp_path, media):
    fake = FakeFFmpeg()
    progress = []
    item = source(media)

    signals = analyzer(tmp_path, fake).analyze(item, progress.append)

    assert signals.duration == 2 and signals.loudness_step == 0.1
    assert signals.loudness[:2] == (-40.0, -70.0) and signals.loudness[10] == -20.5
    assert signals.scene_cuts == ((1.5, 33.3),)
    assert signals.silences == ((0.4, 0.9),)
    assert progress == [0.5]
    assert "-skip_frame" in fake.streams[0]  # quadros-chave a cada 2 s
    assert analyzer(tmp_path, fake).analyze(item) == signals and len(fake.streams) == 1
    media.write_bytes(b"regravado")
    analyzer(tmp_path, fake).analyze(item)
    assert len(fake.streams) == 2


def test_sparse_keyframes_sample_two_frames_per_second(tmp_path, media):
    fake = FakeFFmpeg(keyframes="0\n10\n20\n30\n")
    analyzer(tmp_path, fake).analyze(source(media))
    assert "-skip_frame" not in fake.streams[0] and "fps=2," in fake.graphs[0]


def test_two_audio_tracks_take_the_louder_and_skip_silences(tmp_path, media):
    fake = FakeFFmpeg()
    signals = analyzer(tmp_path, fake).analyze(source(media, audio=2))
    assert signals.loudness[1] == -30.0 and signals.silences == ()
    assert "[a1]" in fake.graphs[0] and fake.streams[0].count("-map") == 3


def test_audio_only_media_has_no_scene_pass(tmp_path, media):
    fake = FakeFFmpeg()
    signals = analyzer(tmp_path, fake).analyze(source(media, video=False))
    assert signals.scene_cuts == () and fake.probes == [] and "scdet" not in fake.graphs[0]


def test_failures_become_analysis_errors(tmp_path, media):
    with pytest.raises(AnalysisError, match="não tem áudio"):
        analyzer(tmp_path, FakeFFmpeg()).analyze(source(media, audio=0))
    with pytest.raises(AnalysisError, match="não encontrado"):
        analyzer(tmp_path, FakeFFmpeg()).analyze(source(tmp_path / "sumiu.mp4"))
    with pytest.raises(AnalysisError, match="não conseguiu"):
        analyzer(tmp_path, FakeFFmpeg(returncode=1)).analyze(source(media))

    def broken(args, on_line, check_cancelled=None, cwd=None):
        raise CommandError("sem progresso")

    fake = FakeFFmpeg()
    stuck = FFmpegMediaAnalyzer(Path("f"), Path("p"), tmp_path / "c", fake.probe, broken)
    with pytest.raises(AnalysisError, match="sem progresso"):
        stuck.analyze(source(media))
    assert not (tmp_path / "c" / "analysis").exists() or not any(
        (tmp_path / "c" / "analysis").iterdir()
    )


def test_graph_names_streams_by_index():
    graph = build_graph(3, [1, 2], keyframes_only=True)
    assert graph.startswith("[0:3]scale=320:-2,scdet,")
    assert "[0:1]ebur128" in graph and "[0:2]ebur128" in graph and "silencedetect" not in graph


def test_cancel_propagates_and_leaves_no_cache_or_work_folder(tmp_path, media, monkeypatch):
    import tempfile

    class Cancelled(Exception):
        pass

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "temp"))
    (tmp_path / "temp").mkdir()
    fake = FakeFFmpeg()

    def cancelled_stream(args, on_line, check_cancelled=None, cwd=None):
        fake.stream(args, on_line, None, cwd)
        check_cancelled()

    def cancel():
        raise Cancelled

    subject = FFmpegMediaAnalyzer(
        Path("f"), Path("p"), tmp_path / "c", fake.probe, cancelled_stream
    )
    with pytest.raises(Cancelled):
        subject.analyze(source(media), check_cancelled=cancel)
    assert not (tmp_path / "c" / "analysis").exists()
    assert list((tmp_path / "temp").iterdir()) == []
