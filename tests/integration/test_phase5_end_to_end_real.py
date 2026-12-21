"""Fechamento da Fase 5: do cartão Music Edits ao arquivo final, com os serviços reais do app
(FFprobe, análise de música e exportação pelo FFmpeg) e o diálogo de verdade, preenchido por
um timer. Música e clipes sintéticos.

No arquivo exportado, os cortes da imagem caem nas batidas que se ouvem nele, e o som dos
clipes sai a 25% (−12 dB) embaixo da música.
"""

import array
import json
import math
import os
import subprocess

import pytest
from PySide6.QtCore import QTime, QTimer
from PySide6.QtWidgets import QApplication
from tests.integration.test_music_analysis_real import kicks
from tests.integration.test_render_parts_real import gray_means
from tests.integration.test_render_real import binaries, make

from app.application.ports import CloseDecision
from app.core.bootstrap import bootstrap_runtime
from app.domain.music import BeatCorrection, MontageStyle
from app.domain.timeline import TrackKind
from app.infrastructure.filesystem import APP_HOME_ENV
from app.ui.main_window import MainWindow
from app.ui.music.montage_dialog import MontageDialog

__all__ = ["binaries", "make"]

pytestmark = pytest.mark.integration
WAIT_MS = 180_000
RATE = 48_000
TONE = 1000  # Hz, o som dos clipes ("jogo")
MARK_HZ, MARK_S = 3000, 9.65  # um apito fora das batidas (9,5 e 10,1 s) marca o tempo da música


def pcm(binaries, path, filters):
    raw = subprocess.run(
        [str(binaries.ffmpeg), "-v", "error", "-i", str(path), "-vn", "-ac", "1",
         "-af", filters, "-ar", str(RATE), "-f", "s16le", "-"],
        check=True, capture_output=True, timeout=120,
    ).stdout  # fmt: skip
    return array.array("h", raw)


def envelope(samples, window):
    return [
        math.sqrt(sum(v * v for v in samples[i : i + window]) / window)
        for i in range(0, len(samples) - window, window)
    ]


def onsets(binaries, path):
    """Inícios dos bumbos (graves) no áudio exportado, em segundos."""
    window = RATE // 200  # 5 ms
    levels = envelope(pcm(binaries, path, "lowpass=f=150,lowpass=f=150"), window)
    threshold = max(levels) / 2
    found, last = [], -1.0
    for index in range(1, len(levels)):
        moment = index * window / RATE
        if levels[index - 1] < threshold <= levels[index] and moment - last > 0.2:
            found.append(moment)
            last = moment
    return found


def marked_song(binaries, folder):
    """Bumbos a 100 BPM e um apito curto entre duas batidas: como as batidas se repetem, só
    o apito mostra se a exportação usa o ponto certo da música (o começo do trecho)."""
    plain = folder / "bumbos.wav"
    beats = kicks(plain, bpm=100, seconds=20.0)
    song = folder / "batidas.wav"
    subprocess.run(
        [str(binaries.ffmpeg), "-v", "error", "-y", "-i", str(plain),
         "-f", "lavfi", "-i", f"sine=f={MARK_HZ}:d=0.05",
         "-filter_complex",
         f"[1]volume=0.5,adelay={int(MARK_S * 1000)}:all=1[m];"
         "[0][m]amix=normalize=0:duration=first",
         str(song)],
        check=True, capture_output=True, timeout=120,
    )  # fmt: skip
    plain.unlink()
    return song, beats


def mark_at(binaries, path):
    """Começo do apito no áudio, em segundos."""
    window = RATE // 400  # 2,5 ms
    band = f"bandpass=f={MARK_HZ}:t=q:w=10,bandpass=f={MARK_HZ}:t=q:w=10"
    levels = envelope(pcm(binaries, path, band), window)
    top = max(range(len(levels)), key=levels.__getitem__)
    # o começo perto do pico (estalos de corte do som dos clipes também passam pelo filtro)
    near = range(max(0, top - 40), top + 1)
    return next(i for i in near if levels[i] >= levels[top] / 2) * window / RATE


def tone_level(binaries, path):
    """Nível típico (mediana de janelas de 50 ms) do tom de 1 kHz, em dB."""
    band = f"bandpass=f={TONE}:t=q:w=8,bandpass=f={TONE}:t=q:w=8"
    levels = sorted(envelope(pcm(binaries, path, band), RATE // 20))
    return 20 * math.log10(max(levels[len(levels) // 2], 1e-9))


def close_any_dialog():
    dialog = QApplication.activeModalWidget()
    if dialog is not None:
        dialog.reject()


def fill_dialog(excerpt, style):
    """Responde o diálogo de verdade quando ele abrir (o ``exec`` gira o laço de eventos)."""
    answered = []

    def poll():
        dialog = QApplication.activeModalWidget()
        if not isinstance(dialog, MontageDialog):
            return
        dialog.excerpt_start.setTime(QTime(0, 0).addMSecs(excerpt[0]))
        dialog.excerpt_end.setTime(QTime(0, 0).addMSecs(excerpt[1]))
        dialog.beats_combo.setCurrentIndex(0)  # a cada batida
        dialog.style_combo.setCurrentIndex(list(MontageStyle).index(style))
        answered.append(dialog.request("x"))
        timer.stop()
        dialog.apply_button.click()

    timer = QTimer()
    timer.timeout.connect(poll)
    timer.start(50)
    return timer, answered


def test_card_to_exported_edit_with_variation_undo_save_and_reopen(
    binaries, make, qtbot, tmp_path, prompts, preview_player, isolated_logging
):
    context = bootstrap_runtime({**os.environ, APP_HOME_ENV: str(tmp_path / "home")})
    managers = (context.tasks, context.thumbnail_tasks, context.visual_tasks,
                context.analysis_tasks, context.export_tasks, context.model_tasks)  # fmt: skip
    safety = QTimer()
    safety.setSingleShot(True)
    driver = None
    try:
        if not context.music.available:
            pytest.skip("análise de música indisponível (sem FFmpeg)")
        song, true_beats = marked_song(binaries, tmp_path)
        # som estéreo, como nas gravações (medido pela mistura para mono, um tom mono e o
        # mesmo tom gerado em estéreo pelo FFmpeg diferem 3 dB: o nível comparado é o estéreo)
        clips = [
            make(f"{color}.mp4", "-f", "lavfi", "-i", f"color={color}:s=160x90:d=10:r=30",
                 "-f", "lavfi", "-i", f"sine=f={TONE}:d=10", "-ac", "2", "-c:v", "libx264",
                 "-pix_fmt", "yuv420p", "-c:a", "aac")
            for color in ("black", "gray", "white")
        ]  # fmt: skip
        window = MainWindow(
            context.projects, context.recent_projects, context.settings, context.tasks,
            context.media_import, prompts=prompts, preview_player=preview_player,
            export=context.export, export_tasks=context.export_tasks, music=context.music,
        )  # fmt: skip
        qtbot.addWidget(window, before_close_func=lambda _w: setattr(
            prompts, "default_unsaved_answer", CloseDecision.DISCARD))  # fmt: skip
        workspace = window.workspace
        panel = window.editor_screen.media_panel

        def timeline():
            return workspace.document.project.timeline

        def cuts():
            return [c for c in timeline().clips() if c.kind is TrackKind.VIDEO]

        # 1. cartão (vertical) → análise real → diálogo de verdade → montagem
        # se o diálogo não for respondido, ele é fechado em vez de travar a suíte
        safety.timeout.connect(close_any_dialog)
        safety.start(WAIT_MS)
        driver, answered = fill_dialog((2_000, 14_000), MontageStyle.IMPACT)
        prompts.media_paths += [[song], clips]
        window.start_screen.music_button.click()
        qtbot.waitUntil(lambda: workspace.document is not None and bool(cuts()),
                        timeout=WAIT_MS)  # fmt: skip
        assert answered and answered[0].style is MontageStyle.IMPACT
        project = workspace.document.project
        assert (project.resolution.width, project.resolution.height) == (1080, 1920)
        first = {c.clip_id for c in timeline().clips()}
        assert any(c.transition_out for c in cuts()) and all(c.zoom.keyframes for c in cuts()[1:])

        # 2. nova variação; desfazer volta à primeira; o fluxo são dois passos de desfazer
        panel.variation_action.trigger()
        assert {c.clip_id for c in timeline().clips()} != first
        workspace.undo()
        assert {c.clip_id for c in timeline().clips()} == first
        workspace.undo()
        workspace.undo()
        assert not timeline().has_clips
        workspace.redo()
        workspace.redo()
        assert {c.clip_id for c in timeline().clips()} == first

        # 3. ajustar batidas (deslocamento pequeno, só para conferir que é guardado)
        media = workspace.document.project.media_by_id
        music_id = next(c.media_id for c in timeline().clips() if media[c.media_id].path == song)
        window.beats._ask = lambda *args: BeatCorrection(music_id, offset_ms=20)
        assert window.beats.adjust(music_id)

        # 4. salvar, fechar e reabrir
        saved = tmp_path / "projeto" / "edit.aceclip"
        saved.parent.mkdir()
        prompts.save_paths.append(saved)
        assert workspace.save_as()
        before = timeline()
        assert workspace.close_project()
        prompts.open_paths.append(saved)
        assert workspace.open_project()
        assert json.loads(saved.read_text(encoding="utf-8"))["format_version"] == 6
        project = workspace.document.project
        assert project.timeline == before  # cortes, zoom pulsando e fades preservados
        assert project.beat_correction(music_id) == BeatCorrection(music_id, offset_ms=20)
        assert music_id in window.music.maps and window.music.task is None  # mapa do cache
        assert not panel.variation_action.isEnabled()  # a variação vale só na sessão

        # 5. exportar o projeto reaberto
        output = tmp_path / "saida" / "edit final.mp4"
        output.parent.mkdir()
        prompts.export_paths.append(output)
        window.export_video()
        qtbot.waitUntil(lambda: output.is_file() and window._export_task is None,
                        timeout=WAIT_MS)  # fmt: skip

        song_clip = next(c for c in project.timeline.clips() if c.media_id == music_id)
        probe = json.loads(subprocess.run(
            [str(binaries.ffprobe), "-v", "error", "-of", "json", "-count_frames",
             "-show_streams", str(output)],
            check=True, capture_output=True, timeout=120,
        ).stdout)  # fmt: skip
        streams = {s["codec_type"]: s for s in probe["streams"]}
        assert (streams["video"]["width"], streams["video"]["height"]) == (1080, 1920)
        assert int(streams["video"]["nb_read_frames"]) == song_clip.duration

        # o som exportado começa no começo do trecho (o apito chega no tempo certo)
        start_s = float(song_clip.source_in)
        assert min(abs(start_s - t) for t in true_beats) < 0.05  # o apito não confundiu a análise
        assert abs(mark_at(binaries, output) - (MARK_S - start_s)) <= 0.01
        assert abs(mark_at(binaries, song) - MARK_S) <= 0.01

        # a imagem troca onde se ouve um bumbo, no próprio arquivo
        heard = onsets(binaries, output)
        means = gray_means(binaries, output)
        faded = {c.end for c in project.timeline.clips() if c.transition_out}
        starts = sorted({c.start for c in cuts()})[1:]
        assert len(starts) >= 15
        for cut in starts:
            assert min(abs(cut / 30 - t) for t in heard) <= 0.045, cut  # ~1 quadro
            if cut not in faded:
                assert abs(means[cut] - means[cut - 1]) > 40

        # o som dos clipes a 25% (−12 dB) embaixo da música
        drop = tone_level(binaries, output) - tone_level(binaries, clips[0])
        assert -14.5 <= drop <= -9.5, drop
    finally:
        safety.stop()  # nenhum timer deste teste sobrevive a ele
        if driver is not None:
            driver.stop()
        for manager in managers:
            manager.shutdown(wait=True, timeout=10)
