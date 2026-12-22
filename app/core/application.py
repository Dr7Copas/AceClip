"""Ciclo de vida da aplicação Qt do AceClip."""

import logging
import os
import sys
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path

from PySide6.QtWidgets import QApplication

from app.core.bootstrap import AppContext, bootstrap_runtime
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
        visual_tasks=context.visual_tasks,
        export=context.export,
        export_tasks=context.export_tasks,
        highlights=context.highlights,
        music=context.music,
        analysis_tasks=context.analysis_tasks,
        models=context.models,
        model_tasks=context.model_tasks,
        footage=context.footage,
        footage_tasks=context.footage_tasks,
        library=context.library,
        stills_folder=context.paths.cache_dir / "preview_frames",
        cache=context.cache,
        recovery=context.recovery,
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
        context.footage_tasks,
        context.model_tasks,
        context.analysis_tasks,
        context.export_tasks,
        context.visual_tasks,
        context.thumbnail_tasks,
        context.tasks,
    )
    # Cancelar os dois antes de esperar: cada um encerra o próprio processo externo.
    for manager in managers:
        manager.shutdown(wait=False)
    for manager in managers:
        if not manager.shutdown(wait=True, timeout=SHUTDOWN_TIMEOUT_SECONDS):
            _logger.warning("Encerrando com tarefas ainda em execução")


def run(argv: Sequence[str] | None = None, environ: Mapping[str, str] = os.environ) -> int:
    """Executa o AceClip e devolve o código de saída do processo."""
    context = bootstrap_runtime(environ)
    qt_app = get_or_create_qt_application(sys.argv if argv is None else argv)
    configure_qt_application(qt_app)

    window = create_main_window(context)
    window.show()
    _logger.info("Janela principal aberta")
    start_leftover_cleanup(context)
    window.recovery.offer()  # o AceClip caiu antes? oferece as cópias

    try:
        exit_code = qt_app.exec()
    finally:
        shutdown_services(context)
    _logger.info("AceClip encerrado (código %s)", exit_code)
    return exit_code
