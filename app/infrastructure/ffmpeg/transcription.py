"""Transcreve a fala com o filtro ``whisper`` do FFmpeg (whisper.cpp), palavra por palavra.

Duas passadas por gravação: a primeira mede o nível do áudio (rápida, só decodifica o som) e
escolhe onde cortar (``speech_chunks``); a segunda transcreve os trechos, em grupos de até
``GROUP_CHUNKS`` por chamada (cada chamada carrega o modelo, ≈4 s). Tenta a GPU e, se falhar,
refaz o grupo pelo processador (bem mais lento). O FFmpeg roda na pasta do modelo: o
whisper.cpp não abre caminhos com acento no Windows.

O cache em ``cache/transcripts`` guarda o texto das conversas da gravação.
"""

import contextlib
import hashlib
import json
import logging
import os
import tempfile
import time
import uuid
from collections.abc import Callable, Sequence
from pathlib import Path

from app.domain.highlights import AnalysisError
from app.domain.media import MediaSource
from app.domain.preferences import path_key
from app.domain.speech import Transcript, TranscriptSegment, TranscriptWord, group_words
from app.infrastructure.ffmpeg.process import CancelCheck, CommandError, run_streaming
from app.infrastructure.ffmpeg.speech_chunks import (
    WINDOW,
    Chunk,
    level_filter,
    parse_levels,
    plan_chunks,
    to_source_time,
    whisper_graph,
)
from app.infrastructure.ffmpeg.whisper_words import (
    drop_repeats,
    merge_punctuation,
    parse_word_lines,
    tighten_start,
    without_hallucinations,
)
from app.infrastructure.ffmpeg.word_timing import (
    heard,
    later_starts_graph,
    offsets,
    retimed,
    stretched_chunks,
    with_times,
    words_between,
)

GROUP_CHUNKS = 40  # trechos (≤ 30 s cada) por chamada do FFmpeg
# 2: trechos cortados nos pontos baixos, tempos por palavra; 3: trechos de tempo duvidoso
_CACHE_VERSION = 3
SPANS_PER_CALL = 3  # trechos (≤ 28 escutas cada) por chamada ao acertar tempos
# segundos, no total, para acertar tempos: numa live inteira na timeline seriam uns 14 minutos.
# O que faltar fica como estava; gerar de novo continua daí (cada trecho fica em cache)
ALIGN_SECONDS = 240.0
_LEVELS_SHARE = 0.05  # parte da barra de progresso da medição de nível

_logger = logging.getLogger(__name__)


class FFmpegTranscriber:
    def __init__(
        self,
        ffmpeg: Path,
        model: Path,
        cache_dir: Path,
        *,
        language: str = "pt",
        group_chunks: int = GROUP_CHUNKS,
        streamer: Callable = run_streaming,
        align_seconds: float = ALIGN_SECONDS,
    ) -> None:
        self._align_seconds = align_seconds
        self._ffmpeg = ffmpeg
        self._model = model
        self._folder = cache_dir / "transcripts"
        self._language = language
        self._group = max(1, group_chunks)
        self._streamer = streamer
        self.use_gpu = True  # vira False depois da primeira falha na GPU

    def transcribe(
        self,
        source: MediaSource,
        on_progress: Callable[[float], None] = lambda fraction: None,
        check_cancelled: CancelCheck | None = None,
    ) -> Transcript:
        """Bloqueia: chamar em background. Levanta ``AnalysisError`` com mensagem pronta."""
        target = self._cache_file(source)
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
            return _from_json(json.loads(target.read_text(encoding="utf-8")))
        transcript = self._run(source, on_progress, check_cancelled)
        self._store(target, _to_json(transcript))
        return transcript

    def align(
        self,
        source: MediaSource,
        transcript: Transcript,
        ranges: Sequence[tuple[float, float]],
        on_progress: Callable[[float], None] = lambda fraction: None,
        check_cancelled: CancelCheck | None = None,
    ) -> Transcript:
        """Acerta as palavras dos trechos duvidosos que passam por ``ranges`` (segundos da
        gravação). Fica em cache por trecho. Se falhar, ou se for lento demais neste
        computador, devolve o que deu: legenda adiantada é melhor que nenhuma."""
        wanted = [
            span for span in transcript.doubtful
            if any(span[0] < end and span[1] > start for start, end in ranges)
        ]  # fmt: skip
        if not wanted:
            return transcript
        target = self._cache_file(source)
        target = target.with_name(f"{target.stem}-tempos.json")
        changed: dict[tuple[float, float], list[TranscriptWord]] = {}
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
            for start, end, words in json.loads(target.read_text(encoding="utf-8")):
                changed[(float(start), float(end))] = [
                    TranscriptWord(float(a), float(b), str(t)) for a, b, t in words
                ]
        missing = [span for span in wanted if span not in changed]
        before = len(changed)
        began = time.monotonic()
        done = 0
        with tempfile.TemporaryDirectory(prefix="aceclip-transcribe-") as name:
            while done < len(missing):
                # o primeiro sozinho: sem placa de vídeo, ele já pode esgotar o tempo
                spans = missing[done : done + (SPANS_PER_CALL if done else 1)]

                def report(fraction: float, done: int = done, size: int = len(spans)) -> None:
                    on_progress(min(1.0, (done + fraction * size) / len(missing)))

                try:
                    lines = self._later_starts(source, spans, Path(name) / "tempos.json",
                                               report, check_cancelled)  # fmt: skip
                except AnalysisError as error:
                    _logger.warning("Tempo das palavras não acertado: %s", error)
                    break
                for span, runs in zip(spans, heard(parse_word_lines(lines), spans), strict=True):
                    changed[span] = retimed(words_between(transcript, *span), runs)
                done += len(spans)
                if check_cancelled is not None:
                    check_cancelled()
                if time.monotonic() - began >= self._align_seconds and done < len(missing):
                    _logger.warning("Tempo das palavras: %d de %d trechos (tempo esgotado)",
                                    done, len(missing))  # fmt: skip
                    break
        if len(changed) > before:
            self._store(target, [[*span, [[w.start, w.end, w.text] for w in words]]
                                 for span, words in changed.items()])  # fmt: skip
        on_progress(1.0)
        return with_times(transcript, {s: changed[s] for s in wanted if s in changed})

    def _later_starts(self, source, spans, output, report, check_cancelled) -> list[str]:
        whisper = self._whisper_filter(model_argument(self._model), output, self.use_gpu)
        inputs: list[str] = []
        for start, end in spans:
            inputs += ["-ss", f"{start:.3f}", "-t", f"{end - start:.3f}", "-i", str(source.path)]
        mixed = [_mixed_input(source, number) for number in range(len(spans))]
        args = [str(self._ffmpeg), "-v", "error", "-nostdin", "-nostats", "-progress", "pipe:1",
                *inputs, "-filter_complex", later_starts_graph(mixed, spans, whisper), "-vn",
                "-f", "null", "-"]  # fmt: skip
        length = WINDOW * sum(len(offsets(end - start)) for start, end in spans)
        with contextlib.suppress(OSError):
            output.unlink()
        try:
            result = self._streamer(args, _progress(length, report), check_cancelled, 300.0,
                                    cwd=self._model.parent)  # fmt: skip
        except CommandError as error:
            raise AnalysisError(str(error)) from error
        if result.returncode != 0:
            raise AnalysisError(result.stderr[-500:])
        try:
            return output.read_text(encoding="utf-8", errors="replace").splitlines()
        except FileNotFoundError:
            return []

    def _cache_file(self, source: MediaSource) -> Path:
        if not source.info.audio:
            raise AnalysisError("A mídia não tem áudio para transcrever.")
        try:
            stat = source.path.stat()
            model_size = self._model.stat().st_size
        except OSError as error:
            raise AnalysisError(f"Arquivo não encontrado: {error.filename}") from error
        identity = "|".join(
            [str(_CACHE_VERSION), path_key(source.path), str(stat.st_size), str(stat.st_mtime_ns),
             self._model.name, str(model_size), self._language, str(self._group)]
        )  # fmt: skip
        return self._folder / f"{hashlib.sha256(identity.encode()).hexdigest()[:32]}.json"

    def _store(self, target: Path, data: object) -> None:
        try:
            self._folder.mkdir(parents=True, exist_ok=True)
            temporary = target.with_name(f".{target.stem}.{uuid.uuid4().hex}.tmp")
            temporary.write_text(json.dumps(data), encoding="utf-8")
            os.replace(temporary, target)
        except OSError as error:
            _logger.warning("Transcrição não guardada em cache: %s", error)

    def _run(self, source, on_progress, check_cancelled) -> Transcript:
        duration = float(source.info.duration)
        model = model_argument(self._model)
        words: list[TranscriptWord] = []
        doubtful: list[tuple[float, float]] = []
        with tempfile.TemporaryDirectory(prefix="aceclip-transcribe-") as name:
            folder = Path(name)
            levels = self._levels(source, duration, folder, on_progress, check_cancelled)
            chunks = plan_chunks(levels, duration)
            groups = [chunks[i : i + self._group] for i in range(0, len(chunks), self._group)]
            done = 0
            for number, group in enumerate(groups):

                def report(fraction: float, done: int = done, size: int = len(group)) -> None:
                    share = (done + fraction * size) / max(1, len(chunks))
                    on_progress(min(1.0, _LEVELS_SHARE + (1 - _LEVELS_SHARE) * share))

                output = folder / f"grupo{number}.json"
                lines = self._group_lines(source, group, model, output, report, check_cancelled)
                raw = parse_word_lines(lines)
                words += _words(raw, group)
                doubtful += stretched_chunks(raw, group)
                done += len(group)
                if check_cancelled is not None:
                    check_cancelled()
        on_progress(1.0)
        return Transcript(self._language, build_segments(words), tuple(doubtful))

    def _levels(self, source, duration, folder, on_progress, check_cancelled) -> list[float]:
        destination = folder / "niveis.txt"
        graph = _mixed_input(source) + level_filter(filter_value(str(destination)))
        args = [str(self._ffmpeg), "-v", "error", "-nostdin", "-nostats", "-progress", "pipe:1",
                "-i", str(source.path), "-filter_complex", graph, "-vn", "-f", "null",
                "-"]  # fmt: skip
        progress = _progress(duration, lambda fraction: on_progress(fraction * _LEVELS_SHARE))
        try:
            result = self._streamer(args, progress, check_cancelled, 120.0)
        except CommandError as error:
            raise AnalysisError(f"A transcrição falhou: {error}") from error
        if result.returncode != 0:
            _logger.error("Medição de nível falhou: %s", result.stderr[-2000:])
            raise AnalysisError("O FFmpeg não conseguiu ler o áudio deste arquivo.")
        try:
            return parse_levels(destination.read_text(encoding="utf-8", errors="replace"))
        except FileNotFoundError:
            return []

    def _group_lines(self, source, group, model, output, report, check_cancelled):
        length = WINDOW * len(group)
        for attempt_gpu in [True, False] if self.use_gpu else [False]:
            args = self._arguments(source, group, model, output, attempt_gpu)
            with contextlib.suppress(OSError):
                output.unlink()
            try:
                result = self._streamer(args, _progress(length, report), check_cancelled, 300.0,
                                        cwd=self._model.parent)  # fmt: skip
            except CommandError as error:
                raise AnalysisError(f"A transcrição falhou: {error}") from error
            if result.returncode == 0:
                if not attempt_gpu and self.use_gpu:  # a GPU falhou e o processador não
                    self.use_gpu = False
                    _logger.warning("Whisper sem GPU: seguindo pelo processador (lento)")
                try:
                    return output.read_text(encoding="utf-8", errors="replace").splitlines()
                except FileNotFoundError:
                    return []  # grupo sem fala
            _logger.error("Transcrição (GPU=%s) falhou: %s", attempt_gpu, result.stderr[-2000:])
        raise AnalysisError("O FFmpeg não conseguiu transcrever este arquivo.")

    def _arguments(self, source, group: list[Chunk], model, output, gpu: bool) -> list[str]:
        start, end = group[0].start, group[-1].end
        whisper = self._whisper_filter(model, output, gpu)
        graph = whisper_graph(_mixed_input(source), group, start, whisper)
        return [str(self._ffmpeg), "-v", "error", "-nostdin", "-nostats", "-progress", "pipe:1",
                "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}", "-i", str(source.path),
                "-filter_complex", graph, "-vn", "-f", "null", "-"]  # fmt: skip

    def _whisper_filter(self, model: str, output: Path, gpu: bool) -> str:
        return (
            f"whisper=model={filter_value(model)}:language={self._language}"
            f":use_gpu={int(gpu)}:queue={WINDOW}:max_len=1:format=json"
            f":destination={filter_value(str(output))}"
        )


def build_segments(words: list[TranscriptWord]) -> tuple[TranscriptSegment, ...]:
    """Palavras cruas → frases limpas (sem repetições nem frases inventadas)."""
    cleaned = drop_repeats(merge_punctuation(sorted(words, key=lambda w: w.start)))
    segments = []
    for segment in group_words(cleaned):  # pausas medidas nos tempos do modelo
        tight = tuple(tighten_start(w) for w in segment.words)
        segments.append(TranscriptSegment(tight[0].start, segment.end, segment.text, tight))
    return without_hallucinations(tuple(segments))


def _words(raw: list[tuple[int, int, str]], group: list[Chunk]) -> list[TranscriptWord]:
    result = []
    for start_ms, end_ms, text in raw:
        if not text.strip():
            continue
        found = to_source_time(start_ms / 1000, group)
        if found is None:
            continue  # no silêncio de enchimento
        index, start = found
        chunk = group[index]
        end = chunk.start + min(max(0.0, end_ms / 1000 - index * WINDOW), chunk.length)
        result.append(TranscriptWord(start, max(start, end), text.strip()))
    return result


def _mixed_input(source: MediaSource, number: int = 0) -> str:
    inputs = "".join(f"[{number}:{audio.index}]" for audio in source.info.audio)
    if len(source.info.audio) > 1:
        return f"{inputs}amix=inputs={len(source.info.audio)}:normalize=0,"
    return inputs


def _progress(length: float, report: Callable[[float], None]) -> Callable[[str], None]:
    def on_line(line: str) -> None:
        key, _, value = line.partition("=")
        if key == "out_time_us" and value.strip().isdigit() and length > 0:
            report(min(1.0, int(value) / 1e6 / length))

    return on_line


def filter_value(text: str) -> str:
    """Escapa um valor de opção dentro de ``-filter_complex`` (dois níveis do FFmpeg).

    Conferido com o FFmpeg real: espaços, vírgula, apóstrofo e ``C:`` passam inteiros.
    """
    value = text.replace("\\", "/")
    value = value.replace("'", "\\'").replace(":", "\\:")  # nível da opção
    value = value.replace("\\", "\\\\").replace("'", "\\'")  # nível do grafo
    for char in "[],;":
        value = value.replace(char, "\\" + char)
    return value


def model_argument(model: Path) -> str:
    """Nome do modelo, relativo à pasta dele (onde o FFmpeg roda).

    O whisper.cpp não abre caminhos com acento no Windows (testado); rodando na pasta do
    modelo, só o nome do arquivo precisa ser simples.
    """
    if not model.name.isascii():
        raise AnalysisError(
            f"O nome do arquivo do modelo de transcrição precisa ser sem acentos: {model.name}"
        )
    return model.name


def _to_json(transcript: Transcript) -> dict:
    return {
        "language": transcript.language,
        "segments": [
            [s.start, s.end, s.text, [[w.start, w.end, w.text] for w in s.words]]
            for s in transcript.segments
        ],
        "doubtful": [list(span) for span in transcript.doubtful],
    }


def _from_json(data: dict) -> Transcript:
    return Transcript(
        str(data["language"]),
        tuple(
            TranscriptSegment(
                float(a), float(b), str(t),
                tuple(TranscriptWord(float(x), float(y), str(w)) for x, y, w in words),
            )
            for a, b, t, words in data["segments"]
        ),
        tuple((float(a), float(b)) for a, b in data["doubtful"]),
    )  # fmt: skip
