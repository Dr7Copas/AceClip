"""Segundo player do preview: toca o áudio extra (ex.: música embaixo do vídeo).

Segue o mesmo relógio do controlador, nunca a posição do player de vídeo. Só é reposicionado
quando o próprio trecho muda (cortes do vídeo não mexem nele) ou quando se afasta do relógio
de forma sustentada: a posição do Qt anda em degraus de ~26 ms e oscila ±35 ms (medido na
Etapa 5.3), então vale a mediana das últimas leituras. Falha ou arquivo ausente só deixam
este som de fora: a imagem não é coberta por aviso.
"""

import logging
from collections import deque
from collections.abc import Callable
from fractions import Fraction
from pathlib import Path

from app.application.use_cases import PreviewSource
from app.domain.frame_rate import FrameRate
from app.ui.preview.player import PreviewPlayer

DRIFT_LIMIT_MS = 80
DRIFT_SAMPLES = 5
CORRECTION_COOLDOWN_MS = 3000

_logger = logging.getLogger(__name__)


def segment(source: PreviewSource) -> tuple:
    return (source.media.path, source.clip_start, source.source_in, source.audio_track,
            source.speed, source.ramp)  # fmt: skip


class AudioLane:
    def __init__(
        self,
        player: PreviewPlayer,
        is_missing: Callable[[str], bool],
        now_ms: Callable[[], int],
    ) -> None:
        self._player = player
        self._is_missing = is_missing
        self._now_ms = now_ms
        self._loaded: Path | None = None
        self._failed: Path | None = None
        self._segment: tuple | None = None
        self._level: float | None = None
        self._rate = 1.0
        self._drift: deque[int] = deque(maxlen=DRIFT_SAMPLES)
        self._corrected_ms = 0
        self._unsettled = False
        self.seeks = 0  # reposicionamentos tocando (diagnóstico e testes)
        player.set_error_handler(self._on_error)

    def update(
        self,
        source: PreviewSource | None,
        frame: int,
        frame_rate: FrameRate,
        *,
        playing: bool,
        correct_only: bool,
        extra_ms: float = 0.0,
    ) -> bool:
        """``extra_ms``: quanto o relógio já passou do início do quadro (tempo de tela).
        Devolve se há som para tocar neste quadro."""
        usable = (
            source is not None
            and source.media.path != self._failed
            and not self._is_missing(source.media.media_id)
        )
        if not usable:
            self._segment = None
            if self._loaded is not None:
                self._player.pause()
            return False
        rate = source.speed_at(frame, frame_rate)
        seconds = source.seconds_at(frame, frame_rate) + Fraction(extra_ms) / 1000 * Fraction(rate)
        target = int(seconds * 1000)
        new_file = source.media.path != self._loaded
        if new_file:
            self._player.load(source.media.path)
            self._loaded = source.media.path
        changed = new_file or segment(source) != self._segment
        if changed:
            self._segment = segment(source)
            self._player.set_audio_track(source.audio_track)
            self._drift.clear()
        if changed or rate != self._rate:  # numa rampa o ritmo muda no meio, sem reposicionar
            self._rate = rate
            self._player.set_rate(rate)
        level = min(1.0, source.gain_at(frame, frame_rate))
        if level != self._level:
            self._level = level
            self._player.set_volume(level)
        if not playing:
            self._player.seek(target)
            self._player.pause()
            return True
        if changed or not correct_only:
            self._seek_and_play(target)
            return True
        if not self._player.is_ready():
            return True
        self._drift.append(self._player.position() - target)
        if len(self._drift) < DRIFT_SAMPLES:
            return True
        median = sorted(self._drift)[DRIFT_SAMPLES // 2]
        limit = DRIFT_LIMIT_MS * max(1.0, rate)
        # Se o arquivo ainda abria no último reposicionamento, a posição antiga foi aplicada
        # atrasada: a primeira correção não espera o intervalo.
        waited = self._unsettled or self._now_ms() - self._corrected_ms > CORRECTION_COOLDOWN_MS
        if abs(median) > limit and waited:
            self._seek_and_play(target)
        elif self._unsettled:
            self._unsettled = False
        return True

    def pause(self) -> None:
        if self._loaded is not None:
            self._player.pause()

    def clear(self) -> None:
        if self._loaded is not None:
            self._player.unload()
        self._loaded = self._failed = self._segment = self._level = None
        self._drift.clear()

    def _seek_and_play(self, target: int) -> None:
        self._unsettled = not self._player.is_ready()
        self._player.seek(target)
        self._player.play()
        self._corrected_ms = self._now_ms()
        self._drift.clear()
        self.seeks += 1

    def _on_error(self, detail: str) -> None:
        _logger.warning("O preview não tocou o áudio extra %s: %s", self._loaded, detail)
        self._failed = self._loaded
        self._segment = None
