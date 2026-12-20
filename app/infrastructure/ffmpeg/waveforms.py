"""Picos de áudio para desenhar formas de onda (uma vez por faixa, em cache).

O FFmpeg mistura a faixa em mono, retifica (valor absoluto) na taxa original e só então
reamostra para ``PEAKS_PER_SECOND * SAMPLES_PER_PEAK`` amostras de 16 bits por segundo:
retificar antes preserva o envelope de sons agudos, que o filtro da reamostragem
apagaria. Daqui sai um byte por intervalo, em decibéis (0 = abaixo de -48 dB,
255 = máximo); o nível é aproximado (média do sinal retificado, ~4 dB abaixo do pico).
Uma hora de áudio vira ~360 kB e leva ~5 s na primeira vez.
Chave do cache: caminho, tamanho e data atuais do arquivo e a faixa.
"""

import contextlib
import hashlib
import logging
import math
import os
import sys
import tempfile
import uuid
from array import array
from pathlib import Path

from app.domain.media import MediaSource, ThumbnailError
from app.domain.preferences import path_key
from app.infrastructure.ffmpeg.process import (
    CancelCheck,
    CommandError,
    CommandRunner,
    run_command,
)

PEAKS_PER_SECOND = 100
SAMPLES_PER_PEAK = 20
WAVEFORM_TIMEOUT_SECONDS = 600.0  # gravações de horas
_CACHE_VERSION = 3
DB_RANGE = 48  # o que fica abaixo de -48 dB aparece como silêncio

_logger = logging.getLogger(__name__)


class FFmpegWaveforms:
    def __init__(
        self,
        ffmpeg: Path,
        cache_dir: Path,
        runner: CommandRunner = run_command,
        timeout: float = WAVEFORM_TIMEOUT_SECONDS,
    ) -> None:
        self._ffmpeg = ffmpeg
        self._folder = cache_dir / "waveforms"
        self._runner = runner
        self._timeout = timeout

    def peaks(
        self, source: MediaSource, stream_index: int, check_cancelled: CancelCheck | None = None
    ) -> bytes | None:
        """``PEAKS_PER_SECOND`` bytes por segundo da origem; None se o arquivo sumiu.

        Levanta ``ThumbnailError`` se o FFmpeg falhar. Bloqueia: chamar em background."""
        try:
            stat = source.path.stat()
        except OSError:
            return None
        identity = "|".join(
            [str(_CACHE_VERSION), path_key(source.path), str(stat.st_size),
             str(stat.st_mtime_ns), str(stream_index)]
        )  # fmt: skip
        target = self._folder / f"{hashlib.sha256(identity.encode()).hexdigest()[:32]}.peaks"
        with contextlib.suppress(OSError):
            return target.read_bytes()
        try:
            self._folder.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix="aceclip-wave-") as work:
                raw = Path(work) / "audio.s16"
                args = [
                    str(self._ffmpeg), "-v", "error", "-nostdin", "-y",
                    "-protocol_whitelist", "file", "-i", str(source.path),
                    "-map", f"0:{stream_index}", "-vn",
                    "-af", "aformat=channel_layouts=mono,aeval=abs(val(0)),"
                    f"aresample={PEAKS_PER_SECOND * SAMPLES_PER_PEAK}",
                    "-f", "s16le", "-acodec", "pcm_s16le", str(raw),
                ]  # fmt: skip
                result = self._runner(args, self._timeout, check_cancelled)
                if result.returncode != 0 or not raw.is_file():
                    _logger.warning("Forma de onda falhou: %s", result.stderr.strip()[-300:])
                    raise ThumbnailError("Não foi possível ler o áudio para a forma de onda.")
                data = _reduce(raw.read_bytes())
            temporary = target.with_name(f".{target.stem}.{uuid.uuid4().hex}.tmp")
            temporary.write_bytes(data)
            os.replace(temporary, target)
        except (CommandError, OSError) as error:
            raise ThumbnailError(str(error)) from error
        return data


def _reduce(raw: bytes) -> bytes:
    """Um byte por intervalo: o maior nível em decibéis, de -``DB_RANGE`` (0) a 0 dB (255).

    Em escala linear, voz e jogo (bem abaixo do máximo) ficariam quase invisíveis."""
    samples = array("h")
    samples.frombytes(raw[: len(raw) - len(raw) % 2])
    if sys.byteorder == "big":
        samples.byteswap()
    peaks = bytearray()
    for start in range(0, len(samples), SAMPLES_PER_PEAK):
        chunk = samples[start : start + SAMPLES_PER_PEAK]
        # abs: o filtro da reamostragem pode oscilar um pouco abaixo de zero
        level = max(max(chunk), -min(chunk)) / 32768
        db = 20 * math.log10(level) if level > 0 else -DB_RANGE
        peaks.append(max(0, min(255, round(255 * (1 + db / DB_RANGE)))))
    return bytes(peaks)
