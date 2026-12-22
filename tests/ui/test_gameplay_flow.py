"""Fluxo Gameplay Clips na janela: cartão → gravação → análise → escolha → clipe → exportar."""

import threading

import pytest
from PySide6.QtCore import Qt
from tests.ui.test_captions_panel import SpeakingFinder
from tests.ui.test_highlights_panel import WAIT_MS, hl
from tests.ui.test_main_window import FakeEngine

from app.application.ports import CloseDecision
from app.application.task_manager import TaskManager
from app.application.use_cases import (
    ExportService,
    MediaImporter,
    ProjectUseCases,
    RecentProjectsUseCases,
    SettingsUseCases,
)
from app.domain.timeline import TrackKind
from app.infrastructure.preferences import JsonPreferencesStore
from app.infrastructure.project_files import JsonProjectRepository
from app.ui.main_window import MainWindow

pytestmark = pytest.mark.ui


@pytest.fixture
def make_window(qtbot, tmp_path, prober, prompts, preview_player):
    managers = []

    def make(finder, engine=None):
        store = JsonPreferencesStore(tmp_path / "config")
        settings = SettingsUseCases(store)
        tasks, analysis = TaskManager(), TaskManager(max_workers=1)
        managers.extend((tasks, analysis))
        window = MainWindow(
            ProjectUseCases(JsonProjectRepository(), settings=lambda: settings.current),
            RecentProjectsUseCases(store, limit=lambda: 5),
            settings,
            tasks,
            MediaImporter(prober),
            prompts=prompts,
            ask_new_project=lambda *_: pytest.fail("o fluxo não abre o diálogo de projeto"),
            preview_player=preview_player,
            highlights=finder,
            analysis_tasks=analysis,
            export=ExportService(engine or FakeEngine()),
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


def start(qtbot, window, prompts, path):
    prompts.media_paths.append([path])
    window.start_screen.gameplay_button.click()
    panel = window.editor_screen.highlights_panel
    qtbot.waitUntil(lambda: panel.list.count() > 0 or "Nenhuma" in panel.status_label.text(),
                    timeout=WAIT_MS)  # fmt: skip
    return panel


def test_from_the_start_screen_to_the_export_dialog(qtbot, make_window, prompts, tmp_path):
    finder = SpeakingFinder(found=(hl(2, 8, 90), hl(40, 46, 70), hl(19, 24, 60)))
    window = make_window(finder)
    assert window.start_screen.gameplay_button.isEnabled()
    assert window.start_screen.gameplay_reason.isHidden()

    panel = start(qtbot, window, prompts, tmp_path / "Minha live.mp4")
    project = window.workspace.document.project
    assert project.name == "Minha live"
    assert (project.resolution.width, project.resolution.height) == (1080, 1920)
    assert window.editor_screen.left_tabs.currentWidget() is panel
    assert finder.calls == ["Minha live.mp4"] and panel.list.count() == 3

    for row in (0, 2):  # escolhe dois
        panel.list.item(row).setCheckState(Qt.CheckState.Checked)
    prompts.export_paths.append(None)  # a janela de exportação abre; o usuário fecha
    panel.clip_button.click()
    qtbot.waitUntil(lambda: bool(prompts.suggested_export_paths), timeout=WAIT_MS)

    video = sorted((c for c in project.timeline.clips() if c.kind is TrackKind.VIDEO),
                   key=lambda c: c.start)  # fmt: skip
    assert [c.source_in for c in video] == [2, 19]
    assert all(c.zoom.base > 100 for c in video)  # preenche a tela 9:16
    assert finder.transcribed == ["Minha live.mp4"]
    assert [c.text for c in project.captions] == ["Nossa, pessoal!"]  # "Boa!" (1 s) ficou fora
    assert prompts.suggested_export_paths == [tmp_path / "Minha live - clipe.mp4"]


def test_clip_without_captions_goes_straight_to_export(qtbot, make_window, prompts, tmp_path):
    finder = SpeakingFinder(found=(hl(2, 8, 90),))
    window = make_window(finder)
    panel = start(qtbot, window, prompts, tmp_path / "live.mp4")
    window.captions._generator = type("Off", (), {"available": False,
                                                  "unavailable_reason": "x"})()  # fmt: skip
    panel.list.item(0).setCheckState(Qt.CheckState.Checked)
    prompts.export_paths.append(None)
    panel.clip_button.click()
    assert prompts.suggested_export_paths == [tmp_path / "live - clipe.mp4"]
    assert window.workspace.document.project.captions == ()
    assert "sem legendas novas" in panel.status_label.text()


def test_card_is_disabled_with_the_reason(make_window):
    window = make_window(SpeakingFinder(available=False))
    screen = window.start_screen
    assert not screen.gameplay_button.isEnabled()
    assert screen.gameplay_reason.text() == "Análise desabilitada: sem FFmpeg."
    assert screen.gameplay_models_button.isHidden()  # sem gestor de modelos neste teste


def test_cancelling_the_file_choice_changes_nothing(make_window, prompts):
    window = make_window(SpeakingFinder())
    prompts.media_paths.append([])
    window.start_screen.gameplay_button.click()
    assert window.workspace.document is None and window.current_screen is window.start_screen


def test_closing_the_project_mid_analysis_ends_the_flow(qtbot, make_window, prompts, tmp_path):
    finder = SpeakingFinder(found=(hl(2, 8, 90),))
    finder.gate = threading.Event()
    window = make_window(finder)
    prompts.media_paths.append([tmp_path / "live.mp4"])
    window.start_screen.gameplay_button.click()
    qtbot.waitUntil(lambda: window.highlights.busy, timeout=WAIT_MS)
    prompts.default_unsaved_answer = CloseDecision.DISCARD
    window.workspace.close_project()
    qtbot.waitUntil(lambda: not window.highlights.busy, timeout=WAIT_MS)
    assert window.workspace.document is None and prompts.suggested_export_paths == []


def test_a_photo_chosen_by_hand_is_refused(qtbot, make_window, prompts, tmp_path):
    finder = SpeakingFinder(found=(hl(2, 8, 90),))
    window = make_window(finder)
    prompts.media_paths.append([tmp_path / "foto.jpg"])
    window.start_screen.gameplay_button.click()
    qtbot.waitUntil(lambda: bool(prompts.errors), timeout=WAIT_MS)
    assert "é uma foto" in prompts.errors[0][1] and finder.calls == []
