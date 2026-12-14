"""Porta de exportação (implementada por ``FFmpegRenderer``)."""

from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from app.domain.export.plan import RenderPlan


class RenderEngine(Protocol):
    def render(
        self,
        plan: RenderPlan,
        output: Path,
        on_progress: Callable[[int], None],
        check_cancelled: Callable[[], None],
    ) -> None:
        """Gera ``output`` (substituído só se tudo der certo).

        ``on_progress`` recebe quadros prontos. Levanta ``RenderError``; o cancelamento
        levanta a exceção de ``check_cancelled``. Bloqueia: chamar fora da interface.
        """
        ...
