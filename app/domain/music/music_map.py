"""Mapa da música: andamento, batidas e volume por batida, no tempo do próprio arquivo."""

from collections.abc import Callable
from dataclasses import dataclass

from app.domain.music.beats import track_beats
from app.domain.music.levels import BandLevels, frame_seconds
from app.domain.music.onset import onset_envelope
from app.domain.music.structure import (
    beat_loudness,
    downbeat_phase,
    drop_suggestions,
)
from app.domain.music.tempo import best_period, bpm_of, local_periods

ANALYSIS_VERSION = 1  # muda quando o resultado muda (invalida o cache)


@dataclass(frozen=True, slots=True)
class MusicMap:
    """Tempos em milissegundos do arquivo (cortes e velocidade da timeline se aplicam no uso).

    ``suggested_downbeat_phase`` e ``suggested_drops_ms`` não foram conferidos com músicas
    reais (Etapa 5.1): só servem como sugestão."""

    duration_ms: int
    bpm: float
    beats_ms: tuple[int, ...]
    beat_loudness_db: tuple[float, ...]  # um por batida, até a próxima
    tempo_curve: tuple[tuple[int, float], ...]  # (ms, BPM) no centro de cada janela de 8 s
    suggested_downbeat_phase: int | None = None
    suggested_drops_ms: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        if list(self.beats_ms) != sorted(self.beats_ms):
            raise ValueError("batidas fora de ordem")
        if len(self.beat_loudness_db) != len(self.beats_ms):
            raise ValueError("um volume por batida")


def _ms(frame: float) -> int:
    return round(frame * frame_seconds() * 1000)


def analyze_levels(
    levels: BandLevels,
    on_progress: Callable[[float], None] = lambda fraction: None,
    check_cancelled: Callable[[], None] = lambda: None,
) -> MusicMap:
    """Roda a análise inteira sobre o volume já medido (Python puro)."""
    envelope = onset_envelope(levels)
    frames = len(envelope)
    if frames == 0:
        return MusicMap(0, 0.0, (), (), ())
    check_cancelled()
    period = best_period(envelope)
    on_progress(0.1)
    periods, centers = local_periods(envelope, period, check_cancelled)
    on_progress(0.5)
    beats = track_beats(envelope, periods, check_cancelled)
    on_progress(0.9)
    loudness = beat_loudness(levels.full, beats, frames)
    drops = drop_suggestions(loudness)
    on_progress(1.0)
    return MusicMap(
        duration_ms=_ms(frames),
        bpm=round(bpm_of(period), 1),
        beats_ms=tuple(_ms(b) for b in beats),
        beat_loudness_db=tuple(round(v, 2) for v in loudness),
        tempo_curve=tuple((_ms(c), round(bpm_of(p), 1)) for c, p in centers),
        suggested_downbeat_phase=downbeat_phase(drops),
        suggested_drops_ms=tuple(sorted(_ms(beats[k]) for k, _ in drops)),
    )
