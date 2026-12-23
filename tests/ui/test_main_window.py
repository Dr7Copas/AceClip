import threading
from fractions import Fraction
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QCloseEvent, QImage
from tests.conftest import finish_io

from app.application.commands.timeline import SplitClip
from app.application.ports import CloseDecision
from app.application.task_manager import TaskManager
from app.application.use_cases import (
    ExportService,
    MediaImporter,
    ProjectUseCases,
    RecentProjectsUseCases,
    SettingsUseCases,
)
from app.domain.export.plan import RenderError
from app.domain.media import AudioStreamInfo, MediaInfo, MediaSource, ThumbnailError
from app.domain.project import FrameRate, Resolution
from app.domain.timeline import TrackKind
from app.infrastructure.preferences import JsonPreferencesStore
from app.infrastructure.project_files import JsonProjectRepository
from app.ui.dialogs import NewProjectRequest, SettingsChoice, SettingsDialog
from app.ui.main_window import MainWindow
from app.ui.screens.media_panel import MISSING_MEDIA_SUFFIX, THUMBNAIL_SIZE
from app.ui.screens.start_screen import MISSING_SUFFIX

pytestmark = pytest.mark.ui

WAIT_MS = 5000


class FakeThumbnails:
    """Gera uma imagem real; ``gate`` segura a geração e ``broken`` simula falha."""

    def __init__(self, folder):
        self.folder = folder
        self.gate = None
        self.broken = False
        self.requested = []
        self.strip = []

    def thumbnail(self, source, check_cancelled=None):
        self.requested.append(source.display_name)
        if self.gate is not None:
            for _ in range(500):
                if self.gate.wait(0.01):
                    break
                check_cancelled()
        if self.broken:
            raise ThumbnailError("falhou")
        image = QImage(32, 18, QImage.Format.Format_RGB32)
        image.fill(Qt.GlobalColor.red)
        path = self.folder / f"{source.media_id}.png"
        image.save(str(path))
        return path

    def frame_at(self, source, seconds, check_cancelled=None):
        self.strip.append(int(seconds))
        image = QImage(32, 18, QImage.Format.Format_RGB32)
        image.fill(Qt.GlobalColor.blue)
        path = self.folder / f"{source.media_id}-{int(seconds)}.png"
        image.save(str(path))
        return path


class FakeEngine:
    """Motor de exportação falso: grava o arquivo; ``gate`` segura e ``error`` falha."""

    def __init__(self):
        self.gate = None
        self.error = None
        self.plans = []
        self.check_error = None
        self.stills = []
        self.strips = []
        self.strip_error = None

    def render_still(self, plan, folder, check_cancelled=None):
        self.stills.append(plan)
        folder.mkdir(parents=True, exist_ok=True)
        image = QImage(64, 36, QImage.Format.Format_RGB32)
        image.fill(Qt.GlobalColor.green)
        path = folder / f"{len(self.stills)}.png"
        image.save(str(path))
        return path

    def render_strip(self, plan, pictures, folder, check_cancelled=None):
        if self.gate is not None:
            self.gate.wait(5)
        self.strips.append(plan)
        if self.strip_error:
            raise RenderError(self.strip_error)
        folder.mkdir(parents=True, exist_ok=True)
        image = QImage(pictures * plan.width, plan.height, QImage.Format.Format_RGB32)
        image.fill(Qt.GlobalColor.red)
        path = folder / f"{len(self.strips)}.png"
        image.save(str(path))
        return path

    def check_encoder(self, check_cancelled=None):
        if self.check_error:
            raise RenderError(self.check_error)

    def render(self, plan, output, on_progress, check_cancelled):
        self.plans.append(plan)
        on_progress(plan.total_frames // 2)
        if self.gate is not None:
            for _ in range(500):
                if self.gate.wait(0.01):
                    break
                check_cancelled()
        if self.error:
            raise RenderError(self.error)
        output.write_bytes(b"mp4")


class Services:
    def __init__(self, tmp_path, prober):
        self.media_import = MediaImporter(prober)
        self.thumbnails = FakeThumbnails(tmp_path)
        self.engine = FakeEngine()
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
def services(tmp_path, prober):
    services = Services(tmp_path, prober)
    yield services
    services.tasks.shutdown(wait=True, timeout=5)


@pytest.fixture
def new_requests():
    return []


@pytest.fixture
def settings_choices():
    return []


@pytest.fixture
def window(qtbot, services, prompts, new_requests, settings_choices, preview_player, tmp_path):
    def ask_new_project(defaults, parent):
        return new_requests.pop(0) if new_requests else None

    main = MainWindow(
        services.projects,
        services.recent,
        services.settings,
        services.tasks,
        services.media_import,
        prompts=prompts,
        ask_new_project=ask_new_project,
        ask_settings=lambda current, parent: settings_choices.pop(0) if settings_choices else None,
        thumbnails=services.thumbnails,
        preview_player=preview_player,
        export=ExportService(services.engine),
        stills_folder=tmp_path / "quadros",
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


def test_only_the_working_module_cards_are_on_the_start_screen(window):
    # Gameplay Clips voltou na 4.10; Projeto de vídeo (o editor) entrou na 9.1; o Music
    # Edits saiu na 9.2, a pedido do usuário.
    texts = [
        b.text() for b in window.start_screen.findChildren(type(window.start_screen.new_button))
    ]
    assert "Em desenvolvimento" not in texts
    assert texts == [
        "Abrir projeto…",
        "Novo projeto de vídeo…",
        "Começar com uma gravação…",
        "Instalar modelo…",
        "Limpar lista",
    ]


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

    finish_io(window)

    assert not window.isWindowModified()
    assert window.editor_screen.state_label.text() == "Salvo"
    shown = window.editor_screen.path_label.text()
    assert shown.replace("\u200b", "") == str(tmp_path / "clipe.aceclip")  # quebra nas barras

    window.close_project_action.trigger()
    wait_recent_loaded(qtbot, window)

    assert window.current_screen is window.start_screen
    assert recent_texts(window) == [f"Clipe\n{tmp_path / 'clipe.aceclip'}"]

    entry = window.start_screen.entries()[0]
    window.start_screen.recent_activated.emit(entry)
    finish_io(window)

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

    finish_io(window)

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
    finish_io(window)
    window.close_project_action.trigger()
    wait_recent_loaded(qtbot, window)

    window.start_screen.recent_list.setCurrentRow(0)
    qtbot.keyClick(window.start_screen.recent_list, Qt.Key.Key_Return)
    finish_io(window)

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
    assert current.recent_projects_limit == 3 and current.export_with_gpu


def test_turning_the_card_off_is_saved(window, services, settings_choices):
    settings_choices.append(SettingsChoice(FrameRate.FPS_30, Resolution.FULL_HD, 10, False))
    window.settings_action.trigger()
    assert services.settings.current.export_with_gpu is False
    dialog = SettingsDialog(services.settings.current)
    assert not dialog.gpu_check.isChecked() and dialog.choice().export_with_gpu is False
    dialog.gpu_check.setChecked(True)
    assert dialog.choice().export_with_gpu is True
    dialog.deleteLater()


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


# --- importação de mídia -----------------------------------------------------------


def media_action(window, text):
    actions = window.editor_screen.media_panel.media_list.actions()
    return next(a for a in actions if a.text() == text)


def media_texts(window):
    widget = window.editor_screen.media_panel.media_list
    return [widget.item(i).text() for i in range(widget.count())]


def wait_idle(qtbot, window):
    qtbot.waitUntil(
        lambda: window._import_task is None and window._runner.pending_count == 0,
        timeout=WAIT_MS,
    )


def test_import_adds_media_and_marks_project_dirty(qtbot, window, new_requests, prompts, tmp_path):
    create_project(window, new_requests)
    prompts.save_paths.append(tmp_path / "p")
    window.save_action.trigger()
    finish_io(window)
    assert not window.isWindowModified()
    file = tmp_path / "jogo.mp4"
    file.write_bytes(b"x")
    prompts.media_paths.append([file])

    window.import_action.trigger()
    wait_idle(qtbot, window)

    assert media_texts(window) == ["jogo.mp4\n1:15"]
    item = window.editor_screen.media_panel.media_list.item(0)
    assert "1920×1080 · com áudio" in item.toolTip()
    assert window.isWindowModified()
    assert window.editor_screen.media_panel.status_label.text() == "1 arquivo(s) importado(s)."
    assert prompts.errors == []


def test_import_skips_duplicates_and_reports_bad_files(
    qtbot, window, new_requests, prompts, tmp_path
):
    create_project(window, new_requests)
    good, bad = tmp_path / "a.mp4", tmp_path / "ruim.mp4"
    prompts.media_paths.extend([[good], [Path(str(good).upper()), bad]])

    window.import_media()
    wait_idle(qtbot, window)
    window.import_media()
    wait_idle(qtbot, window)

    assert len(media_texts(window)) == 1
    status = window.editor_screen.media_panel.status_label.text()
    assert status == "0 arquivo(s) importado(s); 1 já estava(m) no projeto; 1 com erro."
    assert prompts.errors == [("Importar mídia", "ruim.mp4: Arquivo corrompido.")]


def test_missing_media_is_marked(qtbot, window, new_requests, prompts, tmp_path):
    create_project(window, new_requests)
    prompts.media_paths.append([tmp_path / "sumiu.mp4"])

    window.import_media()
    wait_idle(qtbot, window)

    qtbot.waitUntil(lambda: media_texts(window)[0].endswith(MISSING_MEDIA_SUFFIX), timeout=WAIT_MS)


def test_import_can_be_cancelled(qtbot, window, new_requests, prompts, prober, tmp_path):
    create_project(window, new_requests)
    prober.gate = threading.Event()
    prompts.media_paths.append([tmp_path / "a.mp4", tmp_path / "b.mp4"])
    panel = window.editor_screen.media_panel

    window.import_media()
    assert not window.import_action.isEnabled()
    assert not panel.cancel_button.isHidden()
    panel.cancel_button.click()
    prober.gate.set()
    wait_idle(qtbot, window)

    assert media_texts(window) == []
    assert panel.status_label.text() == "Importação cancelada."
    assert window.import_action.isEnabled()
    assert panel.cancel_button.isHidden()


def test_result_for_a_closed_project_is_ignored(
    qtbot, window, new_requests, prompts, prober, tmp_path
):
    create_project(window, new_requests)
    prober.gate = threading.Event()
    prompts.media_paths.append([tmp_path / "a.mp4"])
    window.import_media()
    prompts.unsaved_answers.append(CloseDecision.DISCARD)
    window.close_project_action.trigger()

    prober.gate.set()
    wait_idle(qtbot, window)
    create_project(window, new_requests, "Outro")

    assert media_texts(window) == []
    assert window.workspace.document.project.media == ()


def test_remove_media(qtbot, window, new_requests, prompts, tmp_path):
    create_project(window, new_requests)
    prompts.media_paths.append([tmp_path / "a.mp4"])
    window.import_media()
    wait_idle(qtbot, window)
    panel = window.editor_screen.media_panel

    panel.media_list.setCurrentRow(0)
    media_action(window, "Remover do projeto").trigger()

    assert media_texts(window) == []
    assert window.workspace.document.project.media == ()


def test_import_disabled_without_ffmpeg(qtbot, services, prompts, preview_player):
    services.media_import = MediaImporter(None, "Importação desabilitada: sem FFmpeg")
    main = MainWindow(
        services.projects,
        services.recent,
        services.settings,
        services.tasks,
        services.media_import,
        prompts=prompts,
        ask_new_project=lambda d, p: NewProjectRequest("P", FrameRate(30), Resolution.FULL_HD),
        preview_player=preview_player,
    )
    qtbot.addWidget(
        main,
        before_close_func=lambda _w: setattr(
            prompts, "default_unsaved_answer", CloseDecision.DISCARD
        ),
    )
    main.new_project()

    assert not main.import_action.isEnabled()
    assert not main.editor_screen.media_panel.import_button.isEnabled()
    assert "sem FFmpeg" in main.editor_screen.media_panel.status_label.text()
    assert "Exportação indisponível" in main.editor_screen.note_label.text()


# --- miniaturas ----------------------------------------------------------------------


def icon_is_red(window, row=0):
    item = window.editor_screen.media_panel.media_list.item(row)
    color = item.icon().pixmap(THUMBNAIL_SIZE).toImage().pixelColor(64, 36)
    return color.red() > 200 and color.green() < 50


def import_files(qtbot, window, prompts, *files):
    for file in files:
        file.write_bytes(b"x")
    prompts.media_paths.append(list(files))
    window.import_media()
    wait_idle(qtbot, window)


def wait_thumbnails(qtbot, window):
    qtbot.waitUntil(
        lambda: not window.media_thumbnails.tasks and window._thumbnail_runner.pending_count == 0,
        timeout=WAIT_MS,
    )


def test_thumbnails_appear_after_import_and_are_not_regenerated(
    qtbot, window, services, new_requests, prompts, tmp_path
):
    create_project(window, new_requests)
    import_files(qtbot, window, prompts, tmp_path / "a.mp4", tmp_path / "b.mp4")
    wait_thumbnails(qtbot, window)

    assert icon_is_red(window, 0) and icon_is_red(window, 1)
    window.editor_screen.media_panel.media_list.setCurrentRow(1)
    media_action(window, "Remover do projeto").trigger()
    wait_thumbnails(qtbot, window)

    assert icon_is_red(window, 0)
    # duas tarefas ao mesmo tempo: a ordem não é garantida
    assert sorted(services.thumbnails.requested) == ["a.mp4", "b.mp4"]


def test_thumbnail_failure_keeps_placeholder_without_dialog(
    qtbot, window, services, new_requests, prompts, tmp_path
):
    services.thumbnails.broken = True
    create_project(window, new_requests)

    import_files(qtbot, window, prompts, tmp_path / "a.mp4")
    wait_thumbnails(qtbot, window)

    assert not icon_is_red(window)
    assert prompts.errors == []
    assert services.thumbnails.requested == ["a.mp4"]


def test_closing_project_cancels_pending_thumbnails(
    qtbot, window, services, new_requests, prompts, tmp_path
):
    services.thumbnails.gate = threading.Event()
    create_project(window, new_requests)
    import_files(qtbot, window, prompts, tmp_path / "a.mp4")
    prompts.unsaved_answers.append(CloseDecision.DISCARD)

    window.close_project_action.trigger()

    wait_thumbnails(qtbot, window)  # sem liberar o gate: o cancelamento encerra a tarefa
    assert window.current_screen is window.start_screen


# --- timeline --------------------------------------------------------------------------


def timeline_clips(window):
    return list(window.workspace.document.project.timeline.clips())


def test_add_media_to_timeline_and_edit(qtbot, window, new_requests, prompts, tmp_path):
    create_project(window, new_requests)
    import_files(qtbot, window, prompts, tmp_path / "a.mp4")
    prompts.save_paths.append(tmp_path / "p")
    window.save_action.trigger()
    finish_io(window)
    panel = window.editor_screen.media_panel
    assert not panel.add_button.isEnabled()

    panel.media_list.setCurrentRow(0)
    panel.add_button.click()

    assert len(timeline_clips(window)) == 2  # vídeo e áudio
    assert window.isWindowModified()
    view = window.editor_screen.timeline_panel.view
    view.set_playhead(100)
    window.editor_screen.timeline_panel.split_button.click()
    assert len(timeline_clips(window)) == 4

    window.save_action.trigger()

    finish_io(window)
    window.close_project_action.trigger()
    assert window.workspace.open_project(tmp_path / "p.aceclip")
    assert len(timeline_clips(window)) == 4
    assert view.playhead == 0


def test_music_is_added_under_the_video_at_the_playhead(
    qtbot, window, new_requests, prompts, tmp_path
):
    create_project(window, new_requests)
    import_files(qtbot, window, prompts, tmp_path / "a.mp4", tmp_path / "musica.mp3")
    panel = window.editor_screen.media_panel
    panel.media_list.setCurrentRow(0)
    panel.add_button.click()
    view = window.editor_screen.timeline_panel.view
    view.set_playhead(50)
    panel.media_list.setCurrentRow(1)
    panel.add_button.click()
    project = window.workspace.document.project
    audio = [t for t in project.timeline.tracks if t.kind is TrackKind.AUDIO]
    assert len(audio) == 2
    music = audio[1].clips[0]
    assert music.start == 50 and project.media_by_id[music.media_id].path.name == "musica.mp3"
    assert window.workspace.history.undo_label == "adicionar áudio no cursor"


def test_removing_media_in_use_shows_domain_message(qtbot, window, new_requests, prompts, tmp_path):
    create_project(window, new_requests)
    import_files(qtbot, window, prompts, tmp_path / "a.mp4")
    panel = window.editor_screen.media_panel
    panel.media_list.setCurrentRow(0)
    media_action(window, "Adicionar à timeline").trigger()

    media_action(window, "Remover do projeto").trigger()

    assert prompts.errors[0][0] == "Remover mídia"
    assert "em uso" in prompts.errors[0][1]
    assert len(media_texts(window)) == 1


def test_rejected_timeline_command_shows_message_and_keeps_project(window, new_requests, prompts):
    from app.application.commands.timeline import DeleteClip
    from app.domain.timeline import new_id

    create_project(window, new_requests)

    window.editor_screen.timeline_panel.command_requested.emit(DeleteClip(new_id()))

    assert prompts.errors == [("Timeline", "Clipe não encontrado")]


def test_timeline_edit_keeps_missing_mark_without_new_disk_check(
    qtbot, window, new_requests, prompts, tmp_path
):
    create_project(window, new_requests)
    prompts.media_paths.append([tmp_path / "sumiu.mp4"])
    window.import_media()
    wait_idle(qtbot, window)
    qtbot.waitUntil(lambda: media_texts(window)[0].endswith(MISSING_MEDIA_SUFFIX), timeout=WAIT_MS)
    checks = window._media_check_request

    window.editor_screen.media_panel.media_list.setCurrentRow(0)
    media_action(window, "Adicionar à timeline").trigger()

    assert timeline_clips(window)
    assert media_texts(window)[0].endswith(MISSING_MEDIA_SUFFIX)
    assert window._media_check_request == checks


# --- preview ----------------------------------------------------------------------------


def test_preview_follows_timeline_and_is_released(
    qtbot, window, new_requests, prompts, preview_player, tmp_path
):
    create_project(window, new_requests)
    import_files(qtbot, window, prompts, tmp_path / "a.mp4")
    panel = window.editor_screen.media_panel
    panel.media_list.setCurrentRow(0)
    panel.add_button.click()
    view = window.editor_screen.timeline_panel.view

    def names():
        return [call[0] for call in preview_player.calls]

    qtbot.waitUntil(lambda: "seek" in names(), timeout=WAIT_MS)
    assert "load" in names()

    view.set_playhead(30)
    # projeto a 25 fps: o quadro 30 fica em 1200 ms
    qtbot.waitUntil(lambda: ("seek", 1200) in preview_player.calls, timeout=WAIT_MS)

    window.show()  # as teclas trocáveis são ações da janela: só valem com ela ativa
    window.activateWindow()
    qtbot.waitUntil(window.isActiveWindow)
    view.setFocus()
    qtbot.keyClick(view, Qt.Key.Key_Space)
    assert window.preview.playing
    assert window.editor_screen.preview_panel.play_button.accessibleName() == "Pausar"

    prompts.unsaved_answers.append(CloseDecision.DISCARD)
    checks = window._media_check_request
    window.close_project_action.trigger()

    assert not window.preview.playing
    assert window._media_check_request != checks  # checagem atrasada do projeto é descartada
    window.preview.refresh()
    assert names()[-1] == "unload"


# --- exportação --------------------------------------------------------------------------


def project_with_clip(qtbot, window, new_requests, prompts, tmp_path):
    create_project(window, new_requests)
    import_files(qtbot, window, prompts, tmp_path / "a.mp4")
    window.editor_screen.media_panel.media_list.setCurrentRow(0)
    window.editor_screen.media_panel.add_button.click()


def wait_export(qtbot, window):
    qtbot.waitUntil(lambda: window._export_task is None, timeout=WAIT_MS)


def test_export_disabled_without_clips(window, new_requests):
    create_project(window, new_requests)
    assert not window.export_action.isEnabled()


def test_export_writes_file_and_reports(qtbot, window, services, new_requests, prompts, tmp_path):
    project_with_clip(qtbot, window, new_requests, prompts, tmp_path)
    prompts.export_paths.append(tmp_path / "video")

    window.export_action.trigger()
    wait_export(qtbot, window)

    assert (tmp_path / "video.mp4").read_bytes() == b"mp4"
    assert prompts.suggested_export_paths[0].name == "Clipe.mp4"
    assert "Vídeo exportado" in window.statusBar().currentMessage()
    assert window.export_progress.isHidden()
    assert window.export_action.isEnabled()
    assert prompts.errors == []


def test_export_can_be_cancelled(qtbot, window, services, new_requests, prompts, tmp_path):
    project_with_clip(qtbot, window, new_requests, prompts, tmp_path)
    services.engine.gate = threading.Event()
    prompts.export_paths.append(tmp_path / "v.mp4")

    window.export_video()
    assert not window.export_action.isEnabled()
    qtbot.waitUntil(lambda: window.export_progress.value() >= 49, timeout=WAIT_MS)
    window.export_cancel_button.click()
    wait_export(qtbot, window)

    assert not (tmp_path / "v.mp4").exists()
    assert window.statusBar().currentMessage() == "Exportação cancelada."


def test_export_failure_and_protected_original(
    qtbot, window, services, new_requests, prompts, tmp_path
):
    project_with_clip(qtbot, window, new_requests, prompts, tmp_path)
    services.engine.error = "codificador quebrou"
    prompts.export_paths.extend([tmp_path / "v.mp4", tmp_path / "A.MP4"])

    window.export_video()
    wait_export(qtbot, window)
    window.export_video()

    assert prompts.errors[0] == ("Exportar vídeo", "codificador quebrou")
    assert "originais" in prompts.errors[1][1]
    assert len(services.engine.plans) == 1
    assert (tmp_path / "a.mp4").read_bytes() == b"x"


def test_closing_during_export_asks_first(qtbot, window, services, new_requests, prompts, tmp_path):
    project_with_clip(qtbot, window, new_requests, prompts, tmp_path)
    services.engine.gate = threading.Event()
    prompts.export_paths.append(tmp_path / "v.mp4")
    window.export_video()

    prompts.confirm_answers.append(False)
    event = QCloseEvent()
    window.closeEvent(event)
    assert not event.isAccepted() and window._export_task is not None

    prompts.confirm_answers.append(True)
    prompts.unsaved_answers.append(CloseDecision.DISCARD)
    event = QCloseEvent()
    window.closeEvent(event)
    assert event.isAccepted()
    wait_export(qtbot, window)
    assert not (tmp_path / "v.mp4").exists()


def test_export_disabled_at_startup_when_encoder_check_fails(
    qtbot, services, prompts, preview_player
):
    services.engine.check_error = "FFmpeg antigo"
    main = MainWindow(
        services.projects,
        services.recent,
        services.settings,
        services.tasks,
        services.media_import,
        prompts=prompts,
        preview_player=preview_player,
        export=ExportService(services.engine),
    )
    qtbot.addWidget(main)

    qtbot.waitUntil(lambda: "FFmpeg antigo" in main.statusBar().currentMessage(), timeout=WAIT_MS)

    assert not main.export_action.isEnabled()
    # o motivo aparece na tela do projeto, não só na barra de status
    prompts.default_unsaved_answer = CloseDecision.DISCARD
    main.workspace.new_project("P", FrameRate.FPS_30, Resolution.FULL_HD)
    assert "FFmpeg antigo" in main.editor_screen.note_label.text()
    assert "Exporte em" not in main.editor_screen.note_label.text()


# --- layout -----------------------------------------------------------------------------


def test_export_button_follows_the_action(qtbot, window, new_requests, prompts, tmp_path):
    assert window.export_button.isHidden()  # tela inicial
    create_project(window, new_requests)
    assert not window.export_button.isHidden() and not window.export_button.isEnabled()

    import_files(qtbot, window, prompts, tmp_path / "a.mp4")
    window.editor_screen.media_panel.media_list.setCurrentRow(0)
    window.editor_screen.media_panel.add_button.click()

    assert window.export_button.isEnabled()
    prompts.export_paths.append(None)
    window.export_button.click()
    assert len(prompts.suggested_export_paths) == 1


def test_inspector_shows_clip_or_project_and_transport_shows_time(
    qtbot, window, new_requests, prompts, tmp_path
):
    create_project(window, new_requests)  # 25 fps
    import_files(qtbot, window, prompts, tmp_path / "a.mp4")
    window.editor_screen.media_panel.media_list.setCurrentRow(0)
    window.editor_screen.media_panel.add_button.click()
    screen = window.editor_screen
    inspector, view = screen.inspector, screen.timeline_panel.view
    assert inspector.stack.currentWidget() is inspector.project_page
    assert screen.preview_panel.total_label.text() == "/ 1:15,00"

    clip = timeline_clips(window)[0]
    view.select(clip.clip_id)

    assert inspector.stack.currentWidget() is inspector.clip_page
    assert inspector.clip_name_label.text() == "a.mp4"
    assert inspector.clip_kind_label.text() == "Vídeo"
    assert inspector.clip_duration_label.text() == "1:15,00"
    screen.preview_panel.end_button.click()
    assert screen.preview_panel.time_label.text() == "1:15,00"
    screen.preview_panel.start_button.click()
    assert view.playhead == 0

    view.delete_selected()

    assert inspector.stack.currentWidget() is inspector.project_page


# --- desfazer / refazer ---------------------------------------------------------------


def test_undo_redo_actions_and_buttons(qtbot, window, new_requests, prompts, tmp_path):
    create_project(window, new_requests)
    panel = window.editor_screen.timeline_panel
    assert not window.undo_action.isEnabled() and not panel.undo_button.isEnabled()

    import_files(qtbot, window, prompts, tmp_path / "a.mp4")
    wait_thumbnails(qtbot, window)
    window.editor_screen.media_panel.media_list.setCurrentRow(0)
    window.editor_screen.media_panel.add_button.click()

    assert window.undo_action.text() == "&Desfazer: adicionar à timeline"
    assert panel.undo_button.toolTip() == "Desfazer: adicionar à timeline"
    panel.undo_button.click()
    assert timeline_clips(window) == []
    assert window.redo_action.isEnabled()
    window.redo_action.trigger()
    assert len(timeline_clips(window)) == 2


def test_undoing_an_import_and_redoing_restores_list_and_thumbnail(
    qtbot, window, services, new_requests, prompts, tmp_path
):
    create_project(window, new_requests)
    import_files(qtbot, window, prompts, tmp_path / "a.mp4")
    wait_thumbnails(qtbot, window)

    window.undo_action.trigger()
    assert media_texts(window) == []
    window.redo_action.trigger()
    wait_thumbnails(qtbot, window)

    assert len(media_texts(window)) == 1
    assert icon_is_red(window)
    assert window.editor_screen.inspector.stack.currentIndex() == 0


def test_undo_to_saved_state_clears_the_modified_mark(
    qtbot, window, new_requests, prompts, tmp_path
):
    create_project(window, new_requests)
    import_files(qtbot, window, prompts, tmp_path / "a.mp4")
    prompts.save_paths.append(tmp_path / "p")
    window.save_action.trigger()
    finish_io(window)
    window.editor_screen.media_panel.media_list.setCurrentRow(0)
    window.editor_screen.media_panel.add_button.click()
    assert window.isWindowModified()

    window.undo_action.trigger()

    assert not window.isWindowModified()
    assert window.editor_screen.state_label.text() == "Salvo"


def test_undo_shortcut_works_from_the_timeline(qtbot, window, new_requests, prompts, tmp_path):
    create_project(window, new_requests)
    import_files(qtbot, window, prompts, tmp_path / "a.mp4")
    window.show()
    qtbot.waitExposed(window)
    window.activateWindow()
    qtbot.waitUntil(window.isActiveWindow, timeout=WAIT_MS)
    view = window.editor_screen.timeline_panel.view
    view.setFocus()

    qtbot.keyClick(view, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)

    qtbot.waitUntil(lambda: media_texts(window) == [], timeout=WAIT_MS)
    qtbot.keyClick(view, Qt.Key.Key_Y, Qt.KeyboardModifier.ControlModifier)
    qtbot.waitUntil(lambda: len(media_texts(window)) == 1, timeout=WAIT_MS)


# --- propriedades e marcadores ------------------------------------------------------------


def clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path):
    project_with_clip(qtbot, window, new_requests, prompts, tmp_path)  # 25 fps
    view = window.editor_screen.timeline_panel.view
    view.select(timeline_clips(window)[0].clip_id)  # o de vídeo
    return window.editor_screen.inspector, view


def audio_clip(window):
    return next(c for c in timeline_clips(window) if c.kind == "audio")


def test_volume_slider_commits_once_and_applies_to_linked_audio(
    qtbot, window, new_requests, prompts, tmp_path
):
    inspector, _ = clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)
    assert not inspector.volume_row.isHidden()

    inspector.volume_slider.setSliderDown(True)
    for value in (90, 70, 50):
        inspector.volume_slider.setValue(value)
    assert audio_clip(window).volume.base == 100  # arrastando: ainda não aplicou
    assert inspector.volume_value.text() == "50%"
    inspector.volume_slider.setSliderDown(False)
    inspector.volume_slider.sliderReleased.emit()

    assert audio_clip(window).volume.base == 50
    assert window.undo_action.text() == "&Desfazer: ajustar volume"
    window.undo_action.trigger()
    assert audio_clip(window).volume.base == 100
    assert inspector.volume_slider.value() == 100  # o painel volta junto


def test_fades_are_applied_to_the_group_in_frames(qtbot, window, new_requests, prompts, tmp_path):
    inspector, _ = clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)

    inspector.fade_in_spin.setValue(1.0)
    inspector.fade_out_spin.setValue(2.0)

    assert [(c.fade_in, c.fade_out) for c in timeline_clips(window)] == [(25, 50)] * 2
    assert window.undo_action.text() == "&Desfazer: ajustar fade"


def test_locked_track_disables_controls(qtbot, window, new_requests, prompts, tmp_path):
    from app.application.commands.timeline import SetTrackFlags

    inspector, _ = clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)
    audio_track = window.workspace.document.project.timeline.tracks[1]

    window.workspace.run_timeline(SetTrackFlags(audio_track.track_id, locked=True))

    assert not inspector.volume_slider.isEnabled()
    assert not inspector.fade_in_spin.isEnabled()
    assert not inspector.locked_label.isHidden()


def test_markers_add_rename_recolor_remove_and_undo(qtbot, window, new_requests, prompts, tmp_path):
    _, view = clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)
    project = window.workspace.document.project
    view.set_playhead(30)

    window.editor_screen.timeline_panel.marker_button.click()

    marker = project.markers[0]
    assert (marker.frame, marker.label) == (30, "Marcador 1")
    prompts.text_answers.extend(["Ação", None])
    view.marker_rename_requested.emit(marker.marker_id)
    view.marker_rename_requested.emit(marker.marker_id)  # cancelado: mantém
    view.marker_color_requested.emit(marker.marker_id, "#4aa3d9")
    assert (project.markers[0].label, project.markers[0].color) == ("Ação", "#4aa3d9")
    view.marker_remove_requested.emit(marker.marker_id)
    assert project.markers == ()
    window.undo_action.trigger()
    assert window.workspace.document.project.markers[0].label == "Ação"


def two_stream_clip(qtbot, window, new_requests, prompts, prober, tmp_path):
    """Gravação com jogo e microfone em faixas separadas."""
    original = prober.probe

    def probe(path, check_cancelled=None):
        source = original(path, check_cancelled)
        info = MediaInfo(
            source.info.duration,
            source.info.video,
            (
                AudioStreamInfo(1, "aac", 48000, 2, "Jogo"),
                AudioStreamInfo(2, "aac", 48000, 1, "Microfone"),
            ),
        )
        return MediaSource(source.media_id, source.path, source.fingerprint, info)

    prober.probe = probe
    inspector, view = clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)
    video, game, mic = timeline_clips(window)
    return inspector, view, video.clip_id, game.clip_id, mic.clip_id


def volumes(window):
    return [c.volume.base for c in timeline_clips(window) if c.kind == "audio"]


def test_volume_per_audio_track_and_for_all_from_the_video(
    qtbot, window, new_requests, prompts, prober, tmp_path
):
    inspector, view, video, _game, mic = two_stream_clip(
        qtbot, window, new_requests, prompts, prober, tmp_path
    )

    view.select(mic)
    inspector.volume_slider.setValue(150)
    assert volumes(window) == [100, 150]  # só o microfone

    view.select(video)
    assert inspector.volume_value.text() == "vários"
    inspector.volume_slider.setValue(50)
    assert volumes(window) == [50, 50]

    window.undo_action.trigger()
    assert volumes(window) == [100, 150]
    window.undo_action.trigger()
    assert volumes(window) == [100, 100]


def test_audio_fade_is_per_clip_and_video_fade_covers_the_group(
    qtbot, window, new_requests, prompts, prober, tmp_path
):
    inspector, view, video, _game, mic = two_stream_clip(
        qtbot, window, new_requests, prompts, prober, tmp_path
    )

    view.select(mic)
    inspector.fade_in_spin.setValue(1.0)
    assert [c.fade_in for c in timeline_clips(window)] == [0, 0, 25]

    view.select(video)
    inspector.fade_out_spin.setValue(2.0)
    assert [c.fade_out for c in timeline_clips(window)] == [50, 50, 50]


def test_fade_field_accepts_a_decimal_comma(qtbot, window, new_requests, prompts, tmp_path):
    inspector, _ = clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)

    inspector.fade_in_spin.lineEdit().setText("1,5 s")
    inspector.fade_in_spin.interpretText()

    assert inspector.fade_in_spin.value() == 1.52  # 38 quadros inteiros a 25 fps
    assert "," in inspector.fade_in_spin.text()
    assert timeline_clips(window)[0].fade_in == 38  # 1,5 s a 25 fps


def test_property_fields_keep_their_height_in_the_smallest_window(
    qtbot, window, new_requests, prompts, tmp_path
):
    inspector, _ = clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)
    window.resize(window.minimumSize())
    window.show()
    qtbot.waitExposed(window)

    for spin in (inspector.fade_in_spin, inspector.fade_out_spin):
        assert spin.height() >= spin.sizeHint().height()


def test_speed_combo_changes_the_pair_and_can_be_undone(
    qtbot, window, new_requests, prompts, tmp_path
):
    inspector, _ = clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)
    combo = inspector.speed_combo
    assert combo.currentText() == "1x"

    combo.setCurrentIndex(combo.findText("1,5x"))

    assert [(c.speed, c.duration) for c in timeline_clips(window)] == [(Fraction(3, 2), 1250)] * 2
    assert window.undo_action.text() == "&Desfazer: mudar velocidade"
    assert combo.currentText() == "1,5x"
    window.undo_action.trigger()
    assert [c.duration for c in timeline_clips(window)] == [1875, 1875]
    assert combo.currentText() == "1x"


def wheel(widget, delta=-120):
    from PySide6.QtCore import QPoint, QPointF
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtWidgets import QApplication

    centre = QPointF(widget.rect().center())
    event = QWheelEvent(
        centre,
        QPointF(widget.mapToGlobal(centre.toPoint())),
        QPoint(0, 0),
        QPoint(0, delta),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(widget, event)


def test_mouse_wheel_over_property_controls_does_not_edit(
    qtbot, window, new_requests, prompts, tmp_path
):
    inspector, _ = clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)
    window.show()
    qtbot.waitExposed(window)
    before = window.workspace.document.project.timeline
    label = window.undo_action.text()

    controls = (
        inspector.speed_combo,
        inspector.volume_slider,
        inspector.fade_in_spin,
        inspector.fade_out_spin,
        *inspector.color_sliders,
    )
    for control in controls:
        for delta in (-120, 120):
            wheel(control, delta)

    assert window.workspace.document.project.timeline == before
    assert window.undo_action.text() == label


def test_color_sliders_commit_once_and_show_the_exact_frame(
    qtbot, window, services, new_requests, prompts, tmp_path
):
    inspector, _ = clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)
    (tmp_path / "a.mp4").write_bytes(b"x")
    panel = window.editor_screen.preview_panel
    saturation = inspector.color_sliders[2]

    saturation.setSliderDown(True)
    saturation.setValue(-40)
    saturation.setValue(-60)
    assert window.undo_action.text() == "&Desfazer: adicionar à timeline"
    saturation.setSliderDown(False)
    saturation.sliderReleased.emit()

    video_clip = timeline_clips(window)[0]
    assert video_clip.saturation.base == -60
    assert window.undo_action.text() == "&Desfazer: ajustar cor"
    qtbot.waitUntil(lambda: panel.stack.currentWidget() is panel.still_label, timeout=WAIT_MS)
    assert services.engine.stills[-1].video[0].saturation == -60

    window.preview.play()  # tocando mostra o vídeo do player
    assert panel.stack.currentWidget() is not panel.still_label
    window.preview.pause()  # sem mover o cursor: o quadro exato volta sozinho
    qtbot.waitUntil(lambda: panel.stack.currentWidget() is panel.still_label, timeout=WAIT_MS)
    panel.play_button.click()
    assert panel.stack.currentWidget() is not panel.still_label
    panel.play_button.click()
    qtbot.waitUntil(lambda: panel.stack.currentWidget() is panel.still_label, timeout=WAIT_MS)

    inspector.reset_color_button.click()
    assert timeline_clips(window)[0].saturation.base == 0
    qtbot.waitUntil(lambda: panel.stack.currentWidget() is not panel.still_label, timeout=WAIT_MS)


def test_color_controls_only_for_video(qtbot, window, new_requests, prompts, tmp_path):
    inspector, view = clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)
    assert not inspector.color_box.isHidden()

    view.select(audio_clip(window).clip_id)

    assert inspector.color_box.isHidden()


def test_transition_controls_set_refuse_and_undo(qtbot, window, new_requests, prompts, tmp_path):
    inspector, view = clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)
    kind = inspector.transition_kind
    assert not kind.isEnabled()  # sem clipe encostado depois
    assert not inspector.transition_hint.isHidden()

    first = timeline_clips(window)[0]
    window.workspace.run_timeline(SplitClip(first.clip_id, 900))
    second = timeline_clips(window)[1]
    window.workspace.run_timeline(SplitClip(second.clip_id, 1000))  # 2º clipe: 100 quadros
    view.select(timeline_clips(window)[0].clip_id)
    assert kind.isEnabled()
    kind.setCurrentIndex(kind.findText("Limpar"))
    inspector.transition_direction.setCurrentIndex(
        inspector.transition_direction.findText("Para cima")
    )

    out = timeline_clips(window)[0].transition_out
    # 0,5 s a 25 fps = 12,5 quadros, arredondados para 13
    assert (out.kind, out.direction, out.duration) == ("wipe", "up", 13)
    assert window.undo_action.text() == "&Desfazer: ajustar transição"

    inspector.transition_length.setValue(10.0)  # 125 quadros no 2º clipe de 100: recusa
    assert prompts.errors[-1][0] == "Timeline"
    assert inspector.transition_length.value() == pytest.approx(0.52)
    assert timeline_clips(window)[0].transition_out.duration == 13

    kind.setCurrentIndex(kind.findText("Nenhuma"))
    assert timeline_clips(window)[0].transition_out is None
    window.undo_action.trigger()
    assert timeline_clips(window)[0].transition_out.kind == "wipe"
    assert not view.grab().isNull()


def test_keyframe_button_slider_and_diamonds(qtbot, window, new_requests, prompts, tmp_path):
    inspector, view = clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)  # 25 fps
    key = inspector.key_buttons["brightness"]
    brightness = inspector.color_sliders[0]
    assert not key.isHidden() and not key.isChecked()

    view.set_playhead(25)
    key.click()  # 1º keyframe em 1 s, com o valor atual (0)
    view.set_playhead(75)
    key.click()  # 2º em 3 s
    brightness.setValue(80)  # editar com animação: muda o keyframe no cursor

    values = timeline_clips(window)[0].brightness
    assert [(k.time, k.value) for k in values.keyframes] == [(1, 0), (3, 80)]
    assert window.undo_action.text() == "&Desfazer: ajustar keyframe"
    view.set_playhead(50)  # no meio: o controle mostra o valor interpolado
    assert brightness.value() == 40 and not key.isChecked()
    view.set_playhead(75)
    assert key.isChecked()
    key.click()  # remove o keyframe em 3 s
    assert len(timeline_clips(window)[0].brightness.keyframes) == 1
    window.undo_action.trigger()
    assert len(timeline_clips(window)[0].brightness.keyframes) == 2
    assert not view.grab().isNull()  # desenha os losangos

    view.set_playhead(5000)  # fora do clipe: sem keyframe nem edição
    assert not key.isEnabled() and not brightness.isEnabled()


def test_volume_keyframe_from_the_audio_clip(qtbot, window, new_requests, prompts, tmp_path):
    inspector, view = clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)
    view.select(audio_clip(window).clip_id)
    view.set_playhead(10)

    inspector.key_buttons["volume"].click()
    inspector.volume_slider.setValue(60)

    keys = audio_clip(window).volume.keyframes
    assert [k.value for k in keys] == [60]
    assert timeline_clips(window)[0].brightness.keyframes == ()  # vídeo intacto
    assert inspector.key_buttons["brightness"].isHidden()


def test_volume_key_from_the_video_never_overwrites_a_different_mic(
    qtbot, window, new_requests, prompts, prober, tmp_path
):
    inspector, view, video, _game, mic = two_stream_clip(
        qtbot, window, new_requests, prompts, prober, tmp_path
    )
    view.select(mic)
    inspector.volume_slider.setValue(150)
    view.select(video)
    view.set_playhead(10)

    key = inspector.key_buttons["volume"]
    assert not key.isEnabled()
    assert "clipe de áudio" in key.toolTip()
    key.click()

    assert volumes(window) == [100, 150]


def test_long_project_path_never_widens_the_inspector_past_its_view(
    qtbot, window, new_requests, prompts, tmp_path
):
    inspector, view = clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)
    window.resize(1280, 800)
    window.show()
    qtbot.waitExposed(window)
    deep = tmp_path / ("pasta_comprida_" * 3) / ("outra_" * 3)
    deep.mkdir(parents=True)
    prompts.save_paths.append(deep / "projeto_de_highlights_da_semana")
    window.save_action.trigger()
    finish_io(window)
    view.select(timeline_clips(window)[0].clip_id)
    view.set_playhead(10)
    qtbot.wait(50)

    viewport = inspector.scroll.viewport()
    assert inspector.stack.width() <= viewport.width()
    key = inspector.key_buttons["brightness"]
    right_edge = key.mapTo(viewport, key.rect().topRight()).x()
    assert key.isVisible() and right_edge <= viewport.width()


@pytest.mark.parametrize(
    ("original", "suggested"),
    [("jogo.mp4", "Clipe.mp4"), ("Clipe.mp4", "Clipe (exportado).mp4")],
)
def test_unsaved_project_exports_beside_the_media_never_over_an_original(
    qtbot, window, new_requests, prompts, tmp_path, original, suggested
):
    from app.application.commands.timeline import AddMediaToTimeline

    create_project(window, new_requests)
    prompts.media_paths.append([tmp_path / original])
    window.import_action.trigger()
    wait_idle(qtbot, window)
    media = window.workspace.document.project.media[0]
    window.workspace.run_timeline(AddMediaToTimeline(media.media_id, start=0))
    prompts.export_paths.append(None)
    window.export_video()
    assert prompts.suggested_export_paths == [tmp_path / suggested]
