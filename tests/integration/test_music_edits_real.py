"""Fluxo Music Edits de verdade, pela janela: leitura de mídia, análise da música e
exportação reais; só os seletores de arquivo e a resposta do diálogo são simulados."""

import pytest
from tests.integration.test_music_analysis_real import kicks
from tests.integration.test_render_parts_real import gray_means
from tests.integration.test_render_real import binaries, make

from app.application.ports import CloseDecision
from app.application.task_manager import TaskManager
from app.application.use_cases import (
    ExportService,
    MediaImporter,
    MontageRequest,
    MusicAnalysis,
    ProjectUseCases,
    RecentProjectsUseCases,
    SettingsUseCases,
)
from app.application.use_cases.music_edits import Excerpt
from app.domain.project import FrameRate
from app.domain.timeline import TrackKind
from app.infrastructure.ffmpeg import FFmpegMusicAnalyzer, FFmpegRenderer, FFprobeMediaProber
from app.infrastructure.preferences import JsonPreferencesStore
from app.infrastructure.project_files import JsonProjectRepository
from app.ui.main_window import MainWindow

__all__ = ["binaries", "make"]

pytestmark = [pytest.mark.integration, pytest.mark.ui]
WAIT_MS = 120_000


def test_card_to_exported_edit_cut_on_the_beats(
    qtbot, binaries, make, tmp_path, prompts, preview_player
):
    song = tmp_path / "batidas.wav"
    true_beats = kicks(song, bpm=100, seconds=14.0)
    clips = [
        make(
            f"{color}.mp4",
            "-f",
            "lavfi",
            "-i",
            f"color={color}:s=160x90:d=8:r=30",
            "-f",
            "lavfi",
            "-i",
            "sine=f=1000:d=8",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
        )
        for color in ("black", "gray", "white")
    ]
    store = JsonPreferencesStore(tmp_path / "config")
    settings = SettingsUseCases(store)
    assert settings.current.new_project_frame_rate == FrameRate.FPS_30  # o padrão
    tasks = TaskManager()
    window = MainWindow(
        ProjectUseCases(JsonProjectRepository(), settings=lambda: settings.current),
        RecentProjectsUseCases(store, limit=lambda: 5),
        settings,
        tasks,
        MediaImporter(FFprobeMediaProber(binaries.ffprobe)),
        prompts=prompts,
        ask_new_project=lambda *_: pytest.fail("o fluxo não abre o diálogo de projeto"),
        preview_player=preview_player,
        music=MusicAnalysis(FFmpegMusicAnalyzer(binaries.ffmpeg, tmp_path / "cache")),
        export=ExportService(FFmpegRenderer(binaries.ffmpeg)),
        export_tasks=tasks,
    )
    qtbot.addWidget(window, before_close_func=lambda _w: setattr(
        prompts, "default_unsaved_answer", CloseDecision.DISCARD))  # fmt: skip
    asked = []

    def ask(music_id, name, choices, fill, song_ms, parent):
        asked.append(song_ms)
        request = MontageRequest(music_id, tuple(m for m, _ in choices), 1, fill=fill)
        return request, Excerpt(2_100, 11_000)  # um "Short" de ~9 s

    window.music_edits._ask = ask
    prompts.media_paths += [[song], clips]
    window.start_screen.music_button.click()

    def built():
        document = window.workspace.document
        return document is not None and any(
            c.kind is TrackKind.VIDEO for c in document.project.timeline.clips()
        )

    qtbot.waitUntil(built, timeout=WAIT_MS)
    project = window.workspace.document.project
    song_clip = next(
        c
        for c in project.timeline.clips()
        if c.kind is TrackKind.AUDIO and project.media_by_id[c.media_id].path == song
    )
    start_s = float(song_clip.source_in)
    assert min(abs(start_s - t) for t in true_beats) < 0.05  # o trecho começa numa batida

    output = tmp_path / "edit.mp4"
    prompts.export_paths.append(output)
    window.export_video()
    qtbot.waitUntil(lambda: output.exists() and window.exporter.task is None, timeout=WAIT_MS)

    means = gray_means(binaries, output)
    cuts = sorted({c.start for c in project.timeline.clips() if c.kind is TrackKind.VIDEO})[1:]
    assert len(cuts) >= 10 and len(means) == song_clip.duration
    for cut in cuts:
        moment = start_s + cut / 30
        assert min(abs(moment - t) for t in true_beats) * 30 <= 1.5  # cortou numa batida
        assert abs(means[cut] - means[cut - 1]) > 40  # e a imagem troca ali
    prompts.default_unsaved_answer = CloseDecision.DISCARD
    assert window.workspace.close_project()
    tasks.shutdown(wait=True, timeout=5)
