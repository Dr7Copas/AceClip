"""A janela montada como o app de verdade monta (``create_main_window``): os recursos da
Fase 7 chegam ligados (Limpar cache habilitado, relógio da recuperação andando)."""

import os

from app.application.ports import CloseDecision
from app.core.application import create_main_window
from app.core.bootstrap import bootstrap_runtime
from app.infrastructure.filesystem import APP_HOME_ENV


def test_the_real_window_has_phase7_wired(qtbot, tmp_path, prompts, isolated_logging):
    context = bootstrap_runtime({**os.environ, APP_HOME_ENV: str(tmp_path / "home")})
    try:
        window = create_main_window(context)
        qtbot.addWidget(window)
        assert window.clear_cache_action.isEnabled()
        assert window.recovery.timer.isActive()
        assert window.cache.available
        assert window.effects is not None and window.effects.enabled
    finally:
        prompts.default_unsaved_answer = CloseDecision.DISCARD
        for manager in (context.tasks, context.thumbnail_tasks, context.visual_tasks,
                        context.analysis_tasks, context.export_tasks,
                        context.model_tasks, context.effect_tasks):  # fmt: skip
            manager.shutdown(wait=True, timeout=10)


def test_help_about_shows_the_licenses_folder(qtbot, tmp_path, prompts, isolated_logging):
    from app import __version__
    from app.ui.dialogs.about_dialog import about_text

    context = bootstrap_runtime({**os.environ, APP_HOME_ENV: str(tmp_path / "home")})
    try:
        window = create_main_window(context)
        qtbot.addWidget(window)
        shown = []
        window._show_about = lambda parent, folder: shown.append(folder)
        window.about_action.trigger()
        (folder,) = shown
        assert (folder / "AVISOS_DE_TERCEIROS.txt").is_file()
        assert f"AceClip {__version__}" in about_text()
    finally:
        prompts.default_unsaved_answer = CloseDecision.DISCARD
        for manager in (context.tasks, context.thumbnail_tasks, context.visual_tasks,
                        context.analysis_tasks, context.export_tasks,
                        context.model_tasks, context.effect_tasks):  # fmt: skip
            manager.shutdown(wait=True, timeout=10)
