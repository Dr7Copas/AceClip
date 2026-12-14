import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QCloseEvent

from app.application.ports import CloseDecision
from app.application.task_manager import TaskManager
from app.application.use_cases import ProjectUseCases, RecentProjectsUseCases, SettingsUseCases
from app.domain.project import FrameRate, Resolution
from app.infrastructure.preferences import JsonPreferencesStore
from app.infrastructure.project_files import JsonProjectRepository
from app.ui.dialogs import NewProjectRequest, SettingsChoice, SettingsDialog
from app.ui.main_window import MainWindow
from app.ui.screens.start_screen import MISSING_SUFFIX

pytestmark = pytest.mark.ui

WAIT_MS = 5000


class Services:
    def __init__(self, tmp_path):
        store = JsonPreferencesStore(tmp_path / "config")
        self.settings = SettingsUseCases(store)
        self.recent = RecentProjectsUseCases(
            store, limit=lambda: self.settings.current.recent_projects_limit
        )
        self.projects = ProjectUseCases(
            JsonProjectRepository(),
            settings=lambda: self.settings.current,
            on_project_used=self.recent.record,
        )
        self.tasks = TaskManager()


@pytest.fixture
def services(tmp_path):
    services = Services(tmp_path)
    yield services
    services.tasks.shutdown(wait=True, timeout=5)


@pytest.fixture
def new_requests():
    return []


@pytest.fixture
def settings_choices():
    return []


@pytest.fixture
def window(qtbot, services, prompts, new_requests, settings_choices):
    def ask_new_project(defaults, parent):
        return new_requests.pop(0) if new_requests else None

    main = MainWindow(
        services.projects,
        services.recent,
        services.settings,
        services.tasks,
        prompts=prompts,
        ask_new_project=ask_new_project,
        ask_settings=lambda current, parent: settings_choices.pop(0) if settings_choices else None,
    )
    # Só quando o pytest-qt fecha a janela no fim do teste: descartar o que ficou sem salvar.
    # Durante o teste, uma pergunta inesperada continua falhando (lista de respostas vazia).
    qtbot.addWidget(
        main,
        before_close_func=lambda _w: setattr(
            prompts, "default_unsaved_answer", CloseDecision.DISCARD
        ),
    )
    wait_recent_loaded(qtbot, main)
    return main


def wait_recent_loaded(qtbot, window):
    qtbot.waitUntil(lambda: window._runner.pending_count == 0, timeout=WAIT_MS)


def recent_texts(window):
    return [
        window.start_screen.recent_list.item(i).text()
        for i in range(window.start_screen.recent_list.count())
    ]


def create_project(window, new_requests, name="Clipe"):
    new_requests.append(NewProjectRequest(name, FrameRate.PAL_25, Resolution.HD_720))
    assert window.new_project()


def test_window_title_and_minimum_size(window):
    assert window.windowTitle() == "AceClip"
    assert window.minimumSize().width() >= 960
    assert window.minimumSize().height() >= 600


def test_starts_on_start_screen_without_recent_projects(window):
    assert window.current_screen is window.start_screen
    assert window.start_screen.status_label.text() == "Nenhum projeto recente."
    assert not window.save_action.isEnabled()
    assert not window.close_project_action.isEnabled()
    assert window.new_action.isEnabled()


def test_module_cards_removed_from_start_screen(window):
    # Gameplay Clips/Music Edits/Manual Editor voltam quando existirem de verdade.
    texts = [
        b.text() for b in window.start_screen.findChildren(type(window.start_screen.new_button))
    ]
    assert "Em desenvolvimento" not in texts
    assert texts == ["Novo projeto", "Abrir projeto…", "Limpar lista"]


def test_new_project_opens_editor(window, new_requests):
    create_project(window, new_requests)

    assert window.current_screen is window.editor_screen
    assert window.windowTitle() == "Clipe[*] — AceClip"
    assert window.isWindowModified()
    assert window.editor_screen.frame_rate_label.text() == "25 fps"
    assert window.editor_screen.resolution_label.text() == "1280×720"
    assert window.editor_screen.path_label.text() == "Ainda não salvo"
    assert window.save_action.isEnabled()


def test_cancelled_new_project_dialog_stays_on_start(window):
    assert not window.new_project()
    assert window.current_screen is window.start_screen


def test_new_save_close_and_reopen_from_recent(qtbot, window, new_requests, prompts, tmp_path):
    create_project(window, new_requests)
    prompts.save_paths.append(tmp_path / "clipe")

    window.save_action.trigger()

    assert not window.isWindowModified()
    assert window.editor_screen.state_label.text() == "Salvo"
    assert window.editor_screen.path_label.text() == str(tmp_path / "clipe.aceclip")

    window.close_project_action.trigger()
    wait_recent_loaded(qtbot, window)

    assert window.current_screen is window.start_screen
    assert recent_texts(window) == [f"Clipe\n{tmp_path / 'clipe.aceclip'}"]

    entry = window.start_screen.entries()[0]
    window.start_screen.recent_activated.emit(entry)

    assert window.current_screen is window.editor_screen
    assert window.workspace.document.path == tmp_path / "clipe.aceclip"
    assert prompts.errors == []
    assert prompts.asked_unsaved == []


def test_missing_recent_project_offers_removal(qtbot, window, services, prompts, tmp_path):
    services.recent.record(tmp_path / "sumiu.aceclip", "Sumiu")
    window.refresh_recent_projects()
    wait_recent_loaded(qtbot, window)
    assert recent_texts(window)[0].endswith(MISSING_SUFFIX)

    prompts.confirm_answers.append(True)
    window.start_screen.recent_activated.emit(window.start_screen.entries()[0])
    wait_recent_loaded(qtbot, window)

    assert prompts.confirmations == ["Projeto não encontrado"]
    assert window.current_screen is window.start_screen
    assert services.recent.list() == []
    assert window.start_screen.status_label.text() == "Nenhum projeto recente."


def test_clear_recent_asks_first(qtbot, window, services, prompts, tmp_path):
    services.recent.record(tmp_path / "a.aceclip", "A")
    prompts.confirm_answers.extend([False, True])

    window.start_screen.clear_recent_requested.emit()
    assert len(services.recent.list()) == 1

    window.start_screen.clear_recent_requested.emit()
    wait_recent_loaded(qtbot, window)
    assert services.recent.list() == []


def test_open_failure_shows_error_and_stays(window, prompts, tmp_path):
    bad = tmp_path / "ruim.aceclip"
    bad.write_text("{", encoding="utf-8")
    prompts.open_paths.append(bad)

    window.open_action.trigger()

    assert window.current_screen is window.start_screen
    assert prompts.errors[0][0] == "Abrir projeto"


def test_close_event_cancel_keeps_window_and_project(window, new_requests, prompts):
    create_project(window, new_requests)
    prompts.unsaved_answers.append(CloseDecision.CANCEL)

    event = QCloseEvent()
    window.closeEvent(event)

    assert not event.isAccepted()
    assert window.workspace.document is not None


def test_close_event_discard_accepts(window, new_requests, prompts):
    create_project(window, new_requests)
    prompts.unsaved_answers.append(CloseDecision.DISCARD)

    event = QCloseEvent()
    window.closeEvent(event)

    assert event.isAccepted()


def test_close_event_without_changes_does_not_ask(window, prompts):
    event = QCloseEvent()
    window.closeEvent(event)

    assert event.isAccepted()
    assert prompts.asked_unsaved == []


def test_new_project_dialog_uses_settings_defaults(qtbot, services):
    from app.ui.dialogs import NewProjectDialog

    services.settings.update(
        new_project_frame_rate=FrameRate(48), new_project_resolution=Resolution.SQUARE_1080
    )
    dialog = NewProjectDialog(services.settings.current)
    qtbot.addWidget(dialog)

    request = dialog.request()
    assert request.frame_rate == FrameRate(48)  # fora dos presets: incluída na lista
    assert request.resolution == Resolution.SQUARE_1080
    assert dialog.frame_rate_combo.currentText() == "48 fps"

    dialog.name_edit.setText("Meu clipe")
    assert dialog.request().name == "Meu clipe"


def test_recent_list_keyboard_activation(qtbot, window, services, tmp_path, new_requests, prompts):
    create_project(window, new_requests)
    prompts.save_paths.append(tmp_path / "teclado")
    window.save_action.trigger()
    window.close_project_action.trigger()
    wait_recent_loaded(qtbot, window)

    window.start_screen.recent_list.setCurrentRow(0)
    qtbot.keyClick(window.start_screen.recent_list, Qt.Key.Key_Return)

    assert window.current_screen is window.editor_screen
    assert prompts.asked_unsaved == []


# --- configurações -----------------------------------------------------------------


def choice(rate=FrameRate.FPS_60, size=Resolution.VERTICAL_FULL_HD, limit=3):
    return SettingsChoice(rate, size, limit)


def test_settings_action_saves_and_new_projects_use_them(window, services, settings_choices):
    settings_choices.append(choice())

    window.settings_action.trigger()

    current = services.settings.current
    assert current.new_project_frame_rate == FrameRate.FPS_60
    assert current.new_project_resolution == Resolution.VERTICAL_FULL_HD
    assert current.recent_projects_limit == 3


def test_settings_cancelled_changes_nothing(window, services):
    before = services.settings.current
    window.settings_action.trigger()
    assert services.settings.current == before


def test_lowering_recent_limit_refreshes_start_screen(
    qtbot, window, services, settings_choices, tmp_path
):
    for name in ("a", "b", "c"):
        services.recent.record(tmp_path / f"{name}.aceclip", name.upper())
    window.refresh_recent_projects()
    wait_recent_loaded(qtbot, window)
    assert len(recent_texts(window)) == 3

    settings_choices.append(choice(limit=1))
    window.settings_action.trigger()
    wait_recent_loaded(qtbot, window)

    assert [text.split("\n")[0] for text in recent_texts(window)] == ["C"]


def test_settings_write_failure_shows_error(
    window, services, settings_choices, prompts, monkeypatch
):
    def fail(settings):
        raise OSError("disco cheio")

    monkeypatch.setattr(services.settings._store, "save_settings", fail)
    before = services.settings.current
    settings_choices.append(choice())

    window.settings_action.trigger()

    assert prompts.errors == [("Configurações", "disco cheio")]
    assert services.settings.current == before


def test_settings_dialog_shows_current_values(qtbot, services):
    services.settings.update(
        new_project_frame_rate=FrameRate(48),
        new_project_resolution=Resolution(2000, 1000),
        recent_projects_limit=7,
    )
    dialog = SettingsDialog(services.settings.current)
    qtbot.addWidget(dialog)

    assert dialog.choice() == SettingsChoice(FrameRate(48), Resolution(2000, 1000), 7)
    assert dialog.recent_limit_spin.minimum() == 1
    assert dialog.recent_limit_spin.maximum() == 50


def test_create_button_disabled_for_blank_name(qtbot, services):
    from app.ui.dialogs import NewProjectDialog

    dialog = NewProjectDialog(services.settings.current)
    qtbot.addWidget(dialog)
    assert dialog.create_button.isEnabled()

    dialog.name_edit.setText("   ")
    assert not dialog.create_button.isEnabled()
    dialog.name_edit.setText("ok")
    assert dialog.create_button.isEnabled()


def test_project_name_is_shown_as_plain_text(window, new_requests):
    create_project(window, new_requests, "<b>x</b>")

    assert window.editor_screen.name_label.textFormat() == Qt.TextFormat.PlainText
    assert window.editor_screen.name_label.text() == "<b>x</b>"
