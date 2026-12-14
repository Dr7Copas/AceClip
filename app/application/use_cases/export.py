"""Exportar o projeto: conferir se dá para começar e chamar o motor de render."""

from collections.abc import Callable
from pathlib import Path

from app.application.ports import RenderEngine
from app.application.use_cases.render_plan import build_render_plan
from app.domain.export.plan import RenderError, RenderPlan
from app.domain.preferences import path_key
from app.domain.project import AceClipProject

EXPORT_EXTENSION = ".mp4"


def unsupported_features(project: AceClipProject) -> list[str]:
    """O que o projeto usa e a exportação ainda ignoraria. Cada etapa da Fase 3 remove
    daqui o que passar a aplicar. (Trilhas ocultas e silenciadas já são respeitadas.)"""
    clips = list(project.timeline.clips())
    checks = {
        "volume animado": any(c.volume.keyframes for c in clips),
        "cor animada": any(
            color.keyframes for c in clips for color in (c.brightness, c.contrast, c.saturation)
        ),
        "transições": any(c.transition_out for c in clips),
    }
    return [name for name, used in checks.items() if used]


class ExportService:
    def __init__(self, engine: RenderEngine | None, unavailable_reason: str = "") -> None:
        self._engine = engine
        self.unavailable_reason = unavailable_reason

    @property
    def available(self) -> bool:
        return self._engine is not None

    def check(self, check_cancelled: Callable[[], None] | None = None) -> None:
        """Roda em background na abertura do app."""
        if self._engine is not None:
            self._engine.check_encoder(check_cancelled)

    def disable(self, reason: str) -> None:
        self._engine = None
        self.unavailable_reason = reason

    def still(
        self, plan: RenderPlan, folder: Path, check_cancelled: Callable[[], None] | None = None
    ) -> Path | None:
        """Quadro exato para o preview pausado (roda em background)."""
        if self._engine is None:
            return None
        if any(not source.path.is_file() for source in plan.media_sources()):
            return None
        return self._engine.render_still(plan, folder, check_cancelled)

    def prepare(self, project: AceClipProject, output: Path) -> tuple[RenderPlan, Path]:
        """Valida o pedido (rápido, sem tocar nos arquivos de mídia)."""
        if self._engine is None:
            raise RenderError(self.unavailable_reason or "Exportação indisponível.")
        if output.suffix.lower() != EXPORT_EXTENSION:
            output = output.with_name(output.name + EXPORT_EXTENSION)
        # Edição não destrutiva: nunca gravar por cima de um original.
        if path_key(output) in {path_key(source.path) for source in project.media}:
            raise RenderError("Escolha outro nome: o destino é um dos arquivos originais.")
        pending = unsupported_features(project)
        if pending:
            raise RenderError(
                "A exportação desta versão ainda não aplica: " + ", ".join(pending) + "."
            )
        return build_render_plan(project), output

    def run(
        self,
        plan: RenderPlan,
        output: Path,
        on_progress: Callable[[int], None] = lambda frames: None,
        check_cancelled: Callable[[], None] = lambda: None,
    ) -> Path:
        """Roda em background."""
        assert self._engine is not None  # garantido por prepare
        missing = [s.display_name for s in plan.media_sources() if not s.path.is_file()]
        if missing:
            raise RenderError("Arquivos de mídia não encontrados:\n" + "\n".join(missing))
        if not output.parent.is_dir():
            raise RenderError(f"A pasta não existe: {output.parent}")
        self._engine.render(plan, output, on_progress, check_cancelled)
        return output
