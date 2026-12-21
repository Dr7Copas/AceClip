"""Mapa de trechos ruins de uma gravação, a partir de amostras de brilho e de variação.

Medido na Etapa 6.1 (``docs/AI_SYSTEM.md``): 2 amostras por segundo da imagem reduzida a
64×36 em cinza. Tela escura é confiável; "parado" acha menus e telas de carregamento, mas
também jogos com câmera fixa, por isso só baixa a preferência (a montagem decide).
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

FOOTAGE_VERSION = 1  # muda o cache quando as regras mudarem
STEP = 0.5  # segundos entre amostras
DARK_LEVEL = 12.0  # brilho médio (0–255) abaixo do qual a amostra é escura
DARK_RUN = 2  # amostras escuras seguidas (1 s) para virar trecho
DARK_PAD = 0.5  # folga antes e depois de um trecho escuro (a resolução das amostras)
STILL_LEVEL = 1.0  # variação média em relação à amostra anterior abaixo da qual é parado
STILL_RUN = 4  # amostras (2 s) com variação baixa seguidas

Range = tuple[float, float]  # segundos do arquivo


class FootageAnalysisError(Exception):
    """A leitura dos trechos falhou (mensagem pronta para o usuário)."""


@dataclass(frozen=True)
class FootageMap:
    """Trechos escuros (evitar sempre) e parados (evitar quando der), em segundos."""

    duration: float
    dark: tuple[Range, ...] = ()
    still: tuple[Range, ...] = ()

    def __post_init__(self) -> None:
        for ranges in (self.dark, self.still):
            if any(not 0 <= start < end for start, end in ranges):
                raise ValueError("trechos precisam ter início antes do fim")


def footage_map(samples: Sequence[tuple[float, float, float]], duration: float) -> FootageMap:
    """``samples``: (tempo em s, brilho médio, variação em relação à anterior), em ordem."""
    dark: list[Range] = []
    run: list[float] = []
    for time, level, _ in [*samples, (float("inf"), 255.0, 255.0)]:
        if level < DARK_LEVEL:
            run.append(time)
            continue
        if len(run) >= DARK_RUN:
            dark.append((max(0.0, run[0] - DARK_PAD), min(duration, run[-1] + STEP + DARK_PAD)))
        run = []
    still: list[Range] = []
    for index in range(len(samples) - STILL_RUN + 1):
        window = samples[index : index + STILL_RUN]
        if all(variation < STILL_LEVEL for _, _, variation in window[1:]):
            still.append((window[0][0], min(duration, window[-1][0] + STEP)))
    return FootageMap(duration, _merged(dark), _merged(still))


def _merged(ranges: Iterable[Range]) -> tuple[Range, ...]:
    out: list[list[float]] = []
    for start, end in sorted(ranges):
        if end <= start:
            continue
        if out and start <= out[-1][1]:
            out[-1][1] = max(out[-1][1], end)
        else:
            out.append([start, end])
    return tuple((a, b) for a, b in out)
