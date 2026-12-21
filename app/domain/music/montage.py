"""Montagem nas batidas (sem interface nem FFmpeg): onde cortar e que trecho entra em cada
corte.

A escolha dos trechos é uma regra fixa, sem olhar o conteúdo dos clipes: os clipes se
revezam (nunca o mesmo duas vezes seguidas, se houver outro) e os usos de cada clipe se
espalham por ele inteiro, do começo ao fim. ``seed`` muda o revezamento (variações, 5.7).
Trechos a evitar (6.2) saem do clipe: os usos se espalham pelo que sobra, e cada trecho
cabe inteiro num pedaço bom, sem atravessar um trecho evitado.
"""

import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from itertools import pairwise

from app.domain.frame_rate import FrameRate

MIN_SHOT_FRAMES = 12  # a 170 BPM uma batida dura ~0,35 s: cortes menores se juntam
EDGE = Fraction(3, 10)  # segundos ignorados no começo e no fim de cada clipe

Span = tuple[Fraction, Fraction]  # segundos do arquivo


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


def good_pieces(clip: ClipRange, avoid: Sequence[Span] = ()) -> tuple[Span, ...]:
    """Pedaços do clipe (sem as pontas) fora dos trechos evitados, em ordem."""
    pieces = [_usable(clip)]
    for bad_start, bad_end in sorted(avoid):
        cut: list[Span] = []
        for start, end in pieces:
            if bad_end <= start or bad_start >= end:
                cut.append((start, end))
                continue
            if bad_start > start:
                cut.append((start, bad_start))
            if bad_end < end:
                cut.append((bad_end, end))
        pieces = cut
    return tuple(pieces)


def _place(pieces: Sequence[Span], at: Fraction, duration: Fraction) -> Fraction:
    """Início do trecho de ``duration`` centrado em ``at`` (tempo aproveitável, os pedaços
    emendados), dentro de um pedaço só: o que contém o centro ou o mais perto que caiba."""
    passed = Fraction(0)
    centre, home = pieces[0][0], 0
    for index, (start, end) in enumerate(pieces):
        if at <= passed + (end - start) or index == len(pieces) - 1:
            centre, home = start + min(at - passed, end - start), index
            break
        passed += end - start
    fitting = [i for i, (start, end) in enumerate(pieces) if end - start >= duration]
    if home not in fitting:
        home = min(
            fitting, key=lambda i: min(abs(pieces[i][0] - centre), abs(pieces[i][1] - centre))
        )
    start, end = pieces[home]
    return min(max(centre - duration / 2, start), end - duration)


def assign_shots(
    bounds: Sequence[int],
    pool: Sequence[ClipRange],
    frame_rate: FrameRate,
    seed: int = 0,
    avoid: Mapping[str, Sequence[Span]] | None = None,
) -> tuple[tuple[Shot, ...], bool]:
    """Um trecho para cada corte. Devolve (cortes, se algum trecho se repete).
    ``avoid``: por mídia, trechos (segundos do arquivo) que não podem entrar."""
    if not pool:
        raise MontageError("Escolha ao menos um clipe de vídeo para a montagem.")
    order = list(pool)
    if seed:
        random.Random(seed).shuffle(order)
    avoid = avoid or {}
    pieces = [good_pieces(clip, avoid.get(clip.media_id, ())) for clip in order]
    lengths = [sum((end - start for start, end in p), Fraction(0)) for p in pieces]
    longest = [max((end - start for start, end in p), default=Fraction(0)) for p in pieces]
    per_frame = frame_rate.frame_duration

    # 1) que clipe entra em cada corte: revezamento, pulando os curtos demais
    chosen: list[int] = []
    turn = 0
    for first, last in pairwise(bounds):
        needed = (last - first) * per_frame
        fits = [k for k in range(len(order)) if longest[k] >= needed]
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
        durations = [(bounds[n + 1] - bounds[n]) * per_frame for n in numbers]
        repeated = repeated or sum(durations) > lengths[k]
        slots = list(range(len(numbers)))
        phase = Fraction(1, 2)
        if seed:
            shuffler.shuffle(slots)
            phase = Fraction(shuffler.randrange(1, 20), 20)
        for slot, n, duration in zip(slots, numbers, durations, strict=True):
            at = (slot + phase) * lengths[k] / len(numbers)
            source_in = _place(pieces[k], at, duration)
            shots[n] = Shot(order[k].media_id, source_in, bounds[n], bounds[n + 1] - bounds[n])
    return tuple(shot for shot in shots if shot is not None), repeated
