"""Ocupação do cache do app, pelos dois grupos de custo de refazer (Etapa 7.3)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class CacheUsage:
    quick: int  # bytes do que refaz em segundos (miniaturas, ondas, quadros do preview)
    slow: int  # bytes do que leva minutos (transcrições, leituras da imagem e das músicas)
