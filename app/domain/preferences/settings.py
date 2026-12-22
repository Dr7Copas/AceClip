"""Preferências do usuário que o AceClip usa hoje.

Só entram aqui preferências com um consumidor real (ver ARCHITECTURE.md). Toda
preferência nova exige nova versão do arquivo ``settings.json`` e migração.
"""

from dataclasses import dataclass, field

from app.domain.errors import DomainValidationError
from app.domain.preferences.shortcuts import CustomShortcuts, cleaned_shortcuts
from app.domain.project import FrameRate, Resolution

MIN_RECENT_PROJECTS_LIMIT = 1
MAX_RECENT_PROJECTS_LIMIT = 50
DEFAULT_RECENT_PROJECTS_LIMIT = 10


@dataclass(frozen=True)
class AppSettings:
    new_project_frame_rate: FrameRate = field(default_factory=lambda: FrameRate.FPS_30)
    new_project_resolution: Resolution = field(default_factory=lambda: Resolution.FULL_HD)
    recent_projects_limit: int = DEFAULT_RECENT_PROJECTS_LIMIT
    # "Automático": a placa de vídeo quando ela funciona de verdade, senão o processador
    export_with_gpu: bool = True
    shortcuts: CustomShortcuts = ()  # só as teclas trocadas

    def __post_init__(self) -> None:
        if not isinstance(self.export_with_gpu, bool):
            raise DomainValidationError("Escolha da placa de vídeo inválida")
        if cleaned_shortcuts(dict(self.shortcuts)) != self.shortcuts:
            raise DomainValidationError("Atalhos do teclado inválidos")
        if not isinstance(self.new_project_frame_rate, FrameRate):
            raise DomainValidationError("Taxa de quadros padrão inválida")
        if not isinstance(self.new_project_resolution, Resolution):
            raise DomainValidationError("Resolução padrão inválida")
        limit = self.recent_projects_limit
        if isinstance(limit, bool) or not isinstance(limit, int):
            raise DomainValidationError(
                f"Limite de projetos recentes precisa ser inteiro: {limit!r}"
            )
        if not MIN_RECENT_PROJECTS_LIMIT <= limit <= MAX_RECENT_PROJECTS_LIMIT:
            raise DomainValidationError(
                "Limite de projetos recentes fora do intervalo "
                f"{MIN_RECENT_PROJECTS_LIMIT}–{MAX_RECENT_PROJECTS_LIMIT}: {limit}"
            )
