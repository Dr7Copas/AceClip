"""Sinal de ataque: onde o som sobe de repente (Etapa 5.1, ``AI_SYSTEM.md``)."""

import math

from app.domain.music.levels import BANDS, BandLevels, frame_seconds

BAND_WEIGHTS = {"low": 2.0, "mid": 1.0, "high": 1.0}  # graves pesam mais: evita ler o chimbal
BASELINE_SECONDS = 1.0


def onset_envelope(levels: BandLevels) -> list[float]:
    """Subidas de volume (dB) somadas por faixa, menos a média de 1 s centrada em cada
    quadro (sem ficar negativo), divididas pela raiz da média dos quadrados."""
    n = levels.frames
    raw = [0.0] * n
    for name in BANDS:
        values, weight = levels.band(name), BAND_WEIGHTS[name]
        for i in range(1, n):
            rise = values[i] - values[i - 1]
            if rise > 0:
                raw[i] += weight * rise
    if n == 0:
        return []
    window = int(BASELINE_SECONDS / frame_seconds())
    prefix = [0.0]
    for value in raw:
        prefix.append(prefix[-1] + value)
    out = [0.0] * n
    for i in range(n):
        a, b = max(0, i - window // 2), min(n, i + window // 2)
        out[i] = max(0.0, raw[i] - (prefix[b] - prefix[a]) / (b - a))
    scale = math.sqrt(sum(x * x for x in out) / n) or 1.0
    return [x / scale for x in out]
