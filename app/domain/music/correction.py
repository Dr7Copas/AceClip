"""Correção das batidas de uma música, feita pelo usuário (vai para o projeto).

A análise erra de jeitos conhecidos (Etapa 5.1): andamento lido pela metade ou em dobro, e
batidas meio tempo fora quando a introdução só tem contratempos. A correção cobre os dois:
deslocar as batidas e, se preciso, trocar o andamento por uma grade fixa.

Sem andamento fixo, o deslocamento vale sobre as batidas detectadas (que dependem da versão
da análise). Com andamento fixo, a grade guarda uma âncora absoluta: não depende do cache.
"""

import math
import uuid
from dataclasses import dataclass, replace
from fractions import Fraction
from itertools import pairwise
from statistics import linear_regression, median

from app.domain.errors import DomainValidationError
from app.domain.music.music_map import MusicMap

MAX_OFFSET_MS = 10_000
MIN_BPM_MILLI = 30_000  # 30 BPM
MAX_BPM_MILLI = 300_000  # 300 BPM
_FEW_BEATS = 8
_NEAR = 0.2  # parte do período: mais longe que isso da grade, a batida não entra na conta


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


@dataclass(frozen=True)
class BeatCorrection:
    media_id: str
    offset_ms: int = 0  # soma a todas as batidas (tempo do arquivo)
    bpm_milli: int | None = None  # andamento fixo em milésimos de BPM; None = o detectado
    anchor_ms: int = 0  # com andamento fixo: uma batida da grade, antes do deslocamento

    def __post_init__(self) -> None:
        try:
            object.__setattr__(self, "media_id", str(uuid.UUID(self.media_id)))
        except (AttributeError, TypeError, ValueError) as error:
            raise DomainValidationError(
                f"Correção de batidas sem mídia: {self.media_id!r}"
            ) from error
        if not _is_int(self.offset_ms) or abs(self.offset_ms) > MAX_OFFSET_MS:
            raise DomainValidationError(
                f"Deslocamento das batidas precisa ficar entre ±{MAX_OFFSET_MS} ms"
            )
        if self.bpm_milli is None:
            if self.anchor_ms != 0:
                raise DomainValidationError("Âncora de batidas só existe com andamento fixo")
            return
        if not _is_int(self.bpm_milli) or not MIN_BPM_MILLI <= self.bpm_milli <= MAX_BPM_MILLI:
            raise DomainValidationError(
                f"Andamento precisa ficar entre {MIN_BPM_MILLI // 1000} e "
                f"{MAX_BPM_MILLI // 1000} BPM"
            )
        if not _is_int(self.anchor_ms) or self.anchor_ms < 0:
            raise DomainValidationError("Âncora de batidas inválida")

    @property
    def neutral(self) -> bool:
        """Não muda nada: não precisa ficar no projeto."""
        return self.offset_ms == 0 and self.bpm_milli is None

    @property
    def period_ms(self) -> Fraction | None:
        return None if self.bpm_milli is None else Fraction(60_000_000, self.bpm_milli)


def corrected_beats(
    correction: BeatCorrection | None,
    music: MusicMap | None,
    duration_ms: int,
    every: int = 1,
    first: int = 1,
) -> tuple[int, ...]:
    """Batidas (ms do arquivo) depois da correção, dentro de [0, duração): uma a cada
    ``every``, contando da ``first``. A escolha vem antes do deslocamento: um ajuste fino que
    tira a primeira batida do arquivo não muda quais das outras valem."""
    offset = correction.offset_ms if correction is not None else 0
    period = correction.period_ms if correction is not None else None
    if period is not None:
        start = correction.anchor_ms + (math.ceil(-correction.anchor_ms / period) + first - 1) * (
            period
        )
        step = period * every
        moment = start + offset
        moment += math.ceil(-moment / step) * step  # a primeira em 0 ou depois
        beats = []
        while moment < duration_ms:
            beats.append(math.floor(moment + Fraction(1, 2)))
            moment += step
        return tuple(b for b in beats if b < duration_ms)
    if music is None:
        return ()
    chosen = music.beats_ms[first - 1 :: every]
    return tuple(b + offset for b in chosen if 0 <= b + offset < duration_ms)


def steady_grid(music: MusicMap) -> tuple[float, float] | None:
    """``(período, primeira batida)`` em ms da grade que melhor acompanha as batidas ouvidas.

    O BPM da análise é uma estimativa arredondada: 0,1 BPM a mais já sai 0,15 s do lugar em
    3 minutos. Uma introdução meia batida fora não entra na conta."""
    beats = music.beats_ms
    if len(beats) < _FEW_BEATS:
        return (60_000 / music.bpm, float(beats[0])) if beats and music.bpm else None
    typical = median(b - a for a, b in pairwise(beats))
    numbers = [0]
    for a, b in pairwise(beats):
        numbers.append(numbers[-1] + max(1, round((b - a) / typical)))
    half = len(beats) // 2
    period = median(
        (beats[i + half] - beats[i]) / (numbers[i + half] - numbers[i])
        for i in range(len(beats) - half)
    )
    start = median(b - period * n for b, n in zip(beats, numbers, strict=True))
    near = [
        (n, b)
        for b, n in zip(beats, numbers, strict=True)
        if abs(b - start - period * n) <= _NEAR * period
    ]
    if len(near) >= _FEW_BEATS:
        period, start = linear_regression([n for n, _ in near], [b for _, b in near])
    return period, start - math.floor(start / period) * period


def current_bpm(correction: BeatCorrection | None, music: MusicMap | None) -> float | None:
    if correction is not None and correction.bpm_milli is not None:
        return correction.bpm_milli / 1000
    grid = steady_grid(music) if music is not None else None
    return 60_000 / grid[0] if grid is not None else None


def _base(correction: BeatCorrection | None, media_id: str) -> BeatCorrection:
    return correction if correction is not None else BeatCorrection(media_id)


def shifted(correction: BeatCorrection | None, media_id: str, offset_ms: int) -> BeatCorrection:
    """Mesmo andamento, novo deslocamento (limitado a ±10 s)."""
    offset = max(-MAX_OFFSET_MS, min(MAX_OFFSET_MS, offset_ms))
    return replace(_base(correction, media_id), offset_ms=offset)


def half_beat(
    correction: BeatCorrection | None, media_id: str, music: MusicMap | None
) -> BeatCorrection:
    """Desloca meia batida (batidas no contratempo). Duas vezes volta ao começo."""
    bpm = current_bpm(correction, music)
    if bpm is None:
        raise DomainValidationError("Sem andamento para deslocar meia batida")
    base = _base(correction, media_id)
    period = 60_000 / bpm
    offset = base.offset_ms + period / 2
    if offset > period * 0.75:
        offset -= period
    return shifted(base, media_id, round(offset))


def with_tempo(
    correction: BeatCorrection | None, media_id: str, music: MusicMap | None, bpm_milli: int
) -> BeatCorrection:
    """Grade fixa no andamento dado, ancorada nas batidas detectadas (ou na já fixa)."""
    base = _base(correction, media_id)
    if base.bpm_milli is not None:
        anchor = base.anchor_ms
    else:
        grid = steady_grid(music) if music is not None else None
        anchor = round(grid[1]) if grid is not None else 0
    bpm = max(MIN_BPM_MILLI, min(MAX_BPM_MILLI, bpm_milli))
    return replace(base, bpm_milli=bpm, anchor_ms=anchor)


def can_scale(correction: BeatCorrection | None, music: MusicMap | None, factor: Fraction) -> bool:
    bpm = current_bpm(correction, music)
    return bpm is not None and MIN_BPM_MILLI <= round(bpm * 1000 * factor) <= MAX_BPM_MILLI


def scaled_tempo(
    correction: BeatCorrection | None, media_id: str, music: MusicMap | None, factor: Fraction
) -> BeatCorrection:
    """Andamento ×2 ou ÷2 (a análise pode ler o dobro ou a metade). Fora do limite, a grade
    não teria mais a ver com a música: é recusado."""
    if not can_scale(correction, music, factor):
        raise DomainValidationError("Este andamento não pode ser dobrado ou dividido")
    bpm = current_bpm(correction, music)
    return with_tempo(correction, media_id, music, round(bpm * 1000 * factor))


def detected_tempo(correction: BeatCorrection | None, media_id: str) -> BeatCorrection:
    """Volta às batidas detectadas, mantendo o deslocamento."""
    return replace(_base(correction, media_id), bpm_milli=None, anchor_ms=0)


def sorted_corrections(corrections: tuple[BeatCorrection, ...]) -> tuple[BeatCorrection, ...]:
    if any(not isinstance(c, BeatCorrection) for c in corrections):
        raise DomainValidationError("Correções de batidas inválidas")
    ids = [c.media_id for c in corrections]
    if len(set(ids)) != len(ids):
        raise DomainValidationError("Duas correções de batidas para a mesma mídia")
    return tuple(sorted((c for c in corrections if not c.neutral), key=lambda c: c.media_id))
