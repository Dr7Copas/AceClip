"""Mapa da música: andamento e batidas, no tempo do próprio arquivo."""

from collections.abc import Callable
from dataclasses import dataclass

from app.domain.music.beats import track_beats
from app.domain.music.levels import BandLevels, frame_seconds
from app.domain.music.onset import onset_envelope
from app.domain.music.tempo import best_period, bpm_of, local_periods

ANALYSIS_VERSION = 2  # muda quando o resultado muda (invalida o cache)


@dataclass(frozen=True, slots=True)
class MusicMap:
    """Tempos em milissegundos do arquivo (cortes e velocidade da timeline se aplicam no uso)."""

    duration_ms: int
    bpm: float
    beats_ms: tuple[int, ...]

    def __post_init__(self) -> None:
        if list(self.beats_ms) != sorted(self.beats_ms):
            raise ValueError("batidas fora de ordem")


def _ms(frame: float) -> int:
    return round(frame * frame_seconds() * 1000)


def analyze_levels(
    levels: BandLevels, check_cancelled: Callable[[], None] = lambda: None
) -> MusicMap:
    """Roda a análise inteira sobre o volume já medido (Python puro)."""
    envelope = onset_envelope(levels)
    frames = len(envelope)
    if not any(envelope):  # vazio ou silêncio: não há o que marcar
        return MusicMap(_ms(frames), 0.0, ())
    check_cancelled()
    period = best_period(envelope)
    periods, _centers = local_periods(envelope, period, check_cancelled)
    beats = track_beats(envelope, periods, check_cancelled)
    return MusicMap(_ms(frames), round(bpm_of(period), 1), tuple(_ms(b) for b in beats))
