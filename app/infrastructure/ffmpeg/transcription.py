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
import uuid
from collections.abc import Callable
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

GROUP_CHUNKS = 40  # trechos (≤ 30 s cada) por chamada do FFmpeg
_CACHE_VERSION = 2  # 2: trechos cortados nos pontos baixos, tempos por palavra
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
    ) -> None:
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
        target = self._folder / f"{hashlib.sha256(identity.encode()).hexdigest()[:32]}.json"
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
            return _from_json(json.loads(target.read_text(encoding="utf-8")))
        transcript = self._run(source, on_progress, check_cancelled)
        try:
            self._folder.mkdir(parents=True, exist_ok=True)
            temporary = target.with_name(f".{target.stem}.{uuid.uuid4().hex}.tmp")
            temporary.write_text(json.dumps(_to_json(transcript)), encoding="utf-8")
            os.replace(temporary, target)
        except OSError as error:
            _logger.warning("Transcrição não guardada em cache: %s", error)
        return transcript

    def _run(self, source, on_progress, check_cancelled) -> Transcript:
        duration = float(source.info.duration)
        model = model_argument(self._model)
        words: list[TranscriptWord] = []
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
                words += _words(parse_word_lines(lines), group)
                done += len(group)
                if check_cancelled is not None:
                    check_cancelled()
        on_progress(1.0)
        return Transcript(self._language, build_segments(words))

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
        whisper = (
            f"whisper=model={filter_value(model)}:language={self._language}"
            f":use_gpu={int(gpu)}:queue={WINDOW}:max_len=1:format=json"
            f":destination={filter_value(str(output))}"
        )
        graph = whisper_graph(_mixed_input(source), group, start, whisper)
        return [str(self._ffmpeg), "-v", "error", "-nostdin", "-nostats", "-progress", "pipe:1",
                "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}", "-i", str(source.path),
                "-filter_complex", graph, "-vn", "-f", "null", "-"]  # fmt: skip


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


def _mixed_input(source: MediaSource) -> str:
    inputs = "".join(f"[0:{audio.index}]" for audio in source.info.audio)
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
    )  # fmt: skip
