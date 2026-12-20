"""Mede numa passada do FFmpeg os sinais usados para sugerir destaques.

- Áudio (todas as faixas): volume momentâneo EBU R128 a cada 100 ms; com uma faixa só,
  também os silêncios. Com jogo e microfone separados, vale o maior volume dos dois.
- Vídeo: força das trocas de cena (``scdet``) em 320 px, lendo só os quadros-chave quando
  vêm a cada ~5 s ou menos (rápido: ~80 s para 100 min); senão, 2 quadros por segundo.

Os ``metadata=print`` gravam arquivos de texto numa pasta temporária (o FFmpeg roda com
ela como pasta de trabalho, então os nomes não precisam de escape). Resultado em cache por
caminho, tamanho e data atuais do arquivo.
"""

import contextlib
import hashlib
import json
import logging
import os
import re
import tempfile
import uuid
from collections.abc import Callable
from pathlib import Path

from app.domain.highlights import AnalysisError, MediaSignals
from app.domain.highlights.signals import SILENCE_FLOOR_LUFS
from app.domain.media import MediaSource
from app.domain.preferences import path_key
from app.infrastructure.ffmpeg.process import (
    CancelCheck,
    CommandError,
    CommandRunner,
    run_command,
    run_streaming,
)

LOUDNESS_STEP = 0.1
MAX_KEYFRAME_GAP = 5.0  # segundos; acima disso, amostra a 2 quadros por segundo
SILENCE_THRESHOLD = "-45dB"
SILENCE_MIN_SECONDS = 1.5
_CACHE_VERSION = 1
_PTS = re.compile(r"pts_time:(-?[\d.]+)")

_logger = logging.getLogger(__name__)


class FFmpegMediaAnalyzer:
    def __init__(
        self,
        ffmpeg: Path,
        ffprobe: Path,
        cache_dir: Path,
        runner: CommandRunner = run_command,
        streamer: Callable = run_streaming,
    ) -> None:
        self._ffmpeg = ffmpeg
        self._ffprobe = ffprobe
        self._folder = cache_dir / "analysis"
        self._runner = runner
        self._streamer = streamer

    def analyze(
        self,
        source: MediaSource,
        on_progress: Callable[[float], None] = lambda fraction: None,
        check_cancelled: CancelCheck | None = None,
    ) -> MediaSignals:
        """Bloqueia: chamar em background. Levanta ``AnalysisError`` com mensagem pronta."""
        if not source.info.audio:
            raise AnalysisError("A mídia não tem áudio para analisar.")
        try:
            stat = source.path.stat()
        except OSError as error:
            raise AnalysisError(f"Arquivo não encontrado: {source.path}") from error
        identity = "|".join(
            [str(_CACHE_VERSION), path_key(source.path), str(stat.st_size), str(stat.st_mtime_ns)]
        )
        target = self._folder / f"{hashlib.sha256(identity.encode()).hexdigest()[:32]}.json"
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
            return _from_json(json.loads(target.read_text(encoding="utf-8")))
        signals = self._measure(source, on_progress, check_cancelled)
        try:
            self._folder.mkdir(parents=True, exist_ok=True)
            temporary = target.with_name(f".{target.stem}.{uuid.uuid4().hex}.tmp")
            temporary.write_text(json.dumps(_to_json(signals)), encoding="utf-8")
            os.replace(temporary, target)
        except OSError as error:  # sem cache, mas com resultado
            _logger.warning("Análise não guardada em cache: %s", error)
        return signals

    def _measure(self, source, on_progress, check_cancelled) -> MediaSignals:
        duration = float(source.info.duration)
        video = source.info.video
        keyframes_only = video is not None and self._keyframe_gap(source, check_cancelled) <= (
            MAX_KEYFRAME_GAP
        )
        audio = source.info.audio
        with tempfile.TemporaryDirectory(prefix="aceclip-analysis-") as folder:
            work = Path(folder)
            (work / "grafo.txt").write_text(
                build_graph(
                    video.index if video else None, [a.index for a in audio], keyframes_only
                ),
                encoding="utf-8",
            )
            args = [str(self._ffmpeg), "-v", "error", "-nostdin", "-nostats",
                    "-progress", "pipe:1"]  # fmt: skip
            if keyframes_only:
                args += ["-skip_frame", "nokey"]
            args += ["-i", str(source.path), "-/filter_complex", "grafo.txt"]
            for label in (["v"] if video else []) + [f"a{i}" for i in range(len(audio))]:
                args += ["-map", f"[{label}]"]
            args += ["-f", "null", "-"]

            def on_line(line: str) -> None:
                key, _, value = line.partition("=")
                if key == "out_time_us" and value.strip().isdigit() and duration > 0:
                    on_progress(min(1.0, int(value) / 1e6 / duration))

            try:
                result = self._streamer(args, on_line, check_cancelled, cwd=work)
            except CommandError as error:
                raise AnalysisError(f"A análise falhou: {error}") from error
            if result.returncode != 0:
                _logger.error("Análise falhou: %s", result.stderr[-2000:])
                raise AnalysisError("O FFmpeg não conseguiu analisar este arquivo.")
            loudness = _combine(
                [_read(work / f"volume{i}.txt", "lavfi.r128.M") for i in range(len(audio))],
                duration,
            )
            silences = (
                _silences(
                    _read(work / "silencio_inicio.txt", "lavfi.silence_start"),
                    _read(work / "silencio_fim.txt", "lavfi.silence_end"),
                    duration,
                )
                if len(audio) == 1
                else ()
            )
            cuts = (
                tuple(
                    (t, round(v, 1))
                    for t, v in _read(work / "cenas.txt", "lavfi.scd.score")
                    if v > 0
                )
                if video
                else ()
            )
        return MediaSignals(duration, LOUDNESS_STEP, loudness, cuts, silences)

    def _keyframe_gap(self, source: MediaSource, check_cancelled) -> float:
        """Intervalo médio entre quadros-chave no primeiro minuto (rápido: não decodifica)."""
        args = [str(self._ffprobe), "-v", "error", "-read_intervals", "%+60",
                "-select_streams", str(source.info.video.index), "-skip_frame", "nokey",
                "-show_entries", "frame=pts_time", "-of", "csv=p=0", str(source.path)]  # fmt: skip
        try:
            result = self._runner(args, 60.0, check_cancelled)
        except CommandError:
            return float("inf")
        times = sorted(float(t) for t in result.stdout.split() if _is_number(t))
        if len(times) < 3:
            return float("inf")
        return (times[-1] - times[0]) / (len(times) - 1)


def build_graph(video_index: int | None, audio_indexes: list[int], keyframes_only: bool) -> str:
    parts = []
    if video_index is not None:
        sampling = "" if keyframes_only else "fps=2,"
        parts.append(
            f"[0:{video_index}]{sampling}scale=320:-2,scdet,"
            "metadata=print:key=lavfi.scd.score:file=cenas.txt[v]"
        )
    for number, index in enumerate(audio_indexes):
        chain = (
            f"[0:{index}]ebur128=metadata=1,"
            f"ametadata=print:key=lavfi.r128.M:file=volume{number}.txt"
        )
        if len(audio_indexes) == 1:
            chain += (
                f",silencedetect=n={SILENCE_THRESHOLD}:d={SILENCE_MIN_SECONDS},"
                "ametadata=print:key=lavfi.silence_start:file=silencio_inicio.txt,"
                "ametadata=print:key=lavfi.silence_end:file=silencio_fim.txt"
            )
        parts.append(chain + f"[a{number}]")
    return ";\n".join(parts)


def _read(path: Path, key: str) -> list[tuple[float, float]]:
    """Pares (instante, valor) do ``metadata=print``: linha de quadro, depois ``chave=valor``."""
    pairs: list[tuple[float, float]] = []
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return pairs
    time = None
    for line in text.splitlines():
        match = _PTS.search(line)
        if match:
            time = float(match.group(1))
        elif time is not None and line.startswith(key + "="):
            raw = line.partition("=")[2].strip()
            value = float(raw) if _is_number(raw) else SILENCE_FLOOR_LUFS
            pairs.append((time, value))
    return pairs


def _combine(series: list[list[tuple[float, float]]], duration: float) -> tuple[float, ...]:
    count = max(0, round(duration / LOUDNESS_STEP))
    values = [SILENCE_FLOOR_LUFS] * count
    for pairs in series:
        for time, value in pairs:
            index = int(time / LOUDNESS_STEP + 1e-6)
            if 0 <= index < count:
                values[index] = max(values[index], round(max(value, SILENCE_FLOOR_LUFS), 1))
    return tuple(values)


def _silences(starts, ends, duration: float) -> tuple[tuple[float, float], ...]:
    begin = sorted(max(0.0, value) for _, value in starts)
    finish = sorted(value for _, value in ends)
    result = []
    for start in begin:
        end = next((e for e in finish if e >= start), duration)  # silêncio até o fim
        result.append((round(start, 2), round(min(end, duration), 2)))
    return tuple(result)


def _is_number(text: str) -> bool:
    try:
        float(text)
    except ValueError:
        return False
    return text.lower() not in ("inf", "-inf", "nan")


def _to_json(signals: MediaSignals) -> dict:
    return {
        "duration": signals.duration,
        "loudness_step": signals.loudness_step,
        "loudness": list(signals.loudness),
        "scene_cuts": [list(c) for c in signals.scene_cuts],
        "silences": [list(s) for s in signals.silences],
    }


def _from_json(data: dict) -> MediaSignals:
    return MediaSignals(
        float(data["duration"]),
        float(data["loudness_step"]),
        tuple(float(v) for v in data["loudness"]),
        tuple((float(t), float(v)) for t, v in data["scene_cuts"]),
        tuple((float(a), float(b)) for a, b in data["silences"]),
    )
