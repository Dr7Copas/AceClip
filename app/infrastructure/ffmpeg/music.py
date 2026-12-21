"""Mede numa passada do FFmpeg o volume por faixa de frequência e monta o mapa da música.

O FFmpeg converte a primeira faixa de áudio para mono 22 050 Hz em quadros de 256 amostras
e mede o volume (``astats``) nos graves, médios, agudos e na faixa inteira; o resto é Python
puro (``app.domain.music``). Parâmetros e medição: ``docs/AI_SYSTEM.md`` (Etapa 5.1).
Resultado em cache por versão da análise, caminho, tamanho, data e faixa de áudio.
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

from app.domain.media import MediaSource
from app.domain.music import (
    ANALYSIS_VERSION,
    HOP,
    SAMPLE_RATE,
    BandLevels,
    MusicAnalysisError,
    MusicMap,
    analyze_levels,
    clamp_db,
)
from app.domain.preferences import path_key
from app.infrastructure.ffmpeg.process import CancelCheck, CommandError, run_streaming

FILTERS = {
    "low": "lowpass=f=150",
    "mid": "bandpass=f=800:width_type=o:w=2",
    "high": "highpass=f=3000",
    "full": "anull",
}
FFMPEG_SHARE = 0.75  # parte da barra de progresso para a leitura pelo FFmpeg
MAX_SECONDS = 60 * 60  # 1 h de áudio: ~47 s (medido na 5.2)
_KEY = "lavfi.astats.1.RMS_level="

_logger = logging.getLogger(__name__)


class FFmpegMusicAnalyzer:
    def __init__(self, ffmpeg: Path, cache_dir: Path, streamer: Callable = run_streaming) -> None:
        self._ffmpeg = ffmpeg
        self._folder = cache_dir / "music"
        self._streamer = streamer

    def analyze(
        self,
        source: MediaSource,
        on_progress: Callable[[float], None] = lambda fraction: None,
        check_cancelled: CancelCheck | None = None,
    ) -> MusicMap:
        """Bloqueia: chamar em background. Levanta ``MusicAnalysisError`` com mensagem pronta."""
        if not source.info.audio:
            raise MusicAnalysisError("A mídia não tem áudio para analisar.")
        if float(source.info.duration) > MAX_SECONDS:
            raise MusicAnalysisError(
                f"A análise de música aceita até {MAX_SECONDS // 60} minutos de áudio."
            )
        try:
            target = self._target(source)
        except OSError as error:
            raise MusicAnalysisError(f"Arquivo não encontrado: {source.path}") from error
        stream = source.info.audio[0].index
        music = self._read(target)
        if music is not None:
            return music
        cancel = check_cancelled or (lambda: None)
        levels = self._measure(source, stream, on_progress, cancel)
        music = analyze_levels(
            levels,
            lambda fraction: on_progress(FFMPEG_SHARE + (1 - FFMPEG_SHARE) * fraction),
            cancel,
        )
        try:
            self._folder.mkdir(parents=True, exist_ok=True)
            temporary = target.with_name(f".{target.stem}.{uuid.uuid4().hex}.tmp")
            temporary.write_text(json.dumps(to_json(music)), encoding="utf-8")
            os.replace(temporary, target)
        except OSError as error:  # sem cache, mas com resultado
            _logger.warning("Análise musical não guardada em cache: %s", error)
        return music

    def cached(self, source: MediaSource) -> MusicMap | None:
        """Só o que já está em cache (rápido: nunca roda o FFmpeg). None sem mapa guardado."""
        if not source.info.audio:
            return None
        try:
            return self._read(self._target(source))
        except OSError:
            return None

    def _target(self, source: MediaSource) -> Path:
        stat = source.path.stat()
        identity = "|".join(
            str(part)
            for part in (
                ANALYSIS_VERSION,
                path_key(source.path),
                stat.st_size,
                stat.st_mtime_ns,
                source.info.audio[0].index,
            )
        )
        return self._folder / f"{hashlib.sha256(identity.encode()).hexdigest()[:32]}.json"

    @staticmethod
    def _read(target: Path) -> MusicMap | None:
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
            return from_json(json.loads(target.read_text(encoding="utf-8")))
        return None

    def _measure(self, source, stream: int, on_progress, cancel) -> BandLevels:
        duration = float(source.info.duration)
        with tempfile.TemporaryDirectory(prefix="aceclip-music-") as folder:
            work = Path(folder)
            (work / "grafo.txt").write_text(build_graph(stream), encoding="utf-8")
            args = [str(self._ffmpeg), "-v", "error", "-nostdin", "-nostats",
                    "-progress", "pipe:1", "-i", str(source.path),
                    "-/filter_complex", "grafo.txt"]  # fmt: skip
            for name in FILTERS:
                args += ["-map", f"[{name}]", "-f", "null", "-"]

            def on_line(line: str) -> None:
                key, _, value = line.partition("=")
                if key == "out_time_us" and value.strip().isdigit() and duration > 0:
                    on_progress(FFMPEG_SHARE * min(1.0, int(value) / 1e6 / duration))

            try:
                result = self._streamer(args, on_line, cancel, cwd=work)
            except CommandError as error:
                raise MusicAnalysisError(f"A análise da música falhou: {error}") from error
            if result.returncode != 0:
                _logger.error("Análise musical falhou: %s", result.stderr[-2000:])
                raise MusicAnalysisError("O FFmpeg não conseguiu analisar este áudio.")
            return BandLevels(**{name: read_levels(work / f"{name}.txt") for name in FILTERS})


def build_graph(stream: int) -> str:
    split = "".join(f"[i{name}]" for name in FILTERS)
    parts = [
        f"[0:{stream}]aformat=sample_rates={SAMPLE_RATE}:channel_layouts=mono,"
        f"asetnsamples=n={HOP}:p=0,asplit={len(FILTERS)}{split}"
    ]
    for name, band in FILTERS.items():
        parts.append(
            f"[i{name}]{band},astats=metadata=1:reset=1:measure_perchannel=RMS_level:"
            f"measure_overall=none,ametadata=mode=print:file={name}.txt[{name}]"
        )
    return ";\n".join(parts)


def read_levels(path: Path) -> tuple[float, ...]:
    """dB de cada quadro, na ordem; ``-inf``/``nan`` e valores abaixo do piso viram o piso."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ()
    values = []
    for line in text.splitlines():
        if line.startswith(_KEY):
            raw = line[len(_KEY) :].strip()
            try:
                values.append(clamp_db(float(raw)))
            except ValueError:
                values.append(clamp_db(float("nan")))
    return tuple(values)


def to_json(music: MusicMap) -> dict:
    return {
        "duration_ms": music.duration_ms,
        "bpm": music.bpm,
        "beats_ms": list(music.beats_ms),
        "beat_loudness_db": list(music.beat_loudness_db),
        "tempo_curve": [list(point) for point in music.tempo_curve],
        "suggested_downbeat_phase": music.suggested_downbeat_phase,
        "suggested_drops_ms": list(music.suggested_drops_ms),
    }


def from_json(data: dict) -> MusicMap:
    phase = data["suggested_downbeat_phase"]
    return MusicMap(
        duration_ms=int(data["duration_ms"]),
        bpm=float(data["bpm"]),
        beats_ms=tuple(int(v) for v in data["beats_ms"]),
        beat_loudness_db=tuple(float(v) for v in data["beat_loudness_db"]),
        tempo_curve=tuple((int(a), float(b)) for a, b in data["tempo_curve"]),
        suggested_downbeat_phase=None if phase is None else int(phase),
        suggested_drops_ms=tuple(int(v) for v in data["suggested_drops_ms"]),
    )
