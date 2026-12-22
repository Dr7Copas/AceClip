"""Conversão entre preferências do domínio e documentos JSON (configurações v3, recentes v1).

Configurações v1 (antes da Etapa 7.2) são lidas como v2 com a placa de vídeo ligada, o
padrão "Automático", e v2 (antes da 9.4) com as teclas padrão; ao salvar, o arquivo vira v3."""

from datetime import UTC
from pathlib import Path
from typing import Any

from app.domain.preferences import (
    AppSettings,
    RecentProject,
    RecentProjects,
    cleaned_shortcuts,
)
from app.domain.project import FrameRate, Resolution
from app.infrastructure.preferences.schema_v1 import (
    RecentProjectsDocumentV1,
    SettingsDocumentV1,
)
from app.infrastructure.preferences.schema_v2 import SettingsDocumentV2
from app.infrastructure.preferences.schema_v3 import SettingsDocumentV3

SETTINGS_FORMAT = "AceClip.settings"
RECENT_FORMAT = "AceClip.recent_projects"
SETTINGS_VERSION = 3
RECENT_VERSION = 1


def settings_to_document(settings: AppSettings) -> dict[str, Any]:
    rate = settings.new_project_frame_rate
    size = settings.new_project_resolution
    return {
        "format_name": SETTINGS_FORMAT,
        "format_version": SETTINGS_VERSION,
        "new_project": {
            "frame_rate": {"numerator": rate.numerator, "denominator": rate.denominator},
            "resolution": {"width": size.width, "height": size.height},
        },
        "recent_projects_limit": settings.recent_projects_limit,
        "export": {"use_gpu": settings.export_with_gpu},
        "shortcuts": {name: list(keys) for name, keys in settings.shortcuts},
    }


def document_to_settings(data: Any) -> AppSettings:
    """Levanta ``pydantic.ValidationError`` ou ``DomainValidationError`` se inválido."""
    if isinstance(data, dict) and data.get("format_version") == 1:
        data = _settings_v1_to_v2(data)
    if isinstance(data, dict) and data.get("format_version") == 2:
        SettingsDocumentV2.model_validate(data)
        data = {**data, "format_version": 3, "shortcuts": {}}
    document = SettingsDocumentV3.model_validate(data)
    new_project = document.new_project
    return AppSettings(
        new_project_frame_rate=FrameRate(
            new_project.frame_rate.numerator, new_project.frame_rate.denominator
        ),
        new_project_resolution=Resolution(
            new_project.resolution.width, new_project.resolution.height
        ),
        recent_projects_limit=document.recent_projects_limit,
        export_with_gpu=document.export.use_gpu,
        # tolerante: ação ou tecla que esta versão não conhece fica de fora, sem perder o resto
        shortcuts=cleaned_shortcuts({k: tuple(v) for k, v in document.shortcuts.items()}),
    )


def _settings_v1_to_v2(data: dict[str, Any]) -> dict[str, Any]:
    SettingsDocumentV1.model_validate(data)  # v1 com campo estranho continua inválido
    return {**data, "format_version": 2, "export": {"use_gpu": True}}


def recent_to_document(recent: RecentProjects) -> dict[str, Any]:
    return {
        "format_name": RECENT_FORMAT,
        "format_version": RECENT_VERSION,
        "projects": [
            {
                "path": str(entry.path),
                "name": entry.name,
                "last_used_at": entry.last_used_at.astimezone(UTC)
                .isoformat()
                .replace("+00:00", "Z"),
            }
            for entry in recent.entries
        ],
    }


def document_to_recent(data: Any) -> RecentProjects:
    document = RecentProjectsDocumentV1.model_validate(data)
    return RecentProjects(
        tuple(
            RecentProject(Path(item.path), item.name, item.last_used_at)
            for item in document.projects
        )
    )
