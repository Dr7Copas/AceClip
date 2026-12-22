"""Porta de exportação (implementada por ``FFmpegRenderer``)."""

from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from app.domain.export.plan import RenderPlan


class RenderEngine(Protocol):
    def check_encoder(self, check_cancelled: Callable[[], None] | None = None) -> None:
        """Testa de verdade se é possível exportar; levanta ``RenderError`` se não."""
        ...

    def render_still(
        self, plan: RenderPlan, folder: Path, check_cancelled: Callable[[], None] | None = None
    ) -> Path:
        """Imagem do (único) quadro do plano, em cache em ``folder``. Levanta ``RenderError``."""
        ...

    def render_strip(
        self,
        plan: RenderPlan,
        pictures: int,
        folder: Path,
        check_cancelled: Callable[[], None] | None = None,
    ) -> Path:
        """``pictures`` quadros, do primeiro ao último do plano, lado a lado numa imagem, em
        cache em ``folder``. Levanta ``RenderError``."""
        ...

    def render_preview(
        self, plan: RenderPlan, folder: Path, check_cancelled: Callable[[], None] | None = None
    ) -> Path:
        """Vídeo leve e sem som do plano, para o preview tocando, em cache em ``folder``.
        Levanta ``RenderError``. Bloqueia: chamar fora da interface."""
        ...

    def render(
        self,
        plan: RenderPlan,
        output: Path,
        on_progress: Callable[[int], None],
        check_cancelled: Callable[[], None],
    ) -> str | None:
        """Gera ``output`` (substituído só se tudo der certo); pode devolver como o vídeo foi
        codificado ("pela placa de vídeo"), para a mensagem ao usuário.

        ``on_progress`` recebe quadros prontos. Levanta ``RenderError``; o cancelamento
        levanta a exceção de ``check_cancelled``. Bloqueia: chamar fora da interface.
        """
        ...
