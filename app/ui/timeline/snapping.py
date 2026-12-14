"""Encaixe magnético dos gestos da timeline (sem Qt).

É só uma ajuda do mouse: escolhe um quadro próximo "redondo" antes de montar o comando.
As regras continuam no domínio.
"""

from collections.abc import Iterable

from app.domain.timeline import Timeline

SNAP_PIXELS = 8  # distância em que a borda "gruda", igual em qualquer zoom


def snap_candidates(
    timeline: Timeline, excluded_ids: set[str], playhead: int, extra: Iterable[int] = ()
) -> set[int]:
    """Início, cursor, ``extra`` (marcadores) e bordas dos clipes que não se arrastam."""
    points = {0, playhead, *extra}
    for clip in timeline.clips():
        if clip.clip_id not in excluded_ids:
            points.update((clip.start, clip.end))
    return points


def snap(frame: int, candidates: Iterable[int], threshold: int) -> int | None:
    """O candidato mais próximo dentro de ``threshold`` quadros (empate: o menor)."""
    near = [point for point in candidates if abs(point - frame) <= threshold]
    return min(near, key=lambda point: (abs(point - frame), point), default=None)


def snap_move(
    start: int, duration: int, candidates: Iterable[int], threshold: int
) -> tuple[int, int | None]:
    """Ao mover, vale a borda (início ou fim) que estiver mais perto de um ponto.

    Devolve (novo início, ponto de encaixe ou None).
    """
    points = set(candidates)
    options = []
    by_start = snap(start, points, threshold)
    if by_start is not None:
        options.append((abs(by_start - start), 0, by_start, by_start))
    by_end = snap(start + duration, points, threshold)
    if by_end is not None and by_end >= duration:
        options.append((abs(by_end - start - duration), 1, by_end - duration, by_end))
    if not options:
        return start, None
    _, _, new_start, point = min(options)
    return new_start, point
