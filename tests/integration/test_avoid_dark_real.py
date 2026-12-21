"""Montagem que evita telas escuras, de verdade: o diálogo da montagem com a opção marcada,
leitura dos clipes pelo FFmpeg e nenhum corte dentro do trecho preto (Etapa 6.2)."""

import os

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from tests.integration.test_music_analysis_real import kicks
from tests.integration.test_phase5_end_to_end_real import close_any_dialog
from tests.integration.test_render_real import binaries, make

from app.application.ports import CloseDecision
from app.core.bootstrap import bootstrap_runtime
from app.domain.timeline import TrackKind
from app.infrastructure.filesystem import APP_HOME_ENV
from app.ui.main_window import MainWindow
from app.ui.music.montage_dialog import MontageDialog

__all__ = ["binaries", "make"]

pytestmark = pytest.mark.integration
WAIT_MS = 180_000
BLACK = (4.0, 7.0)  # segundos de preto no meio de cada clipe


def test_ticked_option_keeps_every_cut_out_of_the_black_stretch(
    binaries, make, qtbot, tmp_path, prompts, preview_player, isolated_logging
):
    context = bootstrap_runtime({**os.environ, APP_HOME_ENV: str(tmp_path / "home")})
    managers = (context.tasks, context.thumbnail_tasks, context.visual_tasks,
                context.analysis_tasks, context.export_tasks, context.model_tasks,
                context.footage_tasks)  # fmt: skip
    safety, driver = QTimer(), QTimer()
    try:
        assert context.footage.available
        song = tmp_path / "batidas.wav"
        kicks(song, bpm=120, seconds=16.0)
        black_middle = [
            "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=4",
            "-f", "lavfi", "-i", "color=black:s=320x180:r=30:d=3",
            "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=5",
            "-filter_complex", "[0][1][2]concat=n=3:v=1:a=0,format=yuv420p", "-c:v", "libx264",
        ]  # fmt: skip
        clips = [make(f"{name}.mp4", *black_middle) for name in ("um", "dois")]
        window = MainWindow(
            context.projects, context.recent_projects, context.settings, context.tasks,
            context.media_import, prompts=prompts, preview_player=preview_player,
            export=context.export, export_tasks=context.export_tasks, music=context.music,
            footage=context.footage, footage_tasks=context.footage_tasks,
        )  # fmt: skip
        qtbot.addWidget(window, before_close_func=lambda _w: setattr(
            prompts, "default_unsaved_answer", CloseDecision.DISCARD))  # fmt: skip
        answered = []

        def poll():
            dialog = QApplication.activeModalWidget()
            if isinstance(dialog, MontageDialog):
                driver.stop()
                dialog.beats_combo.setCurrentIndex(0)  # a cada batida: muitos cortes
                dialog.avoid_check.setChecked(True)
                answered.append(dialog.request("x"))
                dialog.apply_button.click()

        driver.timeout.connect(poll)
        driver.start(50)
        safety.setSingleShot(True)
        safety.timeout.connect(close_any_dialog)
        safety.start(WAIT_MS)
        prompts.media_paths += [[song], clips]
        window.start_screen.music_button.click()

        def built():
            document = window.workspace.document
            return document is not None and any(
                c.kind is TrackKind.VIDEO for c in document.project.timeline.clips()
            )

        qtbot.waitUntil(built, timeout=WAIT_MS)
        assert answered and answered[0].avoid_bad
        project = window.workspace.document.project
        rate = project.frame_rate.frame_duration
        shots = [c for c in project.timeline.clips() if c.kind is TrackKind.VIDEO]
        assert len(shots) >= 20
        for clip in shots:
            start = float(clip.source_in)
            end = float(clip.source_in + clip.duration * rate)
            assert end <= BLACK[0] or start >= BLACK[1], (start, end)
        assert "Evitados: 2 trechos escuros" in window.editor_screen.media_panel.status_label.text()
        assert len(list((tmp_path / "home").rglob("footage/*.json"))) == 2  # no cache do app
    finally:
        safety.stop()
        driver.stop()
        for manager in managers:
            manager.shutdown(wait=True, timeout=10)
