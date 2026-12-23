"""Janela principal: alterna entre a tela inicial e a tela do projeto.

Uma única janela com ``QStackedWidget`` (sem janelas de topo extras). Os fluxos
(novo/abrir/salvar/fechar e a pergunta sobre alterações não salvas) ficam em
``Workspace``; aqui só se liga menus, telas e diálogos.
"""

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QCloseEvent
from PySide6.QtWidgets import (
    QDialog,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QWidget,
)

from app.application.commands.timeline import (
    AddManyToTimeline,
    SetAnimation,
    SetBlurBackground,
    SetColor,
    SetFades,
    SetFraming,
    SetSpeed,
    SetTransition,
    SetVolume,
    add_media_command,
)
from app.application.ports import (
    CacheStore,
    FrameReader,
    MusicAnalyzer,
    RecoveryStore,
    ThumbnailProvider,
    UserPrompts,
    WaveformProvider,
)
from app.application.task_manager import TaskHandle, TaskManager
from app.application.use_cases import (
    ExportService,
    HighlightFinder,
    ImportBatch,
    LibraryUseCases,
    MediaImporter,
    ModelManager,
    PreferencesOperationError,
    ProjectDocument,
    ProjectUseCases,
    RecentProjectEntry,
    RecentProjectsUseCases,
    SettingsUseCases,
    Workspace,
)
from app.application.use_cases.presets import PresetUseCases
from app.domain.models import CATALOG
from app.domain.preferences import AppSettings
from app.domain.project import Resolution
from app.ui.automation import build_automations
from app.ui.cache_controller import AskClear, CacheController, ask_clear_with_dialog
from app.ui.captions.samples import CaptionSamples
from app.ui.dialogs import (
    NewProjectDialog,
    NewProjectRequest,
    QtUserPrompts,
    SettingsChoice,
    SettingsDialog,
)
from app.ui.dialogs.about_dialog import ShowAbout, show_about_dialog
from app.ui.dialogs.format_dialog import FormatChoice, FormatDialog
from app.ui.drops import DropController
from app.ui.editing_actions import EditingActions
from app.ui.effects.controller import connect_effects
from app.ui.export_controller import ExportController
from app.ui.framing.wiring import build_framing
from app.ui.gameplay.wiring import build_gameplay_tools
from app.ui.library import LibraryController
from app.ui.library.folder_controller import connect_folder_import
from app.ui.media_import import MediaImportController
from app.ui.media_thumbnails import MediaThumbnails
from app.ui.models import ModelsController, ModelsDialog
from app.ui.overlays.wiring import build_overlays
from app.ui.preview import PreviewController, PreviewPlayer, QtPreviewPlayer
from app.ui.preview.captions import LiveCaptions
from app.ui.preview.effects_wiring import build_effect_preview
from app.ui.preview.exact import ExactFrames
from app.ui.preview.photos import PhotoPictures
from app.ui.preview.video_lane import VideoLane
from app.ui.project_io import ProjectIo
from app.ui.quick_cuts import QuickCuts
from app.ui.recovery_controller import AskRecovery, RecoveryController, ask_recovery_with_dialog
from app.ui.screens import EditorScreen, StartScreen
from app.ui.shortcuts import ShortcutsController
from app.ui.speed import SpeedRampController
from app.ui.style import WINDOW_STYLESHEET
from app.ui.tasks import TaskRunner
from app.ui.timeline.visuals import ClipVisuals
from app.ui.track_transitions import connect_track_transitions
from app.ui.transitions.controller import TransitionSamples
from app.ui.transitions.finder import connect_transitions_button

APP_TITLE = "AceClip"

AskNewProject = Callable[[AppSettings, QWidget], NewProjectRequest | None]
AskSettings = Callable[[AppSettings, QWidget], SettingsChoice | None]
AskFormat = Callable[[Resolution, QWidget], FormatChoice | None]


def ask_new_project_with_dialog(defaults: AppSettings, parent: QWidget) -> NewProjectRequest | None:
    dialog = NewProjectDialog(defaults, parent)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.request()


def ask_settings_with_dialog(current: AppSettings, parent: QWidget) -> SettingsChoice | None:
    dialog = SettingsDialog(current, parent)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.choice()


def ask_format_with_dialog(current: Resolution, parent: QWidget) -> FormatChoice | None:
    dialog = FormatDialog(current, parent)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.choice()


class MainWindow(QMainWindow):
    def __init__(
        self,
        projects: ProjectUseCases,
        recent_projects: RecentProjectsUseCases,
        settings: SettingsUseCases,
        tasks: TaskManager,
        media_import: MediaImporter,
        *,
        prompts: UserPrompts | None = None,
        ask_new_project: AskNewProject = ask_new_project_with_dialog,
        ask_settings: AskSettings = ask_settings_with_dialog,
        ask_format: AskFormat = ask_format_with_dialog,
        thumbnails: ThumbnailProvider | None = None,
        thumbnail_tasks: TaskManager | None = None,
        waveforms: WaveformProvider | None = None,
        music: MusicAnalyzer | None = None,
        frames: FrameReader | None = None,
        visual_tasks: TaskManager | None = None,
        preview_player: PreviewPlayer | None = None,
        preview_audio_player: PreviewPlayer | None = None,
        export: ExportService | None = None,
        export_tasks: TaskManager | None = None,
        highlights: HighlightFinder | None = None,
        analysis_tasks: TaskManager | None = None,
        models: ModelManager | None = None,
        model_tasks: TaskManager | None = None,
        library: LibraryUseCases | None = None,
        presets: PresetUseCases | None = None,
        stills_folder: Path | None = None,
        effects_folder: Path | None = None,
        effects_lane: VideoLane | None = None,
        effect_tasks: TaskManager | None = None,
        cache: CacheStore | None = None,
        ask_clear_cache: AskClear = ask_clear_with_dialog,
        recovery: RecoveryStore | None = None,
        ask_recovery: AskRecovery = ask_recovery_with_dialog,
        licenses_folder: Path | None = None,
        show_about: ShowAbout = show_about_dialog,
    ) -> None:
        super().__init__()
        self.setWindowTitle(APP_TITLE)
        self.resize(1280, 800)
        self.setMinimumSize(960, 600)
        self.setStyleSheet(WINDOW_STYLESHEET)

        self._recent = recent_projects
        self._licenses_folder = licenses_folder
        self._show_about = show_about
        self._settings = settings
        self._prompts = prompts or QtUserPrompts(self)
        self._ask_new_project = ask_new_project
        self._ask_settings = ask_settings
        self._ask_format = ask_format
        self._runner = TaskRunner(tasks, self)
        self._recent_request = 0
        self._importer = media_import
        self._media_check_request = 0
        self._checked_media: tuple | None = None
        self._thumbnails = thumbnails
        self._export = export or ExportService(None, "Exportação indisponível.")
        self._export_runner = TaskRunner(export_tasks or tasks, self)
        self._thumbnail_runner = TaskRunner(thumbnail_tasks or tasks, self)
        self.clip_visuals = ClipVisuals(
            thumbnails, waveforms, TaskRunner(visual_tasks or tasks, self), self
        )
        self.workspace = Workspace(projects, self._prompts)
        self.io = ProjectIo(self.workspace, self._runner, self._prompts, self.statusBar())
        self.recovery = RecoveryController(
            self.workspace, recovery, self._runner, self._prompts, self, ask_recovery
        )
        self.cache = CacheController(
            cache, self._runner, self._prompts, self.statusBar(), self, ask_clear_cache
        )
        self._shown_document: ProjectDocument | None = None

        self.start_screen = StartScreen()
        self.editor_screen = EditorScreen()
        self._stack = QStackedWidget()
        self._stack.addWidget(self.start_screen)
        self._stack.addWidget(self.editor_screen)
        self.setCentralWidget(self._stack)
        self.importing = MediaImportController(
            media_import,
            self._runner,
            self._prompts,
            self.workspace,
            self.editor_screen.media_panel,
            self,
        )
        self.importing.changed.connect(self._update_import_controls)
        self.media_thumbnails = MediaThumbnails(
            self._thumbnails, self._thumbnail_runner, self.editor_screen.media_panel, self
        )

        # dois players de vídeo: o próximo trecho fica aberto enquanto o atual toca
        self._preview_player = preview_player or VideoLane(
            QtPreviewPlayer(self), QtPreviewPlayer(self)
        )
        if preview_audio_player is None and preview_player is None:  # testes injetam os dois
            preview_audio_player = QtPreviewPlayer(self, video=False)
        self.preview = PreviewController(
            self._preview_player,
            self.editor_screen.media_panel.is_missing,
            self,
            extra_player=preview_audio_player,
        )
        self._connect_preview()
        self.editor_screen.timeline_panel.view.set_visuals(self.clip_visuals)
        finder = highlights or HighlightFinder(None, "Análise indisponível.")
        # destaques e legendas transcrevem: uma fila só, nunca duas transcrições ao mesmo tempo
        self._analysis_runner = TaskRunner(analysis_tasks or tasks, self)

        def model_missing() -> bool:
            return models is not None and models.can_install and finder.needs_model

        def other_unavailable() -> tuple[str | None, str | None]:
            return (
                None if self._importer.available else self._importer.unavailable_reason,
                None if self._export.available else self._export.unavailable_reason,
            )

        gameplay = build_gameplay_tools(
            finder=finder,
            runner=self._analysis_runner,
            workspace=self.workspace,
            start_screen=self.start_screen,
            editor_screen=self.editor_screen,
            prompts=self._prompts,
            model_missing=model_missing,
            frame_rate=lambda: self._settings.current.new_project_frame_rate,
            import_paths=self.import_paths,
            open_highlights=self._open_highlights,
            export=self.export_video,
            other_unavailable=other_unavailable,
            parent=self,
        )
        self.highlights, self.captions = gameplay.highlights, gameplay.captions
        self.gameplay = gameplay.flow
        self.editor_screen.captions_panel.models_requested.connect(self.show_models)
        self.start_screen.models_requested.connect(self.show_models)
        self._models = models
        self._model_runner = TaskRunner(model_tasks or tasks, self)
        self.models_controller: ModelsController | None = None
        self.editor_screen.highlights_panel.models_requested.connect(self.show_models)
        self.editor_screen.media_panel.media_list.currentItemChanged.connect(
            lambda *_: self.highlights.select_media(
                self.editor_screen.media_panel.selected_media_id()
            )
        )
        self._connect_exact_frames(stills_folder)
        self.framing = build_framing(
            self.editor_screen, self.preview, self._preview_player, self.workspace,
            thumbnails, self._thumbnail_runner, self.highlights,
            lambda text: self.statusBar().showMessage(text, 15_000), self,
        )  # fmt: skip
        self._create_status_bar()
        self._connect_effects(effects_folder, effects_lane, TaskRunner(effect_tasks or tasks, self))
        self._create_actions()
        self._create_top_bar()
        self._connect_start_screen()
        self._connect_media_panel()
        self.workspace.subscribe(self._on_document_changed)
        library = library or LibraryUseCases(None)
        self.library = LibraryController(
            library, self.editor_screen.library_panel, self._prompts,
            self.workspace, import_paths=self.import_paths, place=self.add_to_timeline,
            parent=self,
        )  # fmt: skip
        self.folder_import = connect_folder_import(
            library, self.library, self._prompts, self, importer=media_import,
            thumbnails=thumbnails, runner=self._runner, sample_runner=self._thumbnail_runner,
        )  # fmt: skip
        self.drops = DropController(
            self, self.workspace, self.importing, self.library,
            self.editor_screen.timeline_panel, self._prompts,
            open_project=lambda path: self.io.open(path), photo_frames=self._photo_frames,
        )  # fmt: skip
        self.overlays = build_overlays(
            self.editor_screen,
            self.workspace,
            self._prompts,
            self.library,
            self.captions,
            self.import_paths,
            self,
        )
        presets = presets or PresetUseCases(None)
        presets.fonts = self.library.fonts
        (
            self.silences, self.voice_mix, self.motion, self.cut_sounds, self.presets,
            self.beats,
            self.suggestions,
        ) = build_automations(
            waveforms, TaskRunner(visual_tasks or tasks, self), self.workspace,
            self.editor_screen.timeline_panel, self._prompts, self,
            library=library, importer=media_import, presets=presets, music=music,
            frames=frames,
            pause=lambda: self.preview.pause(),
            report=lambda text: self.statusBar().showMessage(text, 15_000),
        )  # fmt: skip
        self._on_document_changed(None)
        self.exporter.check()

    # --- preview ---
    def _connect_preview(self) -> None:
        panel = self.editor_screen.preview_panel
        view = self.editor_screen.timeline_panel.view
        panel.set_video_widget(self._preview_player.video_widget())
        panel.play_toggled.connect(self.preview.toggle)
        view.playhead_changed.connect(self.preview.set_frame)
        self.preview.frame_changed.connect(view.set_playhead)
        self.preview.playing_changed.connect(panel.set_playing)
        self.preview.message_changed.connect(panel.show_message)
        self.live_captions = LiveCaptions(self)
        self.preview.state_changed.connect(self.live_captions.update)
        self.live_captions.text_changed.connect(panel.show_caption)
        self.live_captions.available_changed.connect(panel.set_captions_available)

    def _connect_effects(self, folder, lane: VideoLane | None, runner: TaskRunner) -> None:
        """Efeitos com o vídeo tocando (sem pasta de cache, só pausado)."""
        self.effects = None
        if folder is None:
            return
        self.effects = build_effect_preview(
            self.preview, self._preview_player,
            lane or VideoLane(QtPreviewPlayer(self), QtPreviewPlayer(self)),
            self.editor_screen.preview_panel, self._export, runner, folder,
            suspended=lambda: self.exporter.busy, parent=self,
        )  # fmt: skip
        self.exporter.changed.connect(self.effects.preparer.pump)

    # --- exportação ---
    def _create_status_bar(self) -> None:
        self.exporter = ExportController(
            self._export,
            self._export_runner,
            self._prompts,
            self.workspace,
            self.statusBar(),
            before_export=self.preview.pause,
            parent=self,
        )
        self.exporter.changed.connect(self._export_changed)
        self.export_progress = self.exporter.progress
        self.export_cancel_button = self.exporter.cancel_button

    @property
    def _export_task(self) -> TaskHandle | None:
        return self.exporter.task

    def _export_changed(self) -> None:
        self._update_export_action()
        self.gameplay.refresh()  # a verificação pode ter desligado a exportação

    def export_video(self, suggested: Path | None = None) -> None:
        self.exporter.export(suggested)

    def cancel_export(self) -> None:
        self.exporter.cancel()

    def _update_history_actions(self) -> None:
        history = self.workspace.history
        for item, verb, label in (
            (self.undo_action, "&Desfazer", history.undo_label),
            (self.redo_action, "&Refazer", history.redo_label),
        ):
            item.setEnabled(label is not None)
            item.setText(f"{verb}: {label}" if label else verb)
        self.editor_screen.timeline_panel.set_history(history.undo_label, history.redo_label)

    def _update_project_actions(self) -> None:
        """Enquanto abre ou salva em background, nada de trocar, fechar ou salvar de novo."""
        has_document = self.workspace.document is not None
        free = not self.io.busy
        for item in (self.new_action, self.open_action):
            item.setEnabled(free)
        for item in (
            self.save_action,
            self.save_as_action,
            self.close_project_action,
            self.format_action,
        ):
            item.setEnabled(has_document and free)
        self.editing.set_enabled(has_document)
        self._update_export_action()

    def _update_export_action(self) -> None:
        reason = None if self._export.available else self._export.unavailable_reason
        self.editor_screen.set_export_unavailable(reason)
        self.export_action.setStatusTip(reason or "")
        self.export_button.setToolTip(reason or self.shortcuts.hint("Exportar vídeo", "export"))
        document = self.workspace.document
        self.export_action.setEnabled(
            document is not None
            and document.project.timeline.has_clips
            and self._export.available
            and self._export_task is None
            and not self.io.busy
        )
        self.export_button.setEnabled(self.export_action.isEnabled())
        self.export_button.setVisible(document is not None)

    def _connect_exact_frames(self, folder: Path | None) -> None:
        """Sem pasta de cache (testes simples), o preview fica só com o player."""
        self.photos = PhotoPictures(self._thumbnail_runner, self)
        self.preview.state_changed.connect(self.photos.update)
        self.photos.changed.connect(self.editor_screen.preview_panel.show_photo)
        self.photos.failed.connect(self.editor_screen.preview_panel.show_photo_failed)
        if folder is None:
            return
        self.exact_frames = ExactFrames(self._export, self._thumbnail_runner, folder, self)
        panel = self.editor_screen.preview_panel
        self.preview.state_changed.connect(self.exact_frames.update)
        self.exact_frames.image_ready.connect(panel.show_still)
        self.exact_frames.cleared.connect(panel.clear_still)
        self.captions.use_samples(CaptionSamples(
            self.workspace, self._export, self._thumbnail_runner,
            folder.with_name("preview_captions"), self,
        ), self.preview.pause)  # fmt: skip
        self.editor_screen.inspector.transition.samples_requested.connect(
            lambda _clip_id: self.preview.pause()
        )
        self.transition_samples = TransitionSamples(
            self.editor_screen.inspector.transition, self.workspace, self._export,
            self._thumbnail_runner, folder.with_name("preview_transitions"), self,
        )  # fmt: skip

        def open_samples(clip_id: str) -> None:
            self.preview.pause()
            self.transition_samples.open(clip_id)

        connect_transitions_button(self.editor_screen.timeline_panel, self.workspace, open_samples)

    # --- propriedades e marcadores ---
    def _connect_properties(self) -> None:
        inspector = self.editor_screen.inspector
        inspector.speed_changed.connect(
            lambda clip_id, speed: self.workspace.run_timeline(SetSpeed(clip_id, speed))
        )
        self.speed_ramp = SpeedRampController(
            self.workspace, self, lambda: self.editor_screen.timeline_panel.view.playhead,
            self._prompts.show_error, self.preview.pause,
        )  # fmt: skip
        inspector.ramp_requested.connect(self.speed_ramp.open)

        def change_transition(clip_id: str, transition: object) -> None:
            if not self.workspace.run_timeline(SetTransition(clip_id, transition)):
                inspector.refresh()  # recusada: o controle volta ao que o projeto tem

        inspector.transition_changed.connect(change_transition)
        connect_track_transitions(
            inspector.transition, self.workspace, self._prompts,
            lambda text: self.statusBar().showMessage(text, 15_000),
        )  # fmt: skip

        def change_animation(clip_id: str, name: str, value: object) -> None:
            if not self.workspace.run_timeline(SetAnimation(clip_id, name, value)):
                inspector.refresh()

        inspector.animation_changed.connect(change_animation)
        inspector.color_changed.connect(
            lambda clip_id, *values: self.workspace.run_timeline(SetColor(clip_id, *values))
        )

        def change_framing(clip_id: str, zoom: int, focus_x: int, focus_y: int) -> None:
            if not self.workspace.run_timeline(SetFraming(clip_id, zoom, focus_x, focus_y)):
                inspector.refresh()

        inspector.framing_changed.connect(change_framing)

        def change_blur(clip_id: str, blur: bool) -> None:
            if not self.workspace.run_timeline(SetBlurBackground(clip_id, blur)):
                inspector.refresh()

        inspector.blur_changed.connect(change_blur)
        connect_effects(
            inspector.effects, self.workspace, self._prompts, inspector.refresh,
            lambda text: self.statusBar().showMessage(text, 15_000),
        )  # fmt: skip
        inspector.volume_changed.connect(
            lambda clip_id, percent: self.workspace.run_timeline(SetVolume(clip_id, percent))
        )
        inspector.fades_changed.connect(
            lambda clip_id, first, last: self.workspace.run_timeline(SetFades(clip_id, first, last))
        )
        view = self.editor_screen.timeline_panel.view
        view.marker_requested.connect(self.add_marker)
        view.marker_rename_requested.connect(self.rename_marker)
        view.marker_remove_requested.connect(self.workspace.remove_marker)
        view.marker_color_requested.connect(
            lambda marker_id, color: self.workspace.update_marker(marker_id, color=color)
        )

    def add_marker(self, frame: int) -> None:
        document = self.workspace.document
        if document is not None:
            number = len(document.project.markers) + 1
            self.workspace.add_marker(frame, f"Marcador {number}")

    def rename_marker(self, marker_id: str) -> None:
        document = self.workspace.document
        if document is None:
            return
        marker = next((m for m in document.project.markers if m.marker_id == marker_id), None)
        if marker is None:
            return
        label = self._prompts.ask_text("Renomear marcador", "Nome", marker.label)
        if label is not None and self.workspace.document is document:
            self.workspace.update_marker(marker_id, label=label)

    # --- ações e menus ---
    def _create_top_bar(self) -> None:
        self.export_button = QPushButton("Exportar")
        self.export_button.setObjectName("primary")
        self.export_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.export_button.clicked.connect(self.export_action.trigger)
        self.menuBar().setCornerWidget(self.export_button, Qt.Corner.TopRightCorner)

    def _create_actions(self) -> None:
        def action(text: str, slot: Callable[[], object]) -> QAction:
            item = QAction(text, self)
            item.triggered.connect(lambda _checked=False: slot())
            return item

        self.undo_action = action("&Desfazer", self.workspace.undo)
        self.redo_action = action("&Refazer", self.workspace.redo)
        timeline = self.editor_screen.timeline_panel
        timeline.undo_requested.connect(self.workspace.undo)
        timeline.redo_requested.connect(self.workspace.redo)
        self.new_action = action("&Novo projeto…", self.new_project)
        self.open_action = action("&Abrir projeto…", lambda: self.io.open())
        self.save_action = action("&Salvar", lambda: self.io.save())
        self.save_as_action = action("Salvar &como…", lambda: self.io.save(as_new=True))
        self.close_project_action = action("&Fechar projeto", self.workspace.close_project)
        self.import_action = action("&Importar mídia…", self.import_media)
        self.export_action = action("&Exportar vídeo…", self.export_video)
        self.models_action = action("&Modelos de IA…", self.show_models)
        self.format_action = action("&Formato do projeto…", self.change_format)
        self.settings_action = action("Confi&gurações…", self.edit_settings)
        self.clear_cache_action = action("&Limpar cache…", self.cache.clear)
        self.clear_cache_action.setEnabled(self.cache.available)
        self.io.changed.connect(self._update_project_actions)
        self.quit_action = action("Sai&r", self.close)
        self.about_action = action(
            "&Sobre o AceClip…", lambda: self._show_about(self, self._licenses_folder)
        )

        file_menu = self.menuBar().addMenu("&Arquivo")
        file_menu.addActions([self.new_action, self.open_action])
        file_menu.addSeparator()
        file_menu.addActions([self.save_action, self.save_as_action])
        file_menu.addSeparator()
        file_menu.addAction(self.close_project_action)
        file_menu.addSeparator()
        file_menu.addAction(self.import_action)
        file_menu.addAction(self.export_action)
        file_menu.addSeparator()
        file_menu.addAction(self.format_action)
        file_menu.addAction(self.models_action)
        file_menu.addAction(self.settings_action)
        file_menu.addAction(self.clear_cache_action)
        file_menu.addSeparator()
        file_menu.addAction(self.quit_action)

        edit_menu = self.menuBar().addMenu("&Editar")
        edit_menu.addActions([self.undo_action, self.redo_action])

        edit_menu.addSeparator()
        self.quick_cuts = QuickCuts(self.workspace, timeline)
        self.editing = EditingActions(
            self.editor_screen, lambda: self.preview.toggle(), self.quick_cuts.run, self
        )
        edit_menu.addActions(self.editing.all)
        edit_menu.addSeparator()
        self.shortcuts_action = action("A&talhos do teclado…", lambda: self.shortcuts.open())
        edit_menu.addAction(self.shortcuts_action)
        self.shortcuts = ShortcutsController(
            self._settings,
            self._prompts,
            self.editing.by_id
            | {
                "undo": self.undo_action,
                "redo": self.redo_action,
                "new": self.new_action,
                "open": self.open_action,
                "save": self.save_action,
                "save_as": self.save_as_action,
                "import": self.import_action,
                "export": self.export_action,
                "settings": self.settings_action,
                "quit": self.quit_action,
            },
            self,
        )
        self.shortcuts.changed.connect(self._show_shortcuts)
        self._show_shortcuts()

        help_menu = self.menuBar().addMenu("A&juda")
        help_menu.addAction(self.about_action)

    def _show_shortcuts(self) -> None:
        self.editor_screen.timeline_panel.show_shortcuts(self.shortcuts.hint)
        if hasattr(self, "export_button"):  # a barra de cima é montada depois das ações
            self._update_export_action()

    def _connect_start_screen(self) -> None:
        self.start_screen.new_requested.connect(self.new_project)
        self.start_screen.open_requested.connect(lambda: self.io.open())
        self.start_screen.recent_activated.connect(self._open_recent)
        self.start_screen.recent_remove_requested.connect(self._remove_recent)
        self.start_screen.clear_recent_requested.connect(self._clear_recent)

    def _connect_media_panel(self) -> None:
        panel = self.editor_screen.media_panel
        panel.import_requested.connect(self.import_media)
        panel.cancel_requested.connect(self.cancel_import)
        panel.remove_requested.connect(self.workspace.remove_many_media)
        self._connect_properties()
        panel.add_to_timeline_requested.connect(self.add_to_timeline)
        panel.add_many_requested.connect(self.add_many_to_timeline)
        self.editor_screen.timeline_panel.command_requested.connect(self.workspace.run_timeline)

    def add_to_timeline(self, media_id: str) -> None:
        document = self.workspace.document
        if document is not None:
            playhead = self.editor_screen.timeline_panel.view.playhead
            self.workspace.run_timeline(
                add_media_command(document.project, media_id, playhead, self._photo_frames())
            )

    def add_many_to_timeline(self, media_ids: list[str]) -> None:
        if self.workspace.document is not None:
            playhead = self.editor_screen.timeline_panel.view.playhead
            self.workspace.run_timeline(
                AddManyToTimeline(tuple(media_ids), playhead, self._photo_frames())
            )

    def _photo_frames(self) -> int:
        seconds = self.editor_screen.media_panel.photo_spin.value()
        rate = self.workspace.document.project.frame_rate
        return max(1, round(seconds * rate.as_float()))

    # --- importação ---
    def import_media(self) -> None:
        self.importing.choose_and_import()

    def import_paths(
        self, paths: list[Path], on_done: Callable[[ImportBatch], None] | None = None
    ) -> bool:
        return self.importing.import_paths(paths, on_done)

    def cancel_import(self) -> None:
        self.importing.cancel()

    @property
    def _import_task(self) -> TaskHandle[ImportBatch] | None:
        return self.importing.task

    def _update_import_controls(self) -> None:
        enabled = self.importing.can_import
        self.import_action.setEnabled(enabled)
        self.editor_screen.media_panel.import_button.setEnabled(enabled)

    def _check_missing_media(self, document: ProjectDocument) -> None:
        """Verifica em background: unidades de rede desconectadas demoram a responder."""
        sources = document.project.media
        signature = tuple((source.media_id, source.path) for source in sources)
        if signature == self._checked_media:
            return  # edições na timeline não precisam consultar o disco de novo
        self._checked_media = signature
        self._media_check_request += 1
        request = self._media_check_request
        if not sources:
            return

        def check() -> set[str]:
            return {source.media_id for source in sources if not source.path.is_file()}

        def show(missing: set[str]) -> None:
            if request == self._media_check_request:
                self.editor_screen.media_panel.mark_missing(missing)
                self.preview.schedule_refresh()

        self._runner.run("Verificar mídias", check, show, lambda _message: None)

    def _reset_thumbnails(self) -> None:
        self.media_thumbnails.reset()
        self._checked_media = None
        self.editor_screen.media_panel.reset()

    # --- fluxos ---
    def new_project(self) -> bool:
        request = self._ask_new_project(self._settings.current, self)
        if request is None:
            return False
        return self.workspace.new_project(request.name, request.frame_rate, request.resolution)

    def show_models(self) -> None:
        """Janela não modal: um download continua com ela fechada (e é cancelado ao sair)."""
        if self.models_controller is None:
            manager = self._models or ModelManager(None, unavailable_reason="Indisponível.")
            dialog = ModelsDialog(CATALOG, self)
            self.models_controller = ModelsController(
                dialog,
                manager,
                self._model_runner,
                self._prompts,
                on_changed=self._models_changed,
                in_use=lambda: self.highlights.busy or self.captions.busy,
            )
        self.models_controller.refresh()
        dialog = self.models_controller.dialog
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def _models_changed(self) -> None:
        self.highlights.select_media(self.editor_screen.media_panel.selected_media_id())
        self.captions.update_availability()
        self.gameplay.refresh()

    def _open_highlights(self, media_id: str) -> None:
        """Seleciona a mídia na lista (o painel de destaques segue a seleção) e abre a aba."""
        media_list = self.editor_screen.media_panel.media_list
        for row in range(media_list.count()):
            if media_list.item(row).data(Qt.ItemDataRole.UserRole) == media_id:
                media_list.setCurrentRow(row)
                break
        self.editor_screen.left_tabs.setCurrentWidget(self.editor_screen.highlights_panel)
        self.framing.start_gameplay()

    def change_format(self) -> bool:
        document = self.workspace.document
        if document is None:
            return False
        choice = self._ask_format(document.project.resolution, self)
        if choice is None or self.workspace.document is not document:
            return False
        return self.workspace.change_format(choice.resolution, choice.fill)

    def edit_settings(self) -> None:
        current = self._settings.current
        choice = self._ask_settings(current, self)
        if choice is None:
            return
        try:
            self._settings.update(
                new_project_frame_rate=choice.new_project_frame_rate,
                new_project_resolution=choice.new_project_resolution,
                recent_projects_limit=choice.recent_projects_limit,
                export_with_gpu=choice.export_with_gpu,
            )
        except PreferencesOperationError as error:
            self._prompts.show_error("Configurações", error.message)
            return
        limit_changed = choice.recent_projects_limit != current.recent_projects_limit
        if limit_changed and self.current_screen is self.start_screen:
            self.refresh_recent_projects()

    def refresh_recent_projects(self) -> None:
        """Carrega a lista em background: checar arquivos pode demorar (unidades de rede)."""
        self._recent_request += 1
        request = self._recent_request

        def show(entries: list[RecentProjectEntry]) -> None:
            if request == self._recent_request:  # ignora respostas antigas
                self.start_screen.set_entries(entries)

        def fail(message: str) -> None:
            if request == self._recent_request:
                self.start_screen.set_error(message)

        self.start_screen.set_loading()
        self._runner.run("Projetos recentes", self._recent.list, show, fail)

    def _open_recent(self, entry: RecentProjectEntry) -> None:
        if not entry.exists:
            if self._prompts.confirm(
                "Projeto não encontrado",
                f"O arquivo não foi encontrado:\n{entry.path}\n\nRemover da lista de recentes?",
            ):
                self._remove_recent(entry)
            return
        self.io.open(entry.path)

    def _remove_recent(self, entry: RecentProjectEntry) -> None:
        self._change_recent(lambda: self._recent.remove(entry.path))

    def _clear_recent(self) -> None:
        if self._prompts.confirm("Limpar lista", "Remover todos os projetos recentes da lista?"):
            self._change_recent(self._recent.clear)

    def _change_recent(self, change: Callable[[], None]) -> None:
        try:
            change()
        except PreferencesOperationError as error:
            self._prompts.show_error("Projetos recentes", error.message)
        self.refresh_recent_projects()

    # --- estado ---
    def _on_document_changed(self, document: ProjectDocument | None) -> None:
        self._update_project_actions()
        panel = self.editor_screen.media_panel
        if document is not self._shown_document:
            # Outro projeto (ou nenhum): a leitura em andamento não interessa mais.
            self.cancel_import()
            self._reset_thumbnails()
            self.clip_visuals.reset()
            self.highlights.reset()
            self.captions.reset()
            self.framing.document_changed()
            self.preview.clear()
            self._media_check_request += 1  # respostas do projeto anterior não valem mais
            self.editor_screen.timeline_panel.reset()
            if document is None:
                self.editor_screen.timeline_panel.show_project(None)
            panel.set_status("" if self._importer.available else self._importer.unavailable_reason)
            self._shown_document = document
        self._update_import_controls()
        self._update_export_action()
        self._update_history_actions()
        self.highlights.refresh()
        self.captions.refresh()
        if document is None:
            self.setWindowTitle(APP_TITLE)
            self.setWindowModified(False)
            self._stack.setCurrentWidget(self.start_screen)
            self.refresh_recent_projects()
            return
        self.setWindowTitle(f"{document.display_name}[*] — {APP_TITLE}")
        self.setWindowModified(document.has_unsaved_changes)
        self.editor_screen.show_document(document)
        self._stack.setCurrentWidget(self.editor_screen)
        self._check_missing_media(document)
        self.media_thumbnails.refresh(document)
        self.preview.set_project(document.project)

    @property
    def current_screen(self) -> QWidget:
        return self._stack.currentWidget()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._export_task is not None and not self._prompts.confirm(
            "Exportação em andamento", "Cancelar a exportação e sair?"
        ):
            event.ignore()
            return
        if self.workspace.release_current():
            self.recovery.finish()  # o usuário já decidiu sobre o que não estava salvo
            self.cancel_export()
            self.preview.clear()
            event.accept()
        else:
            event.ignore()
