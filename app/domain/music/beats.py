"""Batidas por programação dinâmica (Ellis, 2007) com o período de cada quadro."""

import math
from collections.abc import Callable, Sequence

TIGHTNESS = 100.0
CANCEL_EVERY = 4096


def track_beats(
    envelope: Sequence[float],
    periods: Sequence[float],
    check_cancelled: Callable[[], None] = lambda: None,
    tightness: float = TIGHTNESS,
) -> list[int]:
    """Quadros das batidas. Cada quadro soma o próprio ataque à melhor batida anterior entre
    p/2 e 2p quadros antes (penalidade ``tightness × ln(distância/p)²``), se ela for positiva;
    o caminho volta da maior pontuação do último período."""
    n = len(envelope)
    if n == 0:
        return []
    score = [0.0] * n
    back = [-1] * n
    for t in range(n):
        if t % CANCEL_EVERY == 0:
            check_cancelled()
        p = periods[t]
        lo, hi = max(1, round(p / 2)), round(2 * p)
        best, arg = 0.0, -1
        for d in range(lo, min(hi, t) + 1):
            s = score[t - d] - tightness * math.log(d / p) ** 2
            if arg < 0 or s > best:
                best, arg = s, t - d
        linked = arg >= 0 and best > 0
        score[t] = envelope[t] + (best if linked else 0.0)
        back[t] = arg if linked else -1
    tail = range(max(0, n - int(periods[-1])), n)
    t = max(tail, key=lambda i: score[i])
    out: list[int] = []
    while t >= 0:
        out.append(t)
        t = back[t]
    return out[::-1]
