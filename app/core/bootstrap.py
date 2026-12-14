"""Inicialização do runtime do AceClip (sem widgets).

Ponto único onde as peças de infraestrutura são montadas. Serviços futuros
(ex.: mídia, render) devem ser criados aqui e
expostos via ``AppContext``, em vez de instanciados por widgets.
"""

import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from app.application.task_manager import TaskManager
from app.application.use_cases import (
    MediaImporter,
    ProjectUseCases,
    RecentProjectsUseCases,
    SettingsUseCases,
)
from app.core.logging_bootstrap import setup_logging
from app.infrastructure.ffmpeg import FFmpegNotFoundError, FFprobeMediaProber, locate_ffmpeg
from app.infrastructure.filesystem import AppPaths, resolve_app_paths_with_fallback
from app.infrastructure.logging.qt_messages import install_qt_message_handler
from app.infrastructure.preferences import JsonPreferencesStore
from app.infrastructure.project_files import JsonProjectRepository

_logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AppContext:
    paths: AppPaths
    log_file: Path | None
    settings: SettingsUseCases
    recent_projects: RecentProjectsUseCases
    projects: ProjectUseCases
    tasks: TaskManager
    media_import: MediaImporter


def _media_importer(environ: Mapping[str, str]) -> MediaImporter:
    """Sem FFmpeg o app abre normalmente; só a importação fica desabilitada."""
    try:
        binaries = locate_ffmpeg(environ)
    except FFmpegNotFoundError as error:
        _logger.warning("Importação desabilitada: %s", error)
        return MediaImporter(None, f"Importação desabilitada: {error}")
    return MediaImporter(FFprobeMediaProber(binaries.ffprobe))


def bootstrap_runtime(environ: Mapping[str, str] = os.environ) -> AppContext:
    paths, paths_warning = resolve_app_paths_with_fallback(environ)
    log_file = setup_logging(paths.logs_dir, environ)
    if paths_warning:
        _logger.warning(paths_warning)
    _logger.info(
        "Pastas: config=%s dados=%s cache=%s", paths.config_dir, paths.data_dir, paths.cache_dir
    )
    install_qt_message_handler()

    # Depois dos logs: problemas nos arquivos de preferências viram avisos no log.
    preferences = JsonPreferencesStore(paths.config_dir)
    settings = SettingsUseCases(preferences)
    recent_projects = RecentProjectsUseCases(
        preferences, limit=lambda: settings.current.recent_projects_limit
    )
    projects = ProjectUseCases(
        JsonProjectRepository(),
        settings=lambda: settings.current,
        on_project_used=recent_projects.record,
    )
    return AppContext(
        paths=paths,
        log_file=log_file,
        settings=settings,
        recent_projects=recent_projects,
        projects=projects,
        tasks=TaskManager(),
        media_import=_media_importer(environ),
    )
