"""Transcrição em blocos pelo filtro whisper, com um FFmpeg falso (frases inventadas)."""

import re
import tempfile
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
from app.infrastructure.ffmpeg import CommandError, CommandResult, FFmpegTranscriber
from app.infrastructure.ffmpeg.transcription import filter_value, model_argument, parse_lines


def source(path, seconds=25, audio=1):
    streams = tuple(AudioStreamInfo(i + 1, "aac", 48000, 2) for i in range(audio))
    video = None if audio else VideoStreamInfo(0, "h264", 1920, 1080)
    info = MediaInfo(Fraction(seconds), video, streams)
    return MediaSource(new_media_id(), path, MediaFingerprint(1, 1), info)


def unescape(value):
    for _ in range(2):  # grafo e opção
        value = re.sub(r"\\(.)", r"\1", value)
    return value


class FakeWhisper:
    """Grava o JSON de cada bloco onde o filtro gravaria e emite progresso."""

    def __init__(self, blocks, fail_gpu=False, fail_cpu=False):
        self.blocks = list(blocks)  # linhas por bloco
        self.fail_gpu, self.fail_cpu = fail_gpu, fail_cpu
        self.calls = []

    def __call__(self, args, on_line, check_cancelled=None, stall_timeout=None, cwd=None):
        self.cwd = cwd
        graph = args[args.index("-filter_complex") + 1]
        gpu = ":use_gpu=1:" in graph
        self.calls.append((args[args.index("-ss") + 1], args[args.index("-t") + 1], gpu, graph))
        if (gpu and self.fail_gpu) or (not gpu and self.fail_cpu):
            return CommandResult(1, "", "falha")
        on_line("out_time_us=5000000")
        on_line("out_time_us=N/A")
        lines = self.blocks.pop(0)
        if lines is not None:
            destination = unescape(graph.split("destination=")[1])
            Path(destination).write_text("\n".join(lines) + "\n", encoding="utf-8")
        if check_cancelled is not None:
            check_cancelled()
        return CommandResult(0, "", "")


@pytest.fixture
def media(tmp_path):
    path = tmp_path / "live.mp4"
    path.write_bytes(b"x")
    model = tmp_path / "modelo.bin"
    model.write_bytes(b"m")
    return path, model


def make(tmp_path, model, fake, block=10):
    return FFmpegTranscriber(Path("ffmpeg"), model, tmp_path / "cache", block_seconds=block,
                             streamer=fake)  # fmt: skip


def line(start, end, text):
    return f'{{"start":{start},"end":{end},"text":"{text}","language":"pt"}}'


def test_blocks_are_offset_filtered_and_progress_spans_all_of_them(tmp_path, media):
    path, model = media
    fake = FakeWhisper([
        [line(1000, 2500, "Boa!"), line(3000, 3500, "E aí"), line(4000, 4100, "Obrigado.")],
        [line(500, 1500, "Nossa, que isso")],
        None,  # bloco sem fala: o filtro não grava nada
    ])  # fmt: skip
    progress = []
    transcript = make(tmp_path, model, fake).transcribe(source(path), progress.append)

    assert [(s.start, s.end, s.text) for s in transcript.segments] == [
        (1.0, 2.5, "Boa!"),
        (10.5, 11.5, "Nossa, que isso"),
    ]
    assert [(c[0], c[1]) for c in fake.calls] == [("0.000", "10.000"), ("10.000", "10.000"),
                                                   ("20.000", "5.000")]  # fmt: skip
    assert progress == pytest.approx([0.5 / 3, 1.5 / 3, (2 + 1) / 3, 1.0])
    assert all("whisper=model=" in c[3] and ":language=pt:" in c[3] for c in fake.calls)


def test_result_is_cached_per_file_and_model(tmp_path, media):
    path, model = media
    fake = FakeWhisper([[line(0, 900, "Boa!")]])
    first = make(tmp_path, model, fake, block=600).transcribe(source(path))
    again = make(tmp_path, model, FakeWhisper([]), block=600).transcribe(source(path))
    assert again == first
    model.write_bytes(b"outro modelo")  # outro tamanho: transcreve de novo
    other = FakeWhisper([[line(0, 900, "Nossa!")]])
    assert make(tmp_path, model, other, block=600).transcribe(source(path)).segments[0].text == (
        "Nossa!"
    )


def test_gpu_failure_falls_back_to_the_processor_once(tmp_path, media):
    path, model = media
    fake = FakeWhisper([[line(0, 900, "Boa!")], [line(0, 900, "Eita!")]], fail_gpu=True)
    subject = make(tmp_path, model, fake)
    transcript = subject.transcribe(source(path, seconds=20))
    assert [c[2] for c in fake.calls] == [True, False, False]  # o 2º bloco já vai pela CPU
    assert not subject.use_gpu and len(transcript.segments) == 2


def test_failures_become_messages(tmp_path, media):
    path, model = media
    both = make(tmp_path, model, FakeWhisper([[]], fail_gpu=True, fail_cpu=True))
    with pytest.raises(AnalysisError, match="não conseguiu transcrever"):
        both.transcribe(source(path))
    assert both.use_gpu  # as duas falharam: o problema é o arquivo, não a GPU

    def broken(*args, **kwargs):
        raise CommandError("travou")

    with pytest.raises(AnalysisError, match="travou"):
        make(tmp_path, model, broken).transcribe(source(path))
    with pytest.raises(AnalysisError, match="não tem áudio"):
        make(tmp_path, model, FakeWhisper([])).transcribe(source(path, audio=0))
    with pytest.raises(AnalysisError, match="não encontrado"):
        make(tmp_path, tmp_path / "sem.bin", FakeWhisper([])).transcribe(source(path))


def test_cancel_propagates_and_leaves_no_cache_or_work_folder(tmp_path, media, monkeypatch):
    path, model = media
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "temp"))
    (tmp_path / "temp").mkdir()

    class Cancelled(Exception):
        pass

    def cancel():
        raise Cancelled

    fake = FakeWhisper([[line(0, 900, "Boa!")], [line(0, 900, "Boa!")], [line(0, 900, "Boa!")]])
    with pytest.raises(Cancelled):
        make(tmp_path, model, fake).transcribe(source(path), check_cancelled=cancel)
    assert len(fake.calls) == 1
    assert not (tmp_path / "cache" / "transcripts").exists()
    assert list((tmp_path / "temp").iterdir()) == []


def test_several_audio_tracks_are_mixed_before_transcribing(tmp_path, media):
    path, model = media
    fake = FakeWhisper([[]])
    make(tmp_path, model, fake, block=600).transcribe(source(path, audio=2))
    assert fake.calls[0][3].startswith("[0:1][0:2]amix=inputs=2:normalize=0,aresample=16000,")


def test_parser_recovers_unescaped_quotes_and_skips_garbage():
    lines = [
        line(0, 1000, 'Ele disse "boa" agora'),  # o Whisper não escapa as aspas
        "{quebrado",
        "",
        line(2000, 1500, "fim antes do início"),
        line(3000, 4000, "Música"),
        line(5000, 6000, "Legendas pela comunidade Amara.org"),
    ]
    found = parse_lines(lines, 100.0, 103.0)
    assert [(s.start, s.end, s.text) for s in found] == [
        (100.0, 101.0, 'Ele disse "boa" agora'),
        (102.0, 102.0, "fim antes do início"),
    ]


def test_filter_values_escape_windows_paths():
    raw = r"C:\Users\Fulano\pasta com espaço, e 'aspas'\m;[1].bin"
    escaped = filter_value(raw)
    assert unescape(escaped) == raw.replace("\\", "/")
    assert ":" not in escaped.replace("\\:", "") and "," not in escaped.replace("\\,", "")


def test_runs_in_the_model_folder_so_accented_folders_work(tmp_path):
    folder = tmp_path / "Usuário José"
    folder.mkdir()
    model = folder / "modelo.bin"
    model.write_bytes(b"m")
    path = tmp_path / "live.mp4"
    path.write_bytes(b"x")
    fake = FakeWhisper([[]])
    make(tmp_path, model, fake, block=600).transcribe(source(path))
    assert fake.cwd == folder and "whisper=model=modelo.bin:" in fake.calls[0][3]
    with pytest.raises(AnalysisError, match="sem acentos"):
        model_argument(folder / "modelo é.bin")
