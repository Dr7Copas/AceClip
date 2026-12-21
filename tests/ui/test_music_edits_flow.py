"""Fluxo Music Edits na janela: cartão → música e clipes → análise → trecho e montagem."""

from fractions import Fraction

import pytest
from tests.ui.test_main_window import FakeEngine
from tests.ui.test_music_analysis_ui import WAIT_MS, FakeAnalyzer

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
from app.domain.music import MusicMap
from app.domain.project import Resolution
from app.domain.timeline import TrackKind
from app.infrastructure.preferences import JsonPreferencesStore
from app.infrastructure.project_files import JsonProjectRepository
from app.ui.main_window import MainWindow
from app.ui.music.flow import CANCELLED, CLIPS_TITLE, READY, SONG_TITLE

pytestmark = pytest.mark.ui
SHORT = Excerpt(10_120, 40_000)
SONG = MusicMap(75_000, 120.0, tuple(range(500, 75_000, 500)), (-9.0,) * 149, ())


class SongAnalyzer(FakeAnalyzer):
    def analyze(self, source, on_progress=None, check_cancelled=None):
        super().analyze(source, on_progress, check_cancelled)
        return SONG


@pytest.fixture
def make_window(qtbot, tmp_path, prober, prompts, preview_player):
    managers = []

    def make(music):
        store = JsonPreferencesStore(tmp_path / "config")
        settings = SettingsUseCases(store)
        tasks = TaskManager()
        managers.append(tasks)
        window = MainWindow(
            ProjectUseCases(JsonProjectRepository(), settings=lambda: settings.current),
            RecentProjectsUseCases(store, limit=lambda: 5),
            settings,
            tasks,
            MediaImporter(prober),
            prompts=prompts,
            ask_new_project=lambda *_: pytest.fail("o fluxo não abre o diálogo de projeto"),
            preview_player=preview_player,
            music=music,
            export=ExportService(FakeEngine()),
            export_tasks=tasks,
        )
        qtbot.addWidget(
            window,
            before_close_func=lambda _w: setattr(
                prompts, "default_unsaved_answer", CloseDecision.DISCARD
            ),
        )
        return window

    yield make
    for manager in managers:
        manager.shutdown(wait=True, timeout=5)


def choose(prompts, tmp_path):
    prompts.media_paths += [[tmp_path / "musica.mp3"], [tmp_path / "a.mp4", tmp_path / "b.mp4"]]


def answer(asked, excerpt=SHORT):
    def ask(music_id, song, clips, fill, song_ms, parent):
        asked.append((song, [name for _, name in clips], fill, song_ms))
        return MontageRequest(music_id, tuple(m for m, _ in clips), 2, fill=fill), excerpt

    return ask


def montage_done(window):
    document = window.workspace.document
    return document is not None and any(
        c.kind is TrackKind.VIDEO for c in document.project.timeline.clips()
    )


def test_vertical_edit_from_song_and_clips(make_window, qtbot, prompts, tmp_path):
    analyzer = SongAnalyzer()
    window = make_window(MusicAnalysis(analyzer))
    asked = []
    window.music_edits._ask = answer(asked)
    choose(prompts, tmp_path)
    window.start_screen.music_button.click()
    qtbot.waitUntil(lambda: montage_done(window), timeout=WAIT_MS)

    project = window.workspace.document.project
    assert prompts.media_titles == [SONG_TITLE, CLIPS_TITLE]
    assert project.name == "musica - edit" and project.resolution == Resolution(1080, 1920)
    assert analyzer.calls == ["musica.mp3"]
    assert asked == [("musica.mp3", ["a.mp4", "b.mp4"], True, 75_000)]
    song = [c for c in project.timeline.clips() if c.kind is TrackKind.AUDIO
            and project.media_by_id[c.media_id].info.video is None]  # fmt: skip
    assert len(song) == 1 and song[0].start == 0
    assert song[0].source_in == Fraction(10)  # o começo caiu na batida de 10 s
    cuts = [c for c in project.timeline.clips() if c.kind is TrackKind.VIDEO]
    assert cuts[0].start == 0 and max(c.end for c in cuts) == song[0].end
    assert all(c.zoom.base > 100 for c in cuts)  # 16:9 preenchendo a tela vertical
    status = window.editor_screen.media_panel.status_label.text()
    assert status.endswith(READY) and "Montagem com" in status
    assert window.editor_screen.media_panel.variation_action.isEnabled()


def test_horizontal_and_cached_song_skip_the_analysis(make_window, qtbot, prompts, tmp_path):
    analyzer = SongAnalyzer()
    analyzer.stored["musica.mp3"] = SONG
    window = make_window(MusicAnalysis(analyzer))
    window.music_edits._ask = answer([], Excerpt(0, 75_000))
    window.start_screen.music_format.setCurrentIndex(1)
    choose(prompts, tmp_path)
    window.start_screen.music_button.click()
    qtbot.waitUntil(lambda: montage_done(window), timeout=WAIT_MS)
    assert window.workspace.document.project.resolution == Resolution(1920, 1080)
    assert analyzer.calls == []  # o mapa veio do cache


def test_cancelling_the_choosers_creates_nothing(make_window, prompts, tmp_path):
    window = make_window(MusicAnalysis(SongAnalyzer()))
    prompts.media_paths += [[]]
    assert not window.music_edits.start()
    prompts.media_paths += [[tmp_path / "musica.mp3"], []]
    assert not window.music_edits.start()
    assert window.workspace.document is None


def test_cancelling_the_dialog_keeps_the_media_and_explains(make_window, qtbot, prompts, tmp_path):
    window = make_window(MusicAnalysis(SongAnalyzer()))
    window.music_edits._ask = lambda *args: None
    choose(prompts, tmp_path)
    window.start_screen.music_button.click()
    panel = window.editor_screen.media_panel
    qtbot.waitUntil(lambda: panel.status_label.text() == CANCELLED, timeout=WAIT_MS)
    project = window.workspace.document.project
    assert len(project.media) == 3 and not project.timeline.has_clips


def test_a_failed_analysis_stops_and_a_later_one_asks_nothing(
    make_window, qtbot, prompts, tmp_path
):
    analyzer = SongAnalyzer(error="sem batidas")
    window = make_window(MusicAnalysis(analyzer))
    window.music_edits._ask = lambda *args: pytest.fail("não deveria perguntar")
    choose(prompts, tmp_path)
    window.start_screen.music_button.click()
    qtbot.waitUntil(lambda: bool(analyzer.calls) and window.music.task is None, timeout=WAIT_MS)
    analyzer.error = None
    panel = window.editor_screen.media_panel
    panel.media_list.setCurrentRow(0)
    window.music.analyze(panel.selected_media_id())
    qtbot.waitUntil(lambda: window.music.task is None, timeout=WAIT_MS)
    qtbot.wait(50)  # o diálogo seria aberto no próximo giro do laço de eventos
    assert window.music_edits._waiting is None


def test_card_is_disabled_with_the_reason(make_window):
    window = make_window(MusicAnalysis(None, "Análise de música desabilitada: sem FFmpeg"))
    assert not window.start_screen.music_button.isEnabled()
    assert "sem FFmpeg" in window.start_screen.music_reason.text()


def test_export_suggests_the_media_folder_for_the_new_project(
    make_window, qtbot, prompts, tmp_path
):
    window = make_window(MusicAnalysis(SongAnalyzer()))
    window.music_edits._ask = answer([])
    choose(prompts, tmp_path)
    window.start_screen.music_button.click()
    qtbot.waitUntil(lambda: montage_done(window), timeout=WAIT_MS)
    prompts.export_paths.append(None)
    window.export_video()
    assert prompts.suggested_export_paths == [tmp_path / "musica - edit.mp4"]


def test_a_song_without_beats_is_explained_before_asking(make_window, qtbot, prompts, tmp_path):
    from app.application.use_cases.music_edits import NO_BEATS_FOUND

    class Silent(FakeAnalyzer):
        def analyze(self, source, on_progress=None, check_cancelled=None):
            super().analyze(source, on_progress, check_cancelled)
            return MusicMap(75_000, 0.0, (), (), ())

    window = make_window(MusicAnalysis(Silent()))
    window.music_edits._ask = lambda *args: pytest.fail("não deveria perguntar")
    choose(prompts, tmp_path)
    window.start_screen.music_button.click()
    panel = window.editor_screen.media_panel
    qtbot.waitUntil(lambda: panel.status_label.text() == NO_BEATS_FOUND, timeout=WAIT_MS)
    assert not window.workspace.document.project.timeline.has_clips


def test_waits_for_an_analysis_already_running(make_window, qtbot, prompts, tmp_path):
    import threading

    analyzer = SongAnalyzer()
    window = make_window(MusicAnalysis(analyzer))
    window.music_edits._ask = answer([])
    choose(prompts, tmp_path)
    analyzer.gate = threading.Event()  # a análise do edit fica presa...
    real_analyze = window.music.analyze
    started = []

    def busy_first(media_id):  # ...mas antes há outra análise ocupando a fila
        if not started:
            started.append(media_id)
            return False
        return real_analyze(media_id)

    window.music.analyze = busy_first
    window.start_screen.music_button.click()
    panel = window.editor_screen.media_panel
    qtbot.waitUntil(lambda: "Esperando a análise" in panel.status_label.text(), timeout=WAIT_MS)
    analyzer.gate = None
    window.music.ended.emit()  # a análise que estava na frente terminou
    qtbot.waitUntil(lambda: montage_done(window), timeout=WAIT_MS)


def test_export_never_suggests_an_original_file(make_window, qtbot, prompts, tmp_path):
    window = make_window(MusicAnalysis(SongAnalyzer()))
    window.music_edits._ask = answer([])
    prompts.media_paths += [[tmp_path / "musica.mp3"], [tmp_path / "musica - edit.mp4"]]
    window.start_screen.music_button.click()
    qtbot.waitUntil(lambda: montage_done(window), timeout=WAIT_MS)
    prompts.export_paths.append(None)
    window.export_video()
    assert prompts.suggested_export_paths == [tmp_path / "musica - edit (exportado).mp4"]


def test_flow_with_the_option_ticked_waits_for_the_reading(make_window, qtbot, prompts, tmp_path):
    from dataclasses import replace

    from tests.ui.test_montage_ui import FakeFootage

    from app.application.use_cases import FootageAnalysis
    from app.domain.footage import FootageMap
    from app.ui.music.flow import READY

    window = make_window(MusicAnalysis(SongAnalyzer()))
    fake = FakeFootage(FootageMap(10.0, dark=((2.0, 4.0),)))
    window.montage._footage = FootageAnalysis(fake)
    plain = answer([])

    def ask(*args):
        request, excerpt = plain(*args)
        return replace(request, avoid_bad=True), excerpt

    window.music_edits._ask = ask
    choose(prompts, tmp_path)
    window.start_screen.music_button.click()
    panel = window.editor_screen.media_panel
    qtbot.waitUntil(lambda: montage_done(window), timeout=WAIT_MS)
    qtbot.waitUntil(lambda: READY in panel.status_label.text(), timeout=WAIT_MS)
    assert "Evitados" in panel.status_label.text() and len(fake.calls) == 2
