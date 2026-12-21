"""Correção das batidas de uma música, feita pelo usuário (vai para o projeto, formato v6).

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

from app.domain.errors import DomainValidationError
from app.domain.music.music_map import MusicMap

MAX_OFFSET_MS = 10_000
MIN_BPM_MILLI = 30_000  # 30 BPM
MAX_BPM_MILLI = 300_000  # 300 BPM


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
    correction: BeatCorrection | None, music: MusicMap | None, duration_ms: int
) -> tuple[int, ...]:
    """Batidas (ms do arquivo) depois da correção, dentro de [0, duração)."""
    offset = correction.offset_ms if correction is not None else 0
    period = correction.period_ms if correction is not None else None
    if period is not None:
        first = correction.anchor_ms + offset
        k = math.ceil(-first / period)  # primeira batida em 0 ou depois
        beats = []
        while (moment := first + k * period) < duration_ms:
            beats.append(math.floor(moment + Fraction(1, 2)))
            k += 1
        return tuple(b for b in beats if 0 <= b < duration_ms)
    if music is None:
        return ()
    return tuple(b + offset for b in music.beats_ms if 0 <= b + offset < duration_ms)


def current_bpm(correction: BeatCorrection | None, music: MusicMap | None) -> float | None:
    if correction is not None and correction.bpm_milli is not None:
        return correction.bpm_milli / 1000
    return music.bpm if music is not None and music.beats_ms else None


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
    """Grade fixa no andamento dado, ancorada na primeira batida detectada (ou na já fixa)."""
    base = _base(correction, media_id)
    if base.bpm_milli is not None:
        anchor = base.anchor_ms
    else:
        anchor = music.beats_ms[0] if music is not None and music.beats_ms else 0
    bpm = max(MIN_BPM_MILLI, min(MAX_BPM_MILLI, bpm_milli))
    return replace(base, bpm_milli=bpm, anchor_ms=anchor)


def scaled_tempo(
    correction: BeatCorrection | None, media_id: str, music: MusicMap | None, factor: Fraction
) -> BeatCorrection:
    """Andamento ×2 ou ÷2 (a análise pode ler o dobro ou a metade)."""
    bpm = current_bpm(correction, music)
    if bpm is None:
        raise DomainValidationError("Sem andamento para mudar")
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
