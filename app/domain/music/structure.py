"""Volume por batida e sugestões ainda não conferidas: drops e início do compasso."""

import math
from collections.abc import Sequence

DROP_MIN_RISE_DB = 4.0
DROP_LOOK_BACK = 8  # batidas
DROP_LOOK_AHEAD = 4
DROP_MIN_GAP = 16  # batidas entre dois drops
DROP_SETTLE_DB = 0.5
BEATS_PER_BAR = 4


def _segment_db(values: Sequence[float], a: int, b: int) -> float:
    power = [10 ** (x / 10) for x in values[a:b]] or [1e-12]
    return 10 * math.log10(sum(power) / len(power) + 1e-12)


def beat_loudness(full: Sequence[float], beats: Sequence[int], frames: int) -> list[float]:
    """Volume médio (dB) de cada batida até a próxima (a última vai até o fim)."""
    edges = [*beats, frames]
    return [_segment_db(full, edges[k], edges[k + 1]) for k in range(len(beats))]


def drop_suggestions(loudness: Sequence[float]) -> list[tuple[int, float]]:
    """Índices de batidas onde o volume sobe muito (4 batidas depois contra a mediana das
    8 antes), com a subida em dB, da mais forte para a mais fraca."""
    rise_at: dict[int, float] = {}
    for k in range(DROP_LOOK_BACK, len(loudness) - DROP_LOOK_AHEAD - 1):
        before = sorted(loudness[k - DROP_LOOK_BACK : k])[DROP_LOOK_BACK // 2]
        after = sorted(loudness[k : k + DROP_LOOK_AHEAD])[1]
        rise_at[k] = after - before
    ranked = sorted(rise_at.items(), key=lambda item: (-item[1], item[0]))
    picked: list[tuple[int, float]] = []
    for k, rise in ranked:
        if rise < DROP_MIN_RISE_DB:
            break
        k = _entrance(rise_at, loudness, k)
        if all(abs(k - other) > DROP_MIN_GAP for other, _ in picked):
            picked.append((k, rise))
    return picked


def _entrance(rise_at: dict[int, float], loudness: Sequence[float], k: int) -> int:
    """A subida fica quase igual por algumas batidas em volta da entrada: dentro desse trecho,
    a entrada é a batida com o maior salto de volume em relação à anterior."""
    floor = rise_at[k] - DROP_SETTLE_DB
    first = last = k
    while rise_at.get(first - 1, float("-inf")) >= floor:
        first -= 1
    while rise_at.get(last + 1, float("-inf")) >= floor:
        last += 1
    return max(range(first, last + 1), key=lambda i: (loudness[i] - loudness[i - 1], -i))


def downbeat_phase(drops: Sequence[tuple[int, float]]) -> int | None:
    """Drops caem no começo do compasso: a posição do mais forte (0–3), ou None sem drop."""
    return drops[0][0] % BEATS_PER_BAR if drops else None
