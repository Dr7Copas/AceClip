"""Fechamento da Fase 7: os recursos da fase juntos, com os serviços reais do app (FFprobe,
FFmpeg, placa de vídeo se houver, pastas do app isoladas). Clipes sintéticos.

O app abre depois de uma queda: apaga a sobra de uma exportação interrompida e oferece a
cópia de recuperação. Recuperar, editar (a cópia é atualizada), salvar em background (a
cópia sai), exportar pela placa e, com a caixa desmarcada, pelo processador, limpar o cache
e fechar: nada fica para trás.
"""

import json
import os
import subprocess

import pytest
from tests.conftest import finish_io
from tests.integration.test_render_real import binaries, make

from app.application.commands.timeline import AddMediaToTimeline
from app.application.ports import CloseDecision
from app.core.application import start_leftover_cleanup
from app.core.bootstrap import bootstrap_runtime
from app.domain.frame_rate import FrameRate
from app.domain.project import AceClipProject, Resolution
from app.infrastructure.ffmpeg.encoders import NVENC
from app.infrastructure.filesystem import APP_HOME_ENV
from app.infrastructure.project_files.recovery import FileRecoveryStore
from app.ui.cache_controller import ClearChoice
from app.ui.main_window import MainWindow
from app.ui.recovery_controller import RecoveryChoice

__all__ = ["binaries", "make"]

pytestmark = pytest.mark.integration
WAIT_MS = 180_000
W, H = 640, 360
GONE = 2**22 + 7  # número de processo que não existe: o AceClip que caiu


def frames_and_codec(binaries, video):
    out = subprocess.run(
        [str(binaries.ffprobe), "-v", "error", "-count_frames", "-select_streams", "v",
         "-show_entries", "stream=nb_read_frames,codec_name,color_range", "-of", "json",
         str(video)],
        check=True, capture_output=True, timeout=120,
    ).stdout  # fmt: skip
    (stream,) = json.loads(out)["streams"]
    return int(stream["nb_read_frames"]), stream["codec_name"], stream.get("color_range")


def crashed_session(context, tmp_path):
    """O que um AceClip derrubado no meio deixa: a cópia de um projeto não salvo e uma
    exportação anotada pela metade ao lado do destino."""
    folder = context.recovery._folder
    store = FileRecoveryStore(folder)
    project = AceClipProject.create("Antes da queda", frame_rate=FrameRate.FPS_30,
                                    resolution=Resolution(W, H))  # fmt: skip
    store.write(store.snapshot(project, None, None))
    meta = next(folder.glob("*.json"))
    meta.write_text(json.dumps({**json.loads(meta.read_text("utf-8")), "pid": GONE}), "utf-8")
    exports = tmp_path / "saida"
    exports.mkdir()
    work = exports / ".aceclip-render-metade"
    work.mkdir()
    (work / "video0000.mp4").write_bytes(b"x" * 1000)
    context.render_journal.begin([work])
    entries = context.render_journal.entries()
    context.render_journal.replace([{**entries[0], "pid": GONE}])
    return exports, work


def test_phase7_recover_save_export_clean_and_close(
    binaries, make, qtbot, tmp_path, prompts, preview_player, isolated_logging
):
    context = bootstrap_runtime({**os.environ, APP_HOME_ENV: str(tmp_path / "home")})
    managers = (context.tasks, context.thumbnail_tasks, context.visual_tasks,
                context.analysis_tasks, context.export_tasks, context.model_tasks)  # fmt: skip
    try:
        exports, leftover = crashed_session(context, tmp_path)
        clips = [
            make(f"{name}.mp4", "-f", "lavfi", "-i", "testsrc2=s=320x180:d=2:r=30",
                 "-f", "lavfi", "-i", "sine=f=440:d=2", "-c:v", "libx264",
                 "-pix_fmt", "yuv420p", "-c:a", "aac")
            for name in ("a", "b")
        ]  # fmt: skip
        offered, cleared = [], []

        def ask_recovery(entry, parent):
            offered.append(entry.name)
            return RecoveryChoice.RECOVER

        def ask_clear(usage, parent):
            cleared.append(usage)
            return ClearChoice.EVERYTHING

        window = MainWindow(
            context.projects, context.recent_projects, context.settings, context.tasks,
            context.media_import, prompts=prompts, preview_player=preview_player,
            thumbnails=context.thumbnails, thumbnail_tasks=context.thumbnail_tasks,
            waveforms=context.waveforms, visual_tasks=context.visual_tasks,
            export=context.export, export_tasks=context.export_tasks,
            stills_folder=context.paths.cache_dir / "preview_frames",
            cache=context.cache, ask_clear_cache=ask_clear,
            recovery=context.recovery, ask_recovery=ask_recovery,
        )  # fmt: skip
        qtbot.addWidget(window, before_close_func=lambda _w: setattr(
            prompts, "default_unsaved_answer", CloseDecision.DISCARD))  # fmt: skip
        workspace = window.workspace
        recovery_dir = context.recovery._folder

        # 1. abrir o app: a sobra sai em background e a cópia é oferecida
        start_leftover_cleanup(context)
        window.recovery.offer()
        qtbot.waitUntil(lambda: bool(offered) and not leftover.exists(), timeout=WAIT_MS)
        assert offered == ["Antes da queda"] and list(exports.iterdir()) == []
        document = workspace.document
        assert document.display_name == "Antes da queda" and document.has_unsaved_changes

        # 2. editar: o relógio atualiza a cópia desta sessão (a da queda já saiu)
        done = []
        assert window.import_paths(clips, done.append)
        qtbot.waitUntil(lambda: bool(done), timeout=WAIT_MS)
        project = document.project
        for number, source in enumerate(project.media):
            workspace.run_timeline(AddMediaToTimeline(source.media_id, start=number * 60))
        window.recovery.tick()
        qtbot.waitUntil(lambda: window._runner.pending_count == 0, timeout=WAIT_MS)
        (copy,) = recovery_dir.glob("*.aceclip")
        assert len(json.loads(copy.read_text("utf-8"))["media"]) == 2

        # 3. salvar em background: a cópia sai
        saved = tmp_path / "projeto" / "fase7.aceclip"
        saved.parent.mkdir()
        prompts.save_paths.append(saved)
        window.save_action.trigger()
        assert window.io.busy
        finish_io(window)
        assert saved.is_file() and not document.has_unsaved_changes
        assert list(recovery_dir.iterdir()) == []

        # 4. exportar no Automático (placa, se ela codificar) e com a caixa desmarcada
        card = context.export._engine.encoder_for(type("P", (), {"width": W, "height": H}))
        expected = "pela placa de vídeo" if card is NVENC else "pelo processador"
        for name, gpu, how in (("auto", True, expected), ("cpu", False, "pelo processador")):
            context.settings.update(export_with_gpu=gpu)
            output = exports / f"{name}.mp4"
            prompts.export_paths.append(output)
            window.export_video()
            qtbot.waitUntil(lambda o=output: o.is_file() and window._export_task is None,
                            timeout=WAIT_MS)  # fmt: skip
            assert window.statusBar().currentMessage() == f"Vídeo exportado {how}: {output}"
            assert frames_and_codec(binaries, output) == (120, "h264", "tv")
        assert sorted(p.name for p in exports.iterdir()) == ["auto.mp4", "cpu.mp4"]

        # 5. limpar o cache (tudo): miniaturas e ondas saem; a pasta de dados não
        window.clear_cache_action.trigger()
        qtbot.waitUntil(lambda: bool(cleared) and window._runner.pending_count == 0,
                        timeout=WAIT_MS)  # fmt: skip
        assert cleared[0].quick > 0
        assert context.cache.usage().quick == context.cache.usage().slow == 0
        assert window.statusBar().currentMessage().startswith("Cache limpo:")

        # 6. fechar normalmente: nada de cópia, registro de exportação ou sobra
        window.close()
        assert list(recovery_dir.iterdir()) == []
        assert context.render_journal.entries() == []
        assert not [p for p in exports.iterdir() if p.name.startswith(".")]
    finally:
        for manager in managers:
            manager.shutdown(wait=True, timeout=10)
