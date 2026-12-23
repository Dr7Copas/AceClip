"""Fechamento da Fase 4: do cartão ao arquivo final, passando por edição, desfazer, salvar,
reabrir e exportar, com os serviços reais do app (FFprobe, Whisper, FFmpeg/libass).

Gravação sintética com fala inventada; pulado sem FFmpeg, modelo ou voz pt-BR.
"""

import json
import os
import subprocess

import pytest
from PySide6.QtCore import Qt
from tests.integration.test_captions_render_real import gray_frames, lit
from tests.integration.test_transcription_real import FALA, binaries, speech

from app.application.ports import CloseDecision
from app.core.bootstrap import bootstrap_runtime
from app.domain.timeline import TrackKind, cover_zoom
from app.infrastructure.filesystem import APP_HOME_ENV
from app.ui.main_window import MainWindow

__all__ = ["binaries"]

pytestmark = pytest.mark.integration
WAIT_MS = 180_000
EDITED = "QUE JOGADA,\nPESSOAL!"


def make_recording(binaries, folder):
    wav = speech(folder, FALA)
    recording = folder / "Minha live.mp4"
    subprocess.run(
        [str(binaries.ffmpeg), "-v", "error", "-y",
         "-f", "lavfi", "-i", "color=black:s=640x360:r=30:d=20",
         "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo:d=5", "-i", str(wav),
         "-filter_complex", "[1][2]concat=n=2:v=0:a=1,apad[a]", "-map", "0:v",
         "-map", "[a]", "-t", "20", "-c:v", "libx264", "-pix_fmt", "yuv420p",
         "-c:a", "aac", str(recording)],
        check=True, capture_output=True, timeout=120,
    )  # fmt: skip
    return recording


def test_card_edit_undo_save_reopen_and_export(
    binaries, qtbot, tmp_path, prompts, preview_player, isolated_logging
):
    context = bootstrap_runtime({**os.environ, APP_HOME_ENV: str(tmp_path / "home")})
    managers = (context.tasks, context.thumbnail_tasks, context.visual_tasks,
                context.analysis_tasks, context.export_tasks, context.model_tasks)  # fmt: skip
    try:
        if not context.highlights.available:
            pytest.skip("transcrição indisponível (FFmpeg sem whisper ou modelo ausente)")
        recording = make_recording(binaries, tmp_path)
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
        workspace = window.workspace

        # 1. cartão → análise → clipe (a exportação aberta no fim é fechada por enquanto)
        prompts.media_paths.append([recording])
        prompts.export_paths.append(None)
        window.start_screen.gameplay_button.click()
        highlights = window.editor_screen.highlights_panel
        qtbot.waitUntil(lambda: highlights.list.count() > 0, timeout=WAIT_MS)
        highlights.list.item(0).setCheckState(Qt.CheckState.Checked)
        highlights.clip_button.click()
        qtbot.waitUntil(lambda: bool(prompts.suggested_export_paths), timeout=WAIT_MS)

        # 2. editar o texto e o fim da primeira legenda na aba Legendas
        captions = window.editor_screen.captions_panel
        assert captions.list.count() > 0
        captions.list.setCurrentRow(0)
        first = captions.current()
        captions.text_edit.setPlainText(EDITED)
        captions.end_spin.setValue(captions.end_spin.value() + 0.5)
        captions.apply_button.click()
        edited = next(c for c in workspace.document.project.captions
                      if c.caption_id == first.caption.caption_id)  # fmt: skip
        assert edited.text == EDITED and edited.end_ms > first.caption.end_ms

        # 3. desfazer e refazer o ajuste de tempo
        assert workspace.history.undo_label == "ajustar tempo da legenda"
        after = workspace.document.project.captions
        workspace.undo()
        undone = next(c for c in workspace.document.project.captions
                      if c.caption_id == edited.caption_id)  # fmt: skip
        assert undone.text == EDITED and undone.end_ms == first.caption.end_ms
        workspace.redo()
        assert workspace.document.project.captions == after

        # 4. salvar, fechar e reabrir
        saved = tmp_path / "projeto" / "Minha live.aceclip"
        saved.parent.mkdir()
        prompts.save_paths.append(saved)
        assert workspace.save_as()
        assert workspace.close_project()
        assert workspace.document is None
        prompts.open_paths.append(saved)
        assert workspace.open_project()
        project = workspace.document.project
        assert json.loads(saved.read_text(encoding="utf-8"))["format_version"] == 12
        assert (project.resolution.width, project.resolution.height) == (1080, 1920)
        source = project.media[0]
        expected_zoom = cover_zoom(*source.info.video.display_size, 1080, 1920)
        assert all(c.zoom.base == expected_zoom for c in project.timeline.clips()
                   if c.kind is TrackKind.VIDEO)  # fmt: skip
        reopened = next(c for c in project.captions if c.caption_id == edited.caption_id)
        assert reopened == edited

        # 5. exportar o projeto reaberto
        output = tmp_path / "saida" / "clipe final.mp4"
        output.parent.mkdir()
        prompts.export_paths.append(output)
        window.export_video()
        qtbot.waitUntil(lambda: output.is_file() and window._export_task is None,
                        timeout=WAIT_MS)  # fmt: skip

        plan = context.export.prepare(project, output)[0]
        probe = json.loads(subprocess.run(
            [str(binaries.ffprobe), "-v", "error", "-of", "json", "-count_frames",
             "-show_streams", str(output)],
            check=True, capture_output=True, timeout=120,
        ).stdout)  # fmt: skip
        streams = {s["codec_type"]: s for s in probe["streams"]}
        assert (streams["video"]["width"], streams["video"]["height"]) == (1080, 1920)
        assert int(streams["video"]["nb_read_frames"]) == plan.total_frames
        assert "audio" in streams
        cue = next(c for c in plan.captions if c.text == EDITED)
        frames, _ = gray_frames(binaries, output, 1080, 1920)
        assert lit(frames[cue.start - 1]) == 0 or any(  # outra legenda colada antes
            other.start <= cue.start - 1 < other.end for other in plan.captions if other != cue
        )
        assert lit(frames[(cue.start + cue.end) // 2]) > 0
        assert lit(frames[cue.end - 1]) > 0
    finally:
        for manager in managers:
            manager.shutdown(wait=True, timeout=10)
