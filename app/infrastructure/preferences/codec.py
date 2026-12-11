"""Conversão entre preferências do domínio e documentos JSON v1."""

from datetime import UTC
from pathlib import Path
from typing import Any

from app.domain.preferences import AppSettings, RecentProject, RecentProjects
from app.domain.project import FrameRate, Resolution
from app.infrastructure.preferences.schema_v1 import (
    RecentProjectsDocumentV1,
    SettingsDocumentV1,
)

SETTINGS_FORMAT = "AceClip.settings"
RECENT_FORMAT = "AceClip.recent_projects"
CURRENT_VERSION = 1


def settings_to_document(settings: AppSettings) -> dict[str, Any]:
    rate = settings.new_project_frame_rate
    size = settings.new_project_resolution
    return {
        "format_name": SETTINGS_FORMAT,
        "format_version": CURRENT_VERSION,
        "new_project": {
            "frame_rate": {"numerator": rate.numerator, "denominator": rate.denominator},
            "resolution": {"width": size.width, "height": size.height},
        },
        "recent_projects_limit": settings.recent_projects_limit,
    }


def document_to_settings(data: Any) -> AppSettings:
    """Levanta ``pydantic.ValidationError`` ou ``DomainValidationError`` se inválido."""
    document = SettingsDocumentV1.model_validate(data)
    new_project = document.new_project
    return AppSettings(
        new_project_frame_rate=FrameRate(
            new_project.frame_rate.numerator, new_project.frame_rate.denominator
        ),
        new_project_resolution=Resolution(
            new_project.resolution.width, new_project.resolution.height
        ),
        recent_projects_limit=document.recent_projects_limit,
    )


def recent_to_document(recent: RecentProjects) -> dict[str, Any]:
    return {
        "format_name": RECENT_FORMAT,
        "format_version": CURRENT_VERSION,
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
