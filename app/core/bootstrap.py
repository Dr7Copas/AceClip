"""Inicialização do runtime do AceClip (sem widgets).

Ponto único onde as peças de infraestrutura são montadas. Serviços futuros
(ex.: configurações) devem ser criados aqui e
expostos via ``AppContext``, em vez de instanciados por widgets.
"""

import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from app.application.task_manager import TaskManager
from app.application.use_cases import ProjectUseCases
from app.core.logging_bootstrap import setup_logging
from app.infrastructure.filesystem import AppPaths, resolve_app_paths_with_fallback
from app.infrastructure.logging.qt_messages import install_qt_message_handler
from app.infrastructure.project_files import JsonProjectRepository

_logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AppContext:
    paths: AppPaths
    log_file: Path | None
    projects: ProjectUseCases
    tasks: TaskManager


def bootstrap_runtime(environ: Mapping[str, str] = os.environ) -> AppContext:
    paths, paths_warning = resolve_app_paths_with_fallback(environ)
    log_file = setup_logging(paths.logs_dir, environ)
    if paths_warning:
        _logger.warning(paths_warning)
    _logger.info(
        "Pastas: config=%s dados=%s cache=%s", paths.config_dir, paths.data_dir, paths.cache_dir
    )
    install_qt_message_handler()
    return AppContext(
        paths=paths,
        log_file=log_file,
        projects=ProjectUseCases(JsonProjectRepository()),
        tasks=TaskManager(),
    )
