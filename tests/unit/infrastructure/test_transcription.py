"""Transcrição em trechos pelo filtro whisper, com um FFmpeg falso (frases inventadas)."""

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
from app.infrastructure.ffmpeg.speech_chunks import plan_chunks
from app.infrastructure.ffmpeg.transcription import filter_value, model_argument


def source(path, seconds=25, audio=1):
    streams = tuple(AudioStreamInfo(i + 1, "aac", 48000, 2) for i in range(audio))
    video = None if audio else VideoStreamInfo(0, "h264", 1920, 1080)
    info = MediaInfo(Fraction(seconds), video, streams)
    return MediaSource(new_media_id(), path, MediaFingerprint(1, 1), info)


def unescape(value):
    for _ in range(2):  # grafo e opção
        value = re.sub(r"\\(.)", r"\1", value)
    return value


def loud(seconds, quiet=()):
    """Níveis a cada 0,1 s: som alto, com silêncio nos intervalos ``quiet``."""
    levels = []
    for i in range(round(seconds * 10)):
        t = i / 10
        levels.append(-80.0 if any(a <= t < b for a, b in quiet) else -20.0)
    return levels


class FakeWhisper:
    """Responde à medição de nível e grava as palavras de cada grupo onde o filtro gravaria."""

    def __init__(self, groups, levels=None, fail_gpu=False, fail_cpu=False):
        self.groups = list(groups)  # linhas por grupo
        self.levels = levels
        self.fail_gpu, self.fail_cpu = fail_gpu, fail_cpu
        self.calls = []

    def __call__(self, args, on_line, check_cancelled=None, stall_timeout=None, cwd=None):
        graph = args[args.index("-filter_complex") + 1]
        if "astats" in graph:  # medição de nível
            destination = unescape(graph.split(":file=")[1])
            levels = self.levels if self.levels is not None else loud(25)
            text = "".join(f"frame:{i}\nlavfi.astats.Overall.RMS_level={v}\n"
                           for i, v in enumerate(levels))  # fmt: skip
            Path(destination).write_text(text, encoding="utf-8")
            on_line("out_time_us=1000000")
            return CommandResult(0, "", "")
        self.cwd = cwd
        gpu = ":use_gpu=1:" in graph
        self.calls.append((args[args.index("-ss") + 1], args[args.index("-t") + 1], gpu, graph))
        if (gpu and self.fail_gpu) or (not gpu and self.fail_cpu):
            return CommandResult(1, "", "falha")
        on_line("out_time_us=15000000")
        on_line("out_time_us=N/A")
        lines = self.groups.pop(0) if self.groups else []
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


def make(tmp_path, model, fake, group=40):
    return FFmpegTranscriber(Path("ffmpeg"), model, tmp_path / "cache", group_chunks=group,
                             streamer=fake)  # fmt: skip


def line(start, end, text):
    return f'{{"start":{start},"end":{end},"text":"{text}","language":"pt"}}'


def test_chunks_come_back_to_recording_time_as_sentences(tmp_path, media):
    path, model = media
    # 60 s: silêncio de 20 a 33 s; o primeiro corte cai no ponto mais baixo (20 s)
    levels = loud(60, quiet=[(20, 33)])
    fake = FakeWhisper(
        [
            [line(1000, 1400, " Boa!"), line(2000, 2300, " Nossa,"), line(2300, 2600, " que"),
             line(2600, 3000, " jogada"), line(3000, 3100, "!"),
             line(25000, 29000, " E aí"),  # no enchimento do 1º trecho: descartado
             line(30000, 30400, " Vamos"), line(30400, 30800, " embora."),
             line(31000, 32000, " E aí")]  # frase inventada sozinha: descartada
        ],
        levels=levels,
    )  # fmt: skip
    progress = []
    transcript = make(tmp_path, model, fake).transcribe(source(path, seconds=60), progress.append)

    assert [s.text for s in transcript.segments] == ["Boa!", "Nossa, que jogada!", "Vamos embora."]
    vamos = transcript.segments[2]
    assert vamos.start == pytest.approx(32.7)  # 2º trecho começa 0,3 s antes do som (33 s)
    assert [w.text for w in vamos.words] == ["Vamos", "embora."]
    assert transcript.segments[1].words[-1].text == "jogada!"  # pontuação solta vai junto
    graph = fake.calls[0][3]
    assert ":queue=30:max_len=1:" in graph and "apad=whole_len=480000" in graph
    assert progress[0] == pytest.approx(0.05 * 1 / 60) and progress[-1] == 1.0


def test_groups_of_chunks_share_one_call_each(tmp_path, media):
    path, model = media
    fake = FakeWhisper([[line(1000, 1500, " Boa!")], [line(30500, 31000, " Eita!")]],
                       levels=loud(100))  # fmt: skip
    transcript = make(tmp_path, model, fake, group=2).transcribe(source(path, seconds=100))
    chunks = plan_chunks(loud(100), 100.0)
    assert len(fake.calls) == -(-len(chunks) // 2)
    assert [float(c[0]) for c in fake.calls] == [chunks[i].start for i in range(0, len(chunks), 2)]
    assert all(c[3].count("apad=") <= 2 for c in fake.calls)
    eita = transcript.segments[1]  # 30,5 s no 2º grupo = 0,5 s dentro do 2º trecho dele
    assert eita.start == pytest.approx(chunks[3].start + 0.5)


def test_result_is_cached_per_file_and_model(tmp_path, media):
    path, model = media
    fake = FakeWhisper([[line(0, 900, " Boa!")]])
    first = make(tmp_path, model, fake).transcribe(source(path))
    again = make(tmp_path, model, FakeWhisper([])).transcribe(source(path))
    assert again == first and first.segments[0].words
    model.write_bytes(b"outro modelo")  # outro tamanho: transcreve de novo
    other = FakeWhisper([[line(0, 900, " Nossa!")]])
    assert make(tmp_path, model, other).transcribe(source(path)).segments[0].text == "Nossa!"


def test_silent_recording_skips_the_whisper_pass(tmp_path, media):
    path, model = media
    fake = FakeWhisper([], levels=[-90.0] * 250)
    assert make(tmp_path, model, fake).transcribe(source(path)).segments == ()
    assert fake.calls == []


def test_gpu_failure_falls_back_to_the_processor_once(tmp_path, media):
    path, model = media
    fake = FakeWhisper([[line(0, 900, " Boa!")], [line(0, 900, " Eita!")]], levels=loud(40),
                       fail_gpu=True)  # fmt: skip
    subject = make(tmp_path, model, fake, group=1)
    transcript = subject.transcribe(source(path, seconds=40))
    assert [c[2] for c in fake.calls] == [True, False, False]  # o 2º grupo já vai pela CPU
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

    def unreadable(args, on_line, *rest, **kwargs):
        return CommandResult(1, "", "erro")

    with pytest.raises(AnalysisError, match="ler o áudio"):
        make(tmp_path, model, unreadable).transcribe(source(path))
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

    fake = FakeWhisper([[line(0, 900, " Boa!")]] * 3, levels=loud(60))
    with pytest.raises(Cancelled):
        make(tmp_path, model, fake, group=1).transcribe(source(path, 60), check_cancelled=cancel)
    assert len(fake.calls) == 1
    assert not (tmp_path / "cache" / "transcripts").exists()
    assert list((tmp_path / "temp").iterdir()) == []


def test_several_audio_tracks_are_mixed_before_transcribing(tmp_path, media):
    path, model = media
    fake = FakeWhisper([[]])
    make(tmp_path, model, fake).transcribe(source(path, audio=2))
    assert fake.calls[0][3].startswith("[0:1][0:2]amix=inputs=2:normalize=0,aresample=16000,")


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
    make(tmp_path, model, fake).transcribe(source(path))
    assert fake.cwd == folder and "whisper=model=modelo.bin:" in fake.calls[0][3]
    with pytest.raises(AnalysisError, match="sem acentos"):
        model_argument(folder / "modelo é.bin")


def test_stretched_words_are_heard_again_and_kept(tmp_path, media):
    """Som de jogo por 10 s e depois a fala: o modelo estica "Fala" desde o começo do trecho.
    Ouvindo a partir de cada segundo, vale a última vez antes de a palavra sumir."""
    path, model = media
    fake = FakeWhisper([[line(0, 10400, " Fala"), line(10400, 11000, " pessoal.")]])
    subject = make(tmp_path, model, fake)
    recording = source(path, seconds=20)
    before = subject.transcribe(recording)
    assert before.doubtful == ((0.0, 20.0),)
    assert subject.align(recording, before, [(30.0, 40.0)]) is before  # fora da timeline
    # escuta n: começa em n s; a fala está aos 10 s. Aos 16 s o modelo inventa a frase de novo
    again = []
    for n in range(11):
        again += [line(n * 30000, n * 30000 + (10 - n) * 1000 + 400, " Fala"),
                  line(n * 30000 + (10 - n) * 1000 + 400, n * 30000 + (10 - n) * 1000 + 1000,
                       " pessoal.")]  # fmt: skip
    again += [line(16 * 30000, 16 * 30000 + 300, " Fala"),
              line(16 * 30000 + 300, 16 * 30000 + 900, " pessoal.")]  # fmt: skip
    fake.groups = [again]
    after = subject.align(recording, before, [(0.0, 15.0)])
    words = [w for s in after.segments for w in s.words]
    assert [w.text for w in words] == ["Fala", "pessoal."]
    assert [w.start for w in words] == [pytest.approx(10.0), pytest.approx(10.4)]
    assert after.doubtful == ()
    calls = len(fake.calls)
    assert make(tmp_path, model, fake).align(recording, before, [(0.0, 15.0)]) == after
    assert len(fake.calls) == calls  # guardado em cache


def test_failure_to_fix_the_times_keeps_the_captions(tmp_path, media):
    path, model = media
    fake = FakeWhisper([[line(0, 10400, " Fala"), line(10400, 11000, " pessoal.")]])
    subject = make(tmp_path, model, fake)
    before = subject.transcribe(source(path, seconds=20))
    fake.fail_gpu = True
    after = subject.align(source(path, seconds=20), before, [(0.0, 15.0)])
    assert after == before


def test_fixing_times_stops_at_the_limit_and_continues_next_time(tmp_path, media):
    """Numa live inteira o acerto levaria mais que a transcrição: há um teto de tempo."""
    path, model = media
    raw = [line(n * 30000, n * 30000 + 9000, " Fala") for n in range(3)]
    fake = FakeWhisper([raw], levels=loud(70))
    recording = source(path, seconds=70)
    subject = FFmpegTranscriber(Path("ffmpeg"), model, tmp_path / "cache", streamer=fake,
                                align_seconds=0.0)  # fmt: skip
    before = subject.transcribe(recording)
    assert len(before.doubtful) == 3
    first = subject.align(recording, before, [(0.0, 70.0)])
    assert first.doubtful == before.doubtful[1:] and len(fake.calls) == 2
    second = subject.align(recording, before, [(0.0, 70.0)])
    assert second.doubtful == before.doubtful[2:] and len(fake.calls) == 3
