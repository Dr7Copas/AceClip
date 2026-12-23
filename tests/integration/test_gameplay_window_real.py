"""O cartão Gameplay Clips com os serviços reais do app (FFprobe, Whisper, FFmpeg/libass).

Gravação sintética com fala inventada; pulado sem FFmpeg, modelo ou voz pt-BR.
"""

import json
import os
import subprocess

import pytest
from PySide6.QtCore import Qt
from tests.integration.test_captions_render_real import gray_frames, lit
from tests.integration.test_framing_real import color_name, rgb_at
from tests.integration.test_transcription_real import FALA, binaries, speech

from app.application.ports import CloseDecision
from app.core.bootstrap import bootstrap_runtime
from app.infrastructure.filesystem import APP_HOME_ENV
from app.ui.main_window import MainWindow

__all__ = ["binaries"]

pytestmark = pytest.mark.integration
WAIT_MS = 180_000


def test_start_screen_card_makes_a_real_vertical_clip(
    binaries, qtbot, tmp_path, prompts, preview_player, isolated_logging
):
    context = bootstrap_runtime({**os.environ, APP_HOME_ENV: str(tmp_path / "home")})
    managers = (context.tasks, context.thumbnail_tasks, context.visual_tasks,
                context.analysis_tasks, context.export_tasks, context.model_tasks)  # fmt: skip
    try:
        if not context.highlights.available:
            pytest.skip("transcrição indisponível (FFmpeg sem whisper ou modelo ausente)")
        wav = speech(tmp_path, FALA)
        recording = tmp_path / "Minha live.mp4"
        subprocess.run(
            [str(binaries.ffmpeg), "-v", "error", "-y",
             "-f", "lavfi", "-i", "color=black:s=640x360:r=30:d=20",
             "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo:d=5", "-i", str(wav),
             "-filter_complex", "[1][2]concat=n=2:v=0:a=1,apad[a];"
             "[0]drawbox=x=0:y=0:w=200:h=120:color=blue:t=fill[v]", "-map", "[v]",
             "-map", "[a]", "-t", "20", "-c:v", "libx264", "-pix_fmt", "yuv420p",
             "-c:a", "aac", str(recording)],
            check=True, capture_output=True, timeout=120,
        )  # fmt: skip
        window = MainWindow(
            context.projects, context.recent_projects, context.settings, context.tasks,
            context.media_import, prompts=prompts, preview_player=preview_player,
            export=context.export, export_tasks=context.export_tasks,
            highlights=context.highlights, analysis_tasks=context.analysis_tasks,
            models=context.models, model_tasks=context.model_tasks,
        )  # fmt: skip
        qtbot.addWidget(
            window,
            before_close_func=lambda _w: setattr(
                prompts, "default_unsaved_answer", CloseDecision.DISCARD
            ),
        )
        output = tmp_path / "saida" / "clipe.mp4"
        output.parent.mkdir()
        prompts.media_paths.append([recording])
        prompts.export_paths.append(output)

        window.start_screen.gameplay_button.click()
        panel = window.editor_screen.highlights_panel
        qtbot.waitUntil(lambda: panel.list.count() > 0, timeout=WAIT_MS)
        window.framing.stage.stack_button.click()  # webcam (azul) em cima, jogo embaixo
        panel.list.item(0).setCheckState(Qt.CheckState.Checked)
        panel.clip_button.click()
        qtbot.waitUntil(lambda: output.is_file() and window._export_task is None,
                        timeout=WAIT_MS)  # fmt: skip

        assert prompts.suggested_export_paths == [tmp_path / "Minha live - clipe.mp4"]
        project = window.workspace.document.project
        assert project.captions
        assert next(project.timeline.clips()).stack is not None
        assert color_name(rgb_at(binaries, output, 5, 536, 300)) == "azul"
        assert color_name(rgb_at(binaries, output, 5, 536, 900)) == "preto"
        probe = json.loads(subprocess.run(
            [str(binaries.ffprobe), "-v", "error", "-of", "json", "-show_streams", str(output)],
            check=True, capture_output=True, timeout=60,
        ).stdout)  # fmt: skip
        video = next(s for s in probe["streams"] if s["codec_type"] == "video")
        assert (video["width"], video["height"]) == (1080, 1920)
        cue = context.export.prepare(project, output)[0].captions[0]
        frames, _ = gray_frames(binaries, output, 1080, 1920)
        assert lit(frames[(cue.start + cue.end) // 2]) > 0
    finally:
        for manager in managers:
            manager.shutdown(wait=True, timeout=10)
