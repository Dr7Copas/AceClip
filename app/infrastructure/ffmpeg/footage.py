"""Lê a imagem de uma gravação em amostras (2 por segundo, 64×36 em cinza) e monta o mapa
dos trechos ruins (``app.domain.footage``). Parâmetros e medição: ``docs/AI_SYSTEM.md``
(Etapa 6.1). Resultado em cache por versão, caminho, tamanho, data e faixa de vídeo.

``-skip_frame noref`` pula quadros que nenhum outro usa de referência: na live medida,
metade do tempo, com os mesmos trechos marcados.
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

from app.domain.footage import FOOTAGE_VERSION, STEP, FootageAnalysisError, FootageMap, footage_map
from app.domain.media import MediaSource
from app.domain.preferences import path_key
from app.infrastructure.ffmpeg.process import CancelCheck, CommandError, run_streaming

SAMPLES_FILE = "amostras.txt"
_LEVEL, _VARIATION = "lavfi.signalstats.YAVG=", "lavfi.signalstats.YDIF="

_logger = logging.getLogger(__name__)


class FFmpegFootageAnalyzer:
    def __init__(self, ffmpeg: Path, cache_dir: Path, streamer: Callable = run_streaming) -> None:
        self._ffmpeg = ffmpeg
        self._folder = cache_dir / "footage"
        self._streamer = streamer

    def analyze(
        self,
        source: MediaSource,
        on_progress: Callable[[float], None] = lambda fraction: None,
        check_cancelled: CancelCheck | None = None,
    ) -> FootageMap:
        """Bloqueia: chamar em background. Levanta ``FootageAnalysisError`` com mensagem
        pronta."""
        if source.info.video is None:
            raise FootageAnalysisError("A mídia não tem vídeo para analisar.")
        try:
            target = self._target(source)
        except OSError as error:
            raise FootageAnalysisError(f"Arquivo não encontrado: {source.path}") from error
        found = self._read(target)
        if found is not None:
            return found
        samples = self._measure(source, on_progress, check_cancelled or (lambda: None))
        found = footage_map(samples, float(source.info.duration))
        try:
            self._folder.mkdir(parents=True, exist_ok=True)
            temporary = target.with_name(f".{target.stem}.{uuid.uuid4().hex}.tmp")
            temporary.write_text(json.dumps(to_json(found)), encoding="utf-8")
            os.replace(temporary, target)
        except OSError as error:  # sem cache, mas com resultado
            _logger.warning("Trechos da gravação não guardados em cache: %s", error)
        return found

    def cached(self, source: MediaSource) -> FootageMap | None:
        """Só o que já está em cache (nunca roda o FFmpeg). None sem mapa guardado."""
        if source.info.video is None:
            return None
        try:
            return self._read(self._target(source))
        except OSError:
            return None

    def _target(self, source: MediaSource) -> Path:
        stat = source.path.stat()
        assert source.info.video is not None
        identity = "|".join(
            str(part)
            for part in (
                FOOTAGE_VERSION,
                path_key(source.path),
                stat.st_size,
                stat.st_mtime_ns,
                source.info.video.index,
            )
        )
        return self._folder / f"{hashlib.sha256(identity.encode()).hexdigest()[:32]}.json"

    @staticmethod
    def _read(target: Path) -> FootageMap | None:
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
            return from_json(json.loads(target.read_text(encoding="utf-8")))
        return None

    def _measure(self, source: MediaSource, on_progress, cancel) -> list:
        assert source.info.video is not None
        duration = float(source.info.duration)
        with tempfile.TemporaryDirectory(prefix="aceclip-footage-") as folder:
            work = Path(folder)
            # o arquivo de saída do filtro é relativo: "C:" quebraria o grafo no Windows
            graph = build_graph(source.info.video.index)
            (work / "grafo.txt").write_text(graph, encoding="utf-8")
            args = [str(self._ffmpeg), "-v", "error", "-nostdin", "-nostats",
                    "-progress", "pipe:1", "-skip_frame", "noref", "-i", str(source.path),
                    "-/filter_complex", "grafo.txt",
                    "-map", "[out]", "-f", "null", "-"]  # fmt: skip

            def on_line(line: str) -> None:
                key, _, value = line.partition("=")
                if key == "out_time_us" and value.strip().isdigit() and duration > 0:
                    on_progress(min(1.0, int(value) / 1e6 / duration))

            try:
                result = self._streamer(args, on_line, cancel, cwd=work)
            except CommandError as error:
                raise FootageAnalysisError(f"A leitura da gravação falhou: {error}") from error
            if result.returncode != 0:
                _logger.error("Leitura dos trechos falhou: %s", result.stderr[-2000:])
                raise FootageAnalysisError("O FFmpeg não conseguiu ler a imagem deste arquivo.")
            return read_samples(work / SAMPLES_FILE)


def build_graph(stream: int) -> str:
    rate = round(1 / STEP)
    return (
        f"[0:{stream}]fps={rate},scale=64:36:flags=area,format=gray,signalstats,"
        f"metadata=mode=print:file={SAMPLES_FILE}[out]"
    )


def read_samples(path: Path) -> list[tuple[float, float, float]]:
    """(tempo, brilho, variação) de cada amostra, na ordem; amostras incompletas saem."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    samples: list[tuple[float, float, float]] = []
    time = level = None
    for line in text.splitlines():
        if "pts_time:" in line:
            with contextlib.suppress(ValueError, IndexError):
                time = float(line.split("pts_time:")[1].split()[0])
            level = None
        elif line.startswith(_LEVEL):
            with contextlib.suppress(ValueError):
                level = float(line[len(_LEVEL) :])
        elif line.startswith(_VARIATION) and time is not None and level is not None:
            with contextlib.suppress(ValueError):
                samples.append((time, level, float(line[len(_VARIATION) :])))
            time = level = None
    return samples


def to_json(found: FootageMap) -> dict:
    return {
        "duration": found.duration,
        "dark": [list(r) for r in found.dark],
        "still": [list(r) for r in found.still],
    }


def from_json(data: dict) -> FootageMap:
    return FootageMap(
        duration=float(data["duration"]),
        dark=tuple((float(a), float(b)) for a, b in data["dark"]),
        still=tuple((float(a), float(b)) for a, b in data["still"]),
    )
