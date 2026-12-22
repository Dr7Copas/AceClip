"""Cache do app (miniaturas, ondas, quadros do preview, transcrições e leituras): só
resultados que podem ser refeitos a partir das gravações."""

from typing import Protocol

from app.domain.cache import CacheUsage


class CacheStore(Protocol):
    def usage(self) -> CacheUsage: ...

    def clear(self, everything: bool) -> int:
        """Apaga o que refaz rápido (e, com ``everything``, também o resto); devolve os
        bytes liberados."""
        ...

    def trim(self) -> int:
        """Mantém o que refaz rápido abaixo do limite, apagando os mais antigos."""
        ...
