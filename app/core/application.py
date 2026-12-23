"""Ciclo de vida da aplicação Qt do AceClip."""

import logging
import os
import sys
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from app.core.bootstrap import AppContext, bootstrap_runtime, bundle_root, licenses_folder
from app.core.running import running_mark
from app.infrastructure.filesystem.leftovers import clean_leftovers
from app.ui.main_window import MainWindow

APP_NAME = "AceClip"
QT_STYLE = "Fusion"
SHUTDOWN_TIMEOUT_SECONDS = 5.0

_logger = logging.getLogger(__name__)


def configure_qt_application(qt_app: QApplication) -> None:
    qt_app.setApplicationName(APP_NAME)
    qt_app.setApplicationDisplayName(APP_NAME)
    qt_app.setOrganizationName(APP_NAME)
    qt_app.setStyle(QT_STYLE)
    icon = app_icon_path()
    if icon.is_file():
        qt_app.setWindowIcon(QIcon(str(icon)))


def app_icon_path() -> Path:
    return bundle_root() / "resources" / "icons" / "aceclip.ico"


def get_or_create_qt_application(argv: Sequence[str]) -> QApplication:
    existing = QApplication.instance()
    if isinstance(existing, QApplication):
        return existing
    return QApplication(list(argv))


def create_main_window(context: AppContext) -> MainWindow:
    # A interface não importa ``app.core``: recebe só os serviços da aplicação.
    return MainWindow(
        projects=context.projects,
        recent_projects=context.recent_projects,
        settings=context.settings,
        tasks=context.tasks,
        media_import=context.media_import,
        thumbnails=context.thumbnails,
        thumbnail_tasks=context.thumbnail_tasks,
        waveforms=context.waveforms,
        music=context.music,
        frames=context.frames,
        visual_tasks=context.visual_tasks,
        export=context.export,
        export_tasks=context.export_tasks,
        highlights=context.highlights,
        analysis_tasks=context.analysis_tasks,
        models=context.models,
        model_tasks=context.model_tasks,
        library=context.library,
        presets=context.presets,
        stills_folder=context.paths.cache_dir / "preview_frames",
        effects_folder=context.paths.cache_dir / "preview_effects",
        effect_tasks=context.effect_tasks,
        cache=context.cache,
        recovery=context.recovery,
        licenses_folder=licenses_folder(),
    )


def start_leftover_cleanup(context: AppContext) -> None:
    """Apaga sobras de execuções interrompidas e mantém o cache no limite, em background
    (nunca atrasa a abertura)."""
    journal = context.render_journal
    temp, cache = Path(tempfile.gettempdir()), context.paths.cache_dir

    def clean(_task) -> None:
        clean_leftovers(journal, temp, cache)
        context.cache.trim()

    context.tasks.submit("Apagar sobras", clean)


def shutdown_services(context: AppContext) -> None:
    """Cancela tarefas em andamento e espera um tempo limitado antes de sair."""
    managers = (
        context.model_tasks,
        context.analysis_tasks,
        context.export_tasks,
        context.visual_tasks,
        context.effect_tasks,
        context.thumbnail_tasks,
        context.tasks,
    )
    # Cancelar os dois antes de esperar: cada um encerra o próprio processo externo.
    for manager in managers:
        manager.shutdown(wait=False)
    for manager in managers:
        if not manager.shutdown(wait=True, timeout=SHUTDOWN_TIMEOUT_SECONDS):
            _logger.warning("Encerrando com tarefas ainda em execução")


PROJECT_SUFFIX = ".aceclip"


def project_from_command_line(argv: Sequence[str]) -> Path | None:
    """O projeto que o Windows passa ao abrir um ``.aceclip`` com dois cliques (o primeiro
    argumento é o próprio programa; opções do Qt são ignoradas)."""
    for argument in argv[1:]:
        if argument.lower().endswith(PROJECT_SUFFIX):
            return Path(argument)
    return None


@running_mark()  # o instalador vê que o app está aberto
def run(argv: Sequence[str] | None = None, environ: Mapping[str, str] = os.environ) -> int:
    """Executa o AceClip e devolve o código de saída do processo."""
    context = bootstrap_runtime(environ)
    arguments = list(sys.argv if argv is None else argv)
    qt_app = get_or_create_qt_application(arguments)
    configure_qt_application(qt_app)

    window = create_main_window(context)
    window.show()
    _logger.info("Janela principal aberta")
    start_leftover_cleanup(context)
    project = project_from_command_line(arguments)
    if project is not None:
        _logger.info("Abrindo o projeto recebido: %s", project)
        window.io.open(project)  # em background; um erro aparece na janela
    window.recovery.offer()  # o AceClip caiu antes? oferece as cópias

    try:
        exit_code = qt_app.exec()
    finally:
        shutdown_services(context)
    _logger.info("AceClip encerrado (código %s)", exit_code)
    return exit_code
