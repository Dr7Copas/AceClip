"""Montagem nas batidas (sem interface nem FFmpeg): onde cortar e que trecho entra em cada
corte.

A escolha dos trechos é uma regra fixa, sem olhar o conteúdo dos clipes: os clipes se
revezam (nunca o mesmo duas vezes seguidas, se houver outro) e os usos de cada clipe se
espalham por ele inteiro, do começo ao fim. ``seed`` muda o revezamento (variações, 5.7).
"""

import random
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from itertools import pairwise

from app.domain.frame_rate import FrameRate

MIN_SHOT_FRAMES = 12  # a 170 BPM uma batida dura ~0,35 s: cortes menores se juntam
EDGE = Fraction(3, 10)  # segundos ignorados no começo e no fim de cada clipe


class MontageError(Exception):
    """A montagem não dá para fazer; mensagem pronta para o usuário."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True)
class ClipRange:
    """Trecho de um arquivo que pode entrar na montagem (segundos do arquivo)."""

    media_id: str
    start: Fraction
    end: Fraction


@dataclass(frozen=True)
class Shot:
    """Um corte da montagem: ``frames`` quadros a partir de ``start`` na timeline, lendo o
    arquivo a partir de ``source_in`` segundos."""

    media_id: str
    source_in: Fraction
    start: int
    frames: int

    @property
    def end(self) -> int:
        return self.start + self.frames


def cut_points(
    start: int,
    end: int,
    beats: Sequence[int],
    beats_per_cut: int,
    min_frames: int = MIN_SHOT_FRAMES,
) -> tuple[int, ...]:
    """Bordas dos cortes, de ``start`` a ``end``: a primeira batida e depois uma a cada
    ``beats_per_cut``. Cortes mais curtos que ``min_frames`` se juntam ao anterior."""
    if beats_per_cut < 1:
        raise MontageError("Corte a cada uma batida ou mais.")
    inner = sorted({b for b in beats if start < b < end})
    bounds = [start]
    for beat in inner[::beats_per_cut]:
        if beat - bounds[-1] >= min_frames:
            bounds.append(beat)
    if len(bounds) > 1 and end - bounds[-1] < min_frames:
        bounds.pop()
    bounds.append(end)
    return tuple(bounds)


def _usable(clip: ClipRange) -> tuple[Fraction, Fraction]:
    """Sem as pontas do clipe, quando ele é longo o bastante para isso."""
    if clip.end - clip.start > 4 * EDGE:
        return clip.start + EDGE, clip.end - EDGE
    return clip.start, clip.end


def assign_shots(
    bounds: Sequence[int],
    pool: Sequence[ClipRange],
    frame_rate: FrameRate,
    seed: int = 0,
) -> tuple[tuple[Shot, ...], bool]:
    """Um trecho para cada corte. Devolve (cortes, se algum trecho se repete)."""
    if not pool:
        raise MontageError("Escolha ao menos um clipe de vídeo para a montagem.")
    order = list(pool)
    if seed:
        random.Random(seed).shuffle(order)
    spans = [_usable(clip) for clip in order]
    lengths = [end - start for start, end in spans]
    per_frame = frame_rate.frame_duration

    # 1) que clipe entra em cada corte: revezamento, pulando os curtos demais
    chosen: list[int] = []
    turn = 0
    for first, last in pairwise(bounds):
        needed = (last - first) * per_frame
        fits = [k for k in range(len(order)) if lengths[k] >= needed]
        if not fits:
            raise MontageError(
                f"Os clipes são mais curtos que um corte da música ({float(needed):.1f} s). "
                "Corte a cada menos batidas ou use clipes mais longos."
            )
        candidates = [(turn + step) % len(order) for step in range(len(order))]
        candidates = [k for k in candidates if k in fits]
        previous = order[chosen[-1]].media_id if chosen else None
        pick = next((k for k in candidates if order[k].media_id != previous), candidates[0])
        chosen.append(pick)
        turn = pick + 1

    # 2) onde, dentro do clipe: os usos se espalham pelo clipe inteiro; a ``seed`` desloca
    # cada trecho dentro do espaço dele e embaralha quem fica com qual trecho
    shuffler = random.Random(seed)
    uses: dict[int, list[int]] = {}
    for shot_number, k in enumerate(chosen):
        uses.setdefault(k, []).append(shot_number)
    shots: list[Shot | None] = [None] * len(chosen)
    repeated = False
    for k, numbers in uses.items():
        start, _ = spans[k]
        durations = [(bounds[n + 1] - bounds[n]) * per_frame for n in numbers]
        repeated = repeated or sum(durations) > lengths[k]
        slots = list(range(len(numbers)))
        phase = Fraction(1, 2)
        if seed:
            shuffler.shuffle(slots)
            phase = Fraction(shuffler.randrange(1, 20), 20)
        for slot, n, duration in zip(slots, numbers, durations, strict=True):
            centre = start + (slot + phase) * lengths[k] / len(numbers)
            source_in = min(max(centre - duration / 2, start), start + lengths[k] - duration)
            shots[n] = Shot(order[k].media_id, source_in, bounds[n], bounds[n + 1] - bounds[n])
    return tuple(shot for shot in shots if shot is not None), repeated
