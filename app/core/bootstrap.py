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

from app.application.ports import ThumbnailProvider, WaveformProvider
from app.application.task_manager import TaskManager
from app.application.use_cases import (
    ExportService,
    HighlightFinder,
    MediaImporter,
    ProjectUseCases,
    RecentProjectsUseCases,
    SettingsUseCases,
)
from app.core.logging_bootstrap import setup_logging
from app.infrastructure.ffmpeg import (
    FFmpegNotFoundError,
    FFmpegRenderer,
    FFmpegThumbnailer,
    FFmpegTranscriber,
    FFmpegWaveforms,
    FFprobeMediaProber,
    locate_ffmpeg,
)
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
    thumbnails: ThumbnailProvider | None
    thumbnail_tasks: TaskManager
    waveforms: WaveformProvider | None
    visual_tasks: TaskManager
    export: ExportService
    export_tasks: TaskManager
    highlights: HighlightFinder
    analysis_tasks: TaskManager


@dataclass(frozen=True)
class _MediaServices:
    importer: MediaImporter
    thumbnails: ThumbnailProvider | None
    export: ExportService
    waveforms: WaveformProvider | None
    highlights: HighlightFinder


WHISPER_MODEL = "ggml-large-v3-turbo-q5_0.bin"
_SOURCE_ROOT = Path(__file__).resolve().parents[2]  # rodando do código-fonte


def whisper_model(environ: Mapping[str, str], data_dir: Path) -> Path | None:
    """Provisório até a Etapa 4.6 (gestão de modelos): o modelo não vem com o app.

    Ordem: ``ACECLIP_WHISPER_MODEL``; ``<dados>/models/whisper``; ``models/whisper`` ao lado
    do código-fonte (instalação de desenvolvimento).
    """
    explicit = environ.get("ACECLIP_WHISPER_MODEL")
    if explicit:
        return Path(explicit) if Path(explicit).is_file() else None
    for folder in (data_dir / "models" / "whisper", _SOURCE_ROOT / "models" / "whisper"):
        if (folder / WHISPER_MODEL).is_file():
            return folder / WHISPER_MODEL
    return None


def _highlights(binaries, environ: Mapping[str, str], paths: AppPaths) -> HighlightFinder:
    model = whisper_model(environ, paths.data_dir)
    if model is None:
        _logger.warning("Destaques desabilitados: modelo %s não encontrado", WHISPER_MODEL)
        return HighlightFinder(
            None,
            "Destaques desabilitados: o modelo de transcrição não está instalado "
            "(o download pelo app chega na Etapa 4.6).",
        )
    _logger.info("Modelo de transcrição: %s", model)
    return HighlightFinder(FFmpegTranscriber(binaries.ffmpeg, model, paths.cache_dir))


def _media_services(environ: Mapping[str, str], paths: AppPaths) -> _MediaServices:
    """Sem FFmpeg o app abre; só os serviços de mídia ficam desabilitados, com o motivo."""
    try:
        binaries = locate_ffmpeg(environ)
    except FFmpegNotFoundError as error:
        _logger.warning("Importação desabilitada: %s", error)
        return _MediaServices(
            MediaImporter(None, f"Importação desabilitada: {error}"),
            None,
            ExportService(None, f"Exportação desabilitada: {error}"),
            None,
            HighlightFinder(None, f"Destaques desabilitados: {error}"),
        )
    return _MediaServices(
        MediaImporter(FFprobeMediaProber(binaries.ffprobe)),
        FFmpegThumbnailer(binaries.ffmpeg, paths.cache_dir),
        ExportService(FFmpegRenderer(binaries.ffmpeg)),
        FFmpegWaveforms(binaries.ffmpeg, paths.cache_dir),
        _highlights(binaries, environ, paths),
    )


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
    media = _media_services(environ, paths)
    return AppContext(
        paths=paths,
        log_file=log_file,
        settings=settings,
        recent_projects=recent_projects,
        projects=projects,
        tasks=TaskManager(),
        media_import=media.importer,
        thumbnails=media.thumbnails,
        thumbnail_tasks=TaskManager(max_workers=1),  # não disputa com importação e recentes
        waveforms=media.waveforms,
        visual_tasks=TaskManager(max_workers=1),  # ondas e tiras: não atrasam miniaturas
        export=media.export,
        highlights=media.highlights,
        analysis_tasks=TaskManager(max_workers=1),  # longa (~3 min por hora de vídeo, na GPU)
        export_tasks=TaskManager(max_workers=1),  # longa: não ocupa as demais
    )
