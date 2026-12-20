"""Transcreve a fala com o filtro ``whisper`` do FFmpeg (whisper.cpp), em blocos de 10 min.

Medido na Etapa 4.1: numa chamada única, o contexto passado de um trecho ao outro degrada a
transcrição de horas de gravação; blocos independentes não. Cada bloco é uma chamada (≈4 s
para carregar o modelo). Tenta a GPU e, se falhar, refaz pelo processador (bem mais lento).
O FFmpeg roda na pasta do modelo: o whisper.cpp não abre caminhos com acento no Windows.

O modelo não acompanha o app até a Etapa 4.6 (gestão de modelos). O cache em
``cache/transcripts`` guarda o texto das conversas da gravação.
"""

import contextlib
import hashlib
import json
import logging
import math
import os
import re
import tempfile
import uuid
from collections.abc import Callable
from pathlib import Path

from app.domain.highlights import AnalysisError
from app.domain.media import MediaSource
from app.domain.preferences import path_key
from app.domain.speech import Transcript, TranscriptSegment
from app.infrastructure.ffmpeg.process import CancelCheck, CommandError, run_streaming

BLOCK_SECONDS = 600
_CACHE_VERSION = 1
_LINE = re.compile(r'^\{"start":(\d+),"end":(\d+),"text":"(.*)","language":"[^"]*"\}\s*$')
# Frases que o Whisper inventa em música, ruído ou silêncio (medido nas lives de teste).
_HALLUCINATIONS = re.compile(
    r"^(e a[ií]|obrigad[oa]|tchau(,? tchau)*|m[uú]sica|legendas? pela comunidade.*|"
    r"inscreva-se.*|\W*)[\W]*$",
    re.IGNORECASE,
)

_logger = logging.getLogger(__name__)


class FFmpegTranscriber:
    def __init__(
        self,
        ffmpeg: Path,
        model: Path,
        cache_dir: Path,
        *,
        language: str = "pt",
        block_seconds: int = BLOCK_SECONDS,
        streamer: Callable = run_streaming,
    ) -> None:
        self._ffmpeg = ffmpeg
        self._model = model
        self._folder = cache_dir / "transcripts"
        self._language = language
        self._block = block_seconds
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
             self._model.name, str(model_size), self._language, str(self._block)]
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
        blocks = max(1, math.ceil(duration / self._block))
        model = model_argument(self._model)
        segments: list[TranscriptSegment] = []
        with tempfile.TemporaryDirectory(prefix="aceclip-transcribe-") as folder:
            for number in range(blocks):
                start = number * self._block
                length = min(self._block, duration - start)

                def report(fraction: float, number: int = number) -> None:
                    on_progress(min(1.0, (number + fraction) / blocks))

                output = Path(folder) / f"bloco{number}.json"
                lines = self._block_lines(source, start, length, model, output, report,
                                          check_cancelled)  # fmt: skip
                segments += parse_lines(lines, start, duration)
                if check_cancelled is not None:
                    check_cancelled()
        on_progress(1.0)
        return Transcript(self._language, tuple(sorted(segments, key=lambda s: s.start)))

    def _block_lines(self, source, start, length, model, output, report, check_cancelled):
        for attempt_gpu in [True, False] if self.use_gpu else [False]:
            args = self._arguments(source, start, length, model, output, attempt_gpu)

            def on_line(line: str) -> None:
                key, _, value = line.partition("=")
                if key == "out_time_us" and value.strip().isdigit() and length > 0:
                    report(min(1.0, int(value) / 1e6 / length))

            with contextlib.suppress(OSError):
                output.unlink()
            try:
                result = self._streamer(args, on_line, check_cancelled, 300.0,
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
                    return []  # bloco sem fala
            _logger.error("Transcrição (GPU=%s) falhou: %s", attempt_gpu, result.stderr[-2000:])
        raise AnalysisError("O FFmpeg não conseguiu transcrever este arquivo.")

    def _arguments(self, source, start, length, model, output, gpu: bool) -> list[str]:
        inputs = "".join(f"[0:{audio.index}]" for audio in source.info.audio)
        mix = (
            f"amix=inputs={len(source.info.audio)}:normalize=0,"
            if len(source.info.audio) > 1
            else ""
        )
        whisper = (
            f"whisper=model={filter_value(model)}:language={self._language}"
            f":use_gpu={int(gpu)}:format=json:destination={filter_value(str(output))}"
        )
        graph = f"{inputs}{mix}aresample=16000,{whisper}"
        return [str(self._ffmpeg), "-v", "error", "-nostdin", "-nostats", "-progress", "pipe:1",
                "-ss", f"{start:.3f}", "-t", f"{length:.3f}", "-i", str(source.path),
                "-filter_complex", graph, "-vn", "-f", "null", "-"]  # fmt: skip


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


def parse_lines(lines: list[str], offset: float, duration: float) -> list[TranscriptSegment]:
    """Uma linha JSON por trecho. O Whisper não escapa aspas no texto: há recuperação."""
    result = []
    for line in lines:
        if not line.strip():
            continue
        try:
            data = json.loads(line)
            start, end, text = int(data["start"]), int(data["end"]), str(data["text"])
        except (ValueError, KeyError, TypeError):
            match = _LINE.match(line)
            if match is None:
                _logger.warning("Linha da transcrição ignorada: %.200s", line)
                continue
            start, end, text = int(match[1]), int(match[2]), match[3].replace('\\"', '"')
        text = text.strip()
        if not text or _HALLUCINATIONS.match(text):
            continue
        begin = min(duration, offset + start / 1000)
        result.append(
            TranscriptSegment(begin, min(duration, max(begin, offset + end / 1000)), text)
        )
    return result


def _to_json(transcript: Transcript) -> dict:
    return {
        "language": transcript.language,
        "segments": [[s.start, s.end, s.text] for s in transcript.segments],
    }


def _from_json(data: dict) -> Transcript:
    return Transcript(
        str(data["language"]),
        tuple(TranscriptSegment(float(a), float(b), str(t)) for a, b, t in data["segments"]),
    )
