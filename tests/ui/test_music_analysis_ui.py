"""Analisar música pela lista de mídia: em background, com progresso, cancelamento e erro."""

import threading

import pytest

from app.application.ports import CloseDecision
from app.application.task_manager import TaskManager
from app.application.use_cases import (
    MediaImporter,
    MusicAnalysis,
    ProjectUseCases,
    RecentProjectsUseCases,
    SettingsUseCases,
)
from app.domain.music import MusicAnalysisError, MusicMap
from app.domain.project import FrameRate, Resolution
from app.infrastructure.preferences import JsonPreferencesStore
from app.infrastructure.project_files import JsonProjectRepository
from app.ui.dialogs import NewProjectRequest
from app.ui.main_window import MainWindow
from app.ui.music.controller import describe

pytestmark = pytest.mark.ui
WAIT_MS = 5000
MAP = MusicMap(4000, 120.0, (500, 1000, 1500), (-10.0, -9.0, -8.0), ((2000, 120.0),))


class FakeAnalyzer:
    def __init__(self, error=None):
        self.error = error
        self.gate: threading.Event | None = None
        self.calls = []
        self.stored = {}  # nome do arquivo -> mapa "em cache"

    def cached(self, source):
        return self.stored.get(source.path.name)

    def analyze(self, source, on_progress=None, check_cancelled=None):
        self.calls.append(source.path.name)
        on_progress(0.5)
        while self.gate is not None and not self.gate.wait(0.01):
            check_cancelled()
        if self.error:
            raise MusicAnalysisError(self.error)
        return MAP


@pytest.fixture
def make_window(qtbot, tmp_path, prober, prompts, preview_player):
    managers = []

    def make(music):
        store = JsonPreferencesStore(tmp_path / "config")
        settings = SettingsUseCases(store)
        tasks = TaskManager()
        managers.append(tasks)
        requests = [NewProjectRequest("P", FrameRate.PAL_25, Resolution.HD_720)] * 2
        main = MainWindow(
            ProjectUseCases(JsonProjectRepository(), settings=lambda: settings.current),
            RecentProjectsUseCases(store, limit=lambda: 5),
            settings,
            tasks,
            MediaImporter(prober),
            prompts=prompts,
            ask_new_project=lambda defaults, parent: requests.pop(0),
            preview_player=preview_player,
            music=music,
        )
        qtbot.addWidget(
            main,
            before_close_func=lambda _w: setattr(
                prompts, "default_unsaved_answer", CloseDecision.DISCARD
            ),
        )
        assert main.new_project()
        prompts.media_paths.append([tmp_path / "musica.mp4"])
        main.import_media()
        panel = main.editor_screen.media_panel
        qtbot.waitUntil(lambda: panel.media_list.count() == 1, timeout=WAIT_MS)
        panel.media_list.setCurrentRow(0)
        return main

    yield make
    for manager in managers:
        manager.shutdown(wait=True, timeout=5)


def test_analyzes_the_selected_media_and_shows_tempo(make_window, qtbot):
    fake = FakeAnalyzer()
    window = make_window(MusicAnalysis(fake))
    panel = window.editor_screen.media_panel
    assert panel.analyze_music_action.isEnabled()
    panel.analyze_music_action.trigger()
    qtbot.waitUntil(lambda: window.music.task is None, timeout=WAIT_MS)
    assert fake.calls == ["musica.mp4"]
    assert panel.status_label.text() == "musica.mp4: ~120 BPM · 3 batidas."
    media_id = panel.selected_media_id()
    assert window.music.maps[media_id] == MAP
    assert not panel.music_cancel_button.isVisible()


def test_cancel_and_error_are_reported(make_window, qtbot):
    fake = FakeAnalyzer()
    fake.gate = threading.Event()
    window = make_window(MusicAnalysis(fake))
    panel = window.editor_screen.media_panel
    panel.analyze_music_action.trigger()
    qtbot.waitUntil(lambda: "50%" in panel.status_label.text(), timeout=WAIT_MS)
    assert not panel.analyze_music_action.isEnabled()
    assert not window.music.analyze(panel.selected_media_id())  # uma de cada vez
    panel.music_cancel_button.click()
    qtbot.waitUntil(lambda: window.music.task is None, timeout=WAIT_MS)
    assert panel.status_label.text() == "Análise da música cancelada."
    assert window.music.maps == {}

    fake.gate, fake.error = None, "O FFmpeg não conseguiu analisar este áudio."
    panel.analyze_music_action.trigger()
    qtbot.waitUntil(lambda: window.music.task is None, timeout=WAIT_MS)
    assert panel.status_label.text() == (
        "A análise da música falhou: O FFmpeg não conseguiu analisar este áudio."
    )
    assert panel.analyze_music_action.isEnabled()


def test_unavailable_analysis_disables_the_action(make_window):
    window = make_window(MusicAnalysis(None, "Análise de música desabilitada: sem FFmpeg."))
    action = window.editor_screen.media_panel.analyze_music_action
    assert not action.isEnabled()
    assert action.toolTip() == "Análise de música desabilitada: sem FFmpeg."
    assert not window.music.analyze("qualquer")


def test_closing_the_project_drops_late_results(make_window, qtbot, prompts):
    fake = FakeAnalyzer()
    fake.gate = threading.Event()
    window = make_window(MusicAnalysis(fake))
    panel = window.editor_screen.media_panel
    media_id = panel.selected_media_id()
    panel.analyze_music_action.trigger()
    qtbot.waitUntil(lambda: bool(fake.calls), timeout=WAIT_MS)
    prompts.default_unsaved_answer = CloseDecision.DISCARD
    assert window.workspace.close_project()
    qtbot.waitUntil(lambda: window.music.task is None, timeout=WAIT_MS)
    assert media_id not in window.music.maps


def test_describe_without_beats():
    assert describe("x.mp3", MusicMap(0, 0.0, (), (), ())) == "x.mp3: nenhuma batida encontrada."
