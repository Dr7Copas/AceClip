"""Painel de destaques na janela: analisar em background, aceitar como clipes, ver, descartar."""

import threading
from fractions import Fraction

import pytest
from PySide6.QtCore import Qt

from app.application.ports import CloseDecision
from app.application.task_manager import TaskManager
from app.application.use_cases import (
    MediaImporter,
    ProjectUseCases,
    RecentProjectsUseCases,
    SettingsUseCases,
)
from app.domain.highlights import AnalysisError, Highlight
from app.domain.project import FrameRate, Resolution
from app.domain.timeline import TrackKind
from app.infrastructure.preferences import JsonPreferencesStore
from app.infrastructure.project_files import JsonProjectRepository
from app.ui.dialogs import NewProjectRequest
from app.ui.main_window import MainWindow

pytestmark = pytest.mark.ui

WAIT_MS = 5000


def hl(start, end, score, *reasons):
    return Highlight(
        Fraction(start), Fraction(end), Fraction(end - 6), score,
        reasons or ("Volume 20 dB acima do normal",),
    )  # fmt: skip


class FakeFinder:
    def __init__(self, found=(), error=None, available=True, needs_model=False):
        self.found = found
        self.error = error
        self.available = available
        self.needs_model = needs_model
        self.unavailable_reason = None if available else "Análise desabilitada: sem FFmpeg."
        self.gate: threading.Event | None = None
        self.calls = []

    def find(self, source, params=None, on_progress=None, check_cancelled=None):
        self.calls.append(source.path.name)
        on_progress(0.5)
        while self.gate is not None and not self.gate.wait(0.01):
            check_cancelled()
        if self.error:
            raise AnalysisError(self.error)
        return self.found


@pytest.fixture
def make_window(qtbot, tmp_path, prober, prompts, preview_player):
    managers = []

    def make(finder, models=None):
        store = JsonPreferencesStore(tmp_path / "config")
        settings = SettingsUseCases(store)
        recent = RecentProjectsUseCases(store, limit=lambda: 5)
        tasks = TaskManager()
        analysis = TaskManager(max_workers=1)
        managers.extend((tasks, analysis))
        requests = [NewProjectRequest("P", FrameRate.PAL_25, Resolution.HD_720)]
        main = MainWindow(
            ProjectUseCases(JsonProjectRepository(), settings=lambda: settings.current),
            recent,
            settings,
            tasks,
            MediaImporter(prober),
            prompts=prompts,
            ask_new_project=lambda defaults, parent: requests.pop(0),
            preview_player=preview_player,
            highlights=finder,
            analysis_tasks=analysis,
            models=models,
            model_tasks=analysis,
        )
        qtbot.addWidget(
            main,
            before_close_func=lambda _w: setattr(
                prompts, "default_unsaved_answer", CloseDecision.DISCARD
            ),
        )
        assert main.new_project()
        prompts.media_paths.append([tmp_path / "live.mp4", tmp_path / "clipe.mp4"])
        main.import_media()
        qtbot.waitUntil(
            lambda: main.editor_screen.media_panel.media_list.count() == 2, timeout=WAIT_MS
        )
        return main

    yield make
    for manager in managers:
        manager.shutdown(wait=True, timeout=5)


def panel_of(window):
    return window.editor_screen.highlights_panel


def select_media(window, row):
    media = window.editor_screen.media_panel.media_list
    media.setCurrentRow(row)


def texts(panel):
    return [panel.list.item(i).text() for i in range(panel.list.count())]


def analyze(qtbot, window):
    panel_of(window).analyze_button.click()
    qtbot.waitUntil(lambda: not window.highlights.busy, timeout=WAIT_MS)


def test_tab_sits_beside_media_and_needs_a_selection(make_window):
    window = make_window(FakeFinder())
    tabs = window.editor_screen.left_tabs
    assert [tabs.tabText(i) for i in range(tabs.count())] == [
        "Mídia",
        "Destaques",
        "Legendas",
        "Biblioteca",
        "Sobreposições",
    ]
    panel = panel_of(window)
    window.editor_screen.media_panel.media_list.setCurrentRow(-1)
    assert not panel.analyze_button.isEnabled()
    assert panel.media_label.text() == "Nenhuma mídia selecionada"
    select_media(window, 0)
    assert panel.analyze_button.isEnabled() and panel.media_label.text() == "live.mp4"


def test_analysis_lists_results_and_remembers_them_per_media(qtbot, make_window):
    first = hl(30, 46, 100, "Reações: “boa”, “nossa”")
    first = Highlight(
        first.start, first.end, first.peak, 100, first.reasons, "Boa! Nossa, que jogada!"
    )
    finder = FakeFinder((first, hl(10, 26, 72)))
    window = make_window(finder)
    select_media(window, 0)
    analyze(qtbot, window)
    panel = panel_of(window)
    assert texts(panel) == [
        "100  ·  0:30 – 0:46  (16 s)\nReações: “boa”, “nossa”\n“Boa! Nossa, que jogada!”",
        "72  ·  0:10 – 0:26  (16 s)\nVolume 20 dB acima do normal",
    ]
    assert panel.status_label.text().startswith("2 candidatos para revisar")
    assert not panel.add_button.isEnabled()  # nada marcado

    select_media(window, 1)
    assert texts(panel) == []
    select_media(window, 0)
    assert len(texts(panel)) == 2 and finder.calls == ["live.mp4"]  # sem analisar de novo


def test_checked_highlights_become_clips_with_one_undo(qtbot, make_window):
    window = make_window(FakeFinder((hl(30, 46, 100), hl(10, 26, 72), hl(50, 66, 60))))
    select_media(window, 0)
    analyze(qtbot, window)
    panel = panel_of(window)
    panel.list.item(0).setCheckState(Qt.CheckState.Checked)
    panel.list.item(1).setCheckState(Qt.CheckState.Checked)
    assert panel.add_button.isEnabled()
    panel.add_button.click()

    timeline = window.workspace.document.project.timeline
    video = [c for c in timeline.clips() if c.kind is TrackKind.VIDEO]
    assert [(c.start, c.source_in, c.duration) for c in video] == [
        (0, Fraction(10), 400),
        (400, Fraction(30), 400),
    ]  # em ordem da gravação, 16 s a 25 qps
    assert window.workspace.history.undo_label == "adicionar destaques"

    panel.list.setCurrentRow(0)  # o trecho dos 30 s está no segundo clipe
    assert panel.show_button.isEnabled()
    panel.show_button.click()
    view = window.editor_screen.timeline_panel.view
    assert view.playhead == 400 and view.selected_id == video[1].clip_id

    panel.list.setCurrentRow(2)  # não adicionado
    assert not panel.show_button.isEnabled()
    window.workspace.undo()
    panel.list.setCurrentRow(0)
    assert not panel.show_button.isEnabled()


def test_discard_removes_only_from_the_list(qtbot, make_window):
    window = make_window(FakeFinder((hl(30, 46, 100), hl(10, 26, 72))))
    select_media(window, 0)
    analyze(qtbot, window)
    panel = panel_of(window)
    panel.list.setCurrentRow(0)
    panel.discard_button.click()
    assert [h.score for h in panel.highlights()] == [72]
    assert list(window.workspace.document.project.timeline.clips()) == []


def test_cancel_and_failure_and_empty_result_are_reported(qtbot, make_window):
    finder = FakeFinder()
    finder.gate = threading.Event()
    window = make_window(finder)
    select_media(window, 0)
    panel = panel_of(window)
    panel.analyze_button.click()
    qtbot.waitUntil(
        lambda: panel.status_label.text().startswith("Transcrevendo a fala… 50%"), timeout=WAIT_MS
    )
    assert panel.cancel_button.isVisibleTo(panel) and not panel.analyze_button.isVisibleTo(panel)
    select_media(window, 1)
    assert not panel.analyze_button.isEnabled()  # uma análise por vez
    select_media(window, 0)
    panel.cancel_button.click()
    qtbot.waitUntil(lambda: not window.highlights.busy, timeout=WAIT_MS)
    assert panel.status_label.text() == "Análise cancelada."
    assert panel.analyze_button.isEnabled()

    finder.gate = None
    finder.error = "O FFmpeg parou com erro."
    analyze(qtbot, window)
    assert panel.status_label.text() == "A análise falhou: O FFmpeg parou com erro."

    finder.error = None
    analyze(qtbot, window)
    assert texts(panel) == [] and "Nenhuma reação" in panel.status_label.text()


def test_unavailable_analysis_explains_why(make_window):
    window = make_window(FakeFinder(available=False))
    select_media(window, 0)
    panel = panel_of(window)
    assert not panel.analyze_button.isEnabled()
    assert panel.status_label.text() == "Análise desabilitada: sem FFmpeg."


def test_closing_the_project_cancels_and_forgets(qtbot, make_window, prompts):
    finder = FakeFinder((hl(30, 46, 100),))
    window = make_window(finder)
    select_media(window, 0)
    analyze(qtbot, window)
    finder.gate = threading.Event()
    select_media(window, 1)
    panel_of(window).analyze_button.click()
    prompts.unsaved_answers.append(CloseDecision.DISCARD)
    assert window.workspace.close_project()
    qtbot.waitUntil(lambda: not window.highlights.busy, timeout=WAIT_MS)
    assert texts(panel_of(window)) == [] and window.highlights._results == {}


def test_discard_sticks_after_switching_media(qtbot, make_window):
    window = make_window(FakeFinder((hl(30, 46, 100), hl(10, 26, 72))))
    select_media(window, 0)
    analyze(qtbot, window)
    panel = panel_of(window)
    panel.list.setCurrentRow(0)
    panel.discard_button.click()
    select_media(window, 1)
    select_media(window, 0)
    assert [h.score for h in panel.highlights()] == [72]


def test_list_of_another_media_never_shows_under_the_one_being_analyzed(qtbot, make_window):
    finder = FakeFinder((hl(30, 46, 100),))
    window = make_window(finder)
    select_media(window, 1)
    analyze(qtbot, window)  # a mídia 1 tem resultado
    finder.gate = threading.Event()
    select_media(window, 0)
    panel_of(window).analyze_button.click()
    select_media(window, 1)
    assert len(panel_of(window).highlights()) == 1
    select_media(window, 0)
    assert panel_of(window).highlights() == []
    assert not panel_of(window).add_button.isEnabled()
    finder.gate.set()
    qtbot.waitUntil(lambda: not window.highlights.busy, timeout=WAIT_MS)


def test_mark_puts_a_marker_at_the_peak_once_on_the_timeline(qtbot, make_window):
    window = make_window(FakeFinder((hl(30, 46, 100),)))
    select_media(window, 0)
    analyze(qtbot, window)
    panel = panel_of(window)
    panel.list.setCurrentRow(0)
    assert not panel.mark_button.isEnabled()
    window.add_to_timeline(window.workspace.document.project.media[0].media_id)
    panel.list.setCurrentRow(0)
    assert panel.mark_button.isEnabled()
    panel.mark_button.click()
    markers = window.workspace.document.project.markers
    assert [(m.frame, m.label) for m in markers] == [(40 * 25, "Destaque 100")]  # pico 40 s
    assert window.workspace.history.undo_label == "adicionar marcador"


def test_missing_model_offers_the_models_window(make_window, tmp_path):
    from tests.ui.test_models_dialog import SlowStore

    from app.application.use_cases import ModelManager

    finder = FakeFinder(available=False, needs_model=True)
    window = make_window(finder, ModelManager(SlowStore(tmp_path)))
    select_media(window, 0)
    panel = panel_of(window)
    assert not panel.models_button.isHidden() and not panel.analyze_button.isEnabled()

    panel.models_button.click()

    dialog = window.models_controller.dialog
    assert dialog.isVisible() and dialog.windowTitle() == "Modelos de IA"
    assert window.models_action.text() == "&Modelos de IA…"
    dialog.close()


def test_without_ffmpeg_installing_a_model_is_not_offered(make_window, tmp_path):
    from tests.ui.test_models_dialog import SlowStore

    from app.application.use_cases import ModelManager

    window = make_window(FakeFinder(available=False), ModelManager(SlowStore(tmp_path)))
    select_media(window, 0)
    assert panel_of(window).models_button.isHidden()  # ex.: FFmpeg sem o filtro whisper
