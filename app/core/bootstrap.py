"""Inicialização do runtime do AceClip (sem widgets).

Ponto único onde as peças de infraestrutura são montadas. Serviços futuros
(ex.: mídia, render) devem ser criados aqui e
expostos via ``AppContext``, em vez de instanciados por widgets.
"""

import logging
import os
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from app.application.ports import FrameReader, MusicAnalyzer, ThumbnailProvider, WaveformProvider
from app.application.task_manager import TaskManager
from app.application.use_cases import (
    ExportService,
    HighlightFinder,
    LibraryUseCases,
    MediaImporter,
    ModelManager,
    ProjectUseCases,
    RecentProjectsUseCases,
    SettingsUseCases,
)
from app.application.use_cases.presets import PresetUseCases
from app.core.logging_bootstrap import setup_logging
from app.domain.models import CATALOG, WHISPER_TURBO, ModelSpec
from app.infrastructure.ffmpeg import (
    FFmpegFrameReader,
    FFmpegMusicAnalyzer,
    FFmpegNotFoundError,
    FFmpegRenderer,
    FFmpegThumbnailer,
    FFmpegTranscriber,
    FFmpegWaveforms,
    FFprobeMediaProber,
    has_filter,
    locate_ffmpeg,
)
from app.infrastructure.filesystem import AppPaths, resolve_app_paths_with_fallback
from app.infrastructure.filesystem.cache_store import FileCacheStore
from app.infrastructure.filesystem.leftovers import RenderJournal
from app.infrastructure.fonts import font_family
from app.infrastructure.library import JsonLibraryStore, ManifestPacks
from app.infrastructure.logging.qt_messages import install_qt_message_handler
from app.infrastructure.models import FileModelStore
from app.infrastructure.preferences import JsonPreferencesStore
from app.infrastructure.presets import JsonPresetStore
from app.infrastructure.project_files import JsonProjectRepository
from app.infrastructure.project_files.recovery import RECOVERY_FOLDER, FileRecoveryStore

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
    music: MusicAnalyzer | None
    frames: FrameReader | None
    visual_tasks: TaskManager
    effect_tasks: TaskManager
    export: ExportService
    export_tasks: TaskManager
    highlights: HighlightFinder
    analysis_tasks: TaskManager
    models: ModelManager
    model_tasks: TaskManager
    library: LibraryUseCases
    presets: PresetUseCases
    render_journal: RenderJournal  # o mesmo da exportação e da limpeza ao abrir
    cache: FileCacheStore
    recovery: FileRecoveryStore  # cópias de projetos não salvos, na pasta de dados


@dataclass(frozen=True)
class _MediaServices:
    importer: MediaImporter
    thumbnails: ThumbnailProvider | None
    export: ExportService
    waveforms: WaveformProvider | None
    highlights: HighlightFinder
    prober: FFprobeMediaProber | None = None
    music: MusicAnalyzer | None = None
    frames: FrameReader | None = None


_SOURCE_ROOT = Path(__file__).resolve().parents[2]  # rodando do código-fonte
MODEL_OVERRIDE_ENV = "ACECLIP_WHISPER_MODEL"
NO_WHISPER_FILTER = (
    "Destaques desabilitados: este FFmpeg não tem o filtro de transcrição (whisper). "
    "Use o FFmpeg 8 ou mais novo, compilado com whisper."
)
MISSING_MODEL = "O modelo de transcrição não está instalado: instale em Arquivo → Modelos de IA…"


def model_manager(environ: Mapping[str, str], paths: AppPaths) -> ModelManager:
    """Modelos em ``<dados>/models``. ``ACECLIP_WHISPER_MODEL`` (explícito) e a pasta
    ``models/`` do código-fonte (desenvolvimento) também valem, mas o app não os apaga."""

    def override(spec: ModelSpec) -> Path | None:
        explicit = environ.get(MODEL_OVERRIDE_ENV) if spec is WHISPER_TURBO else None
        return Path(explicit) if explicit and Path(explicit).is_file() else None

    def development(spec: ModelSpec) -> Path | None:
        path = _SOURCE_ROOT / "models" / spec.model_id / spec.file_name
        return path if path.is_file() else None

    store = FileModelStore(paths.data_dir / "models")
    manager = ModelManager(store, override=override, development=development)
    manager.clean_partials(CATALOG)
    return manager


def bundle_root() -> Path:
    """Arquivos que vão junto com o app: a raiz do código-fonte, ou a pasta interna do
    executável do PyInstaller (``_internal``)."""
    return Path(getattr(sys, "_MEIPASS", _SOURCE_ROOT))


def bundled_ffmpeg_dir() -> Path | None:
    """``ffmpeg\\`` ao lado do ``AceClip.exe`` (instalado). Rodando do código-fonte não há."""
    if not getattr(sys, "frozen", False):
        return None
    return Path(sys.executable).resolve().parent / "ffmpeg"


def licenses_folder() -> Path:
    """Avisos de terceiros e textos das licenças: ``licenses\\`` ao lado do ``AceClip.exe``
    (montada por ``scripts/bundle_licenses.py``) ou ``resources/licenses`` no código-fonte."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "licenses"
    return _SOURCE_ROOT / "resources" / "licenses"


def library_folder() -> Path:
    """Recursos de terceiros que vêm com o app, com o ``asset_manifest.json``."""
    return bundle_root() / "resources" / "library"


def fonts_folder() -> Path:
    """Fontes empacotadas (legendas)."""
    return bundle_root() / "resources" / "subtitles" / "fonts"


def _highlights(binaries, models: ModelManager, paths: AppPaths) -> HighlightFinder:
    if not has_filter(binaries.ffmpeg, "whisper"):
        _logger.warning("FFmpeg sem o filtro whisper: destaques desabilitados")
        return HighlightFinder(None, NO_WHISPER_FILTER)
    built: dict[Path, FFmpegTranscriber] = {}  # um por arquivo: guarda o recuo para a CPU

    def transcriber() -> FFmpegTranscriber | None:
        model = models.path(WHISPER_TURBO)
        if model is None:
            return None
        if model not in built:
            built[model] = FFmpegTranscriber(binaries.ffmpeg, model, paths.cache_dir)
        return built[model]

    initial = models.state(WHISPER_TURBO)
    if initial.installed:
        _logger.info("Modelo de transcrição: %s (%s)", initial.path, initial.origin)
    else:
        _logger.warning("Modelo de transcrição %s não instalado", WHISPER_TURBO.file_name)
    return HighlightFinder(None, f"Destaques desabilitados. {MISSING_MODEL}", resolve=transcriber)


def _media_services(
    environ: Mapping[str, str],
    paths: AppPaths,
    models: ModelManager,
    journal: RenderJournal,
    use_gpu: Callable[[], bool],
) -> _MediaServices:
    """Sem FFmpeg o app abre; só os serviços de mídia ficam desabilitados, com o motivo."""
    try:
        binaries = locate_ffmpeg(environ, bundled_ffmpeg_dir())
    except FFmpegNotFoundError as error:
        _logger.warning("Importação desabilitada: %s", error)
        return _MediaServices(
            MediaImporter(None, f"Importação desabilitada: {error}"),
            None,
            ExportService(None, f"Exportação desabilitada: {error}"),
            None,
            HighlightFinder(None, f"Destaques desabilitados: {error}"),
        )
    _logger.info("FFmpeg: %s (origem: %s)", binaries.ffmpeg, binaries.source)
    prober = FFprobeMediaProber(binaries.ffprobe)
    return _MediaServices(
        MediaImporter(prober),
        FFmpegThumbnailer(binaries.ffmpeg, paths.cache_dir),
        ExportService(
            FFmpegRenderer(
                binaries.ffmpeg,
                fonts=fonts_folder(),
                captions_supported=has_filter(binaries.ffmpeg, "ass"),
                journal=journal,
                use_gpu=use_gpu,  # lida a cada exportação (Configurações)
            )
        ),
        FFmpegWaveforms(binaries.ffmpeg, paths.cache_dir),
        _highlights(binaries, models, paths),
        prober,
        FFmpegMusicAnalyzer(binaries.ffmpeg, paths.cache_dir),
        FFmpegFrameReader(binaries.ffmpeg),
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
    models = model_manager(environ, paths)
    journal = RenderJournal(paths.data_dir)
    media = _media_services(
        environ, paths, models, journal, lambda: settings.current.export_with_gpu
    )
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
        music=media.music,
        frames=media.frames,
        visual_tasks=TaskManager(max_workers=1),  # ondas e tiras: não atrasam miniaturas
        effect_tasks=TaskManager(max_workers=1),  # trechos do preview: não atrasam o resto
        export=media.export,
        highlights=media.highlights,
        analysis_tasks=TaskManager(max_workers=1),  # longa (~3 min por hora de vídeo, na GPU)
        export_tasks=TaskManager(max_workers=1),  # longa: não ocupa as demais
        models=models,
        model_tasks=TaskManager(max_workers=1),  # download de centenas de MB
        # efeitos sonoros: índice e efeitos gerados na pasta de dados (nada criado ao abrir)
        library=LibraryUseCases(
            JsonLibraryStore(paths.data_dir / "library"),
            font_family=font_family,
            packs=ManifestPacks(library_folder()),
            prober=media.prober,
        ),
        presets=PresetUseCases(
            JsonPresetStore(paths.data_dir / "presets"), font_family=font_family
        ),
        render_journal=journal,
        cache=FileCacheStore(paths.cache_dir),
        recovery=FileRecoveryStore(paths.data_dir / RECOVERY_FOLDER),
    )
