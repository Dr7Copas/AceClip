"""Janela principal: alterna entre a tela inicial e a tela do projeto.

Uma única janela com ``QStackedWidget`` (sem janelas de topo extras). Os fluxos
(novo/abrir/salvar/fechar e a pergunta sobre alterações não salvas) ficam em
``Workspace``; aqui só se liga menus, telas e diálogos.
"""

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QCloseEvent, QKeySequence
from PySide6.QtWidgets import (
    QDialog,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QWidget,
)

from app.application.commands.timeline import (
    AddMediaToTimeline,
    SetAnimation,
    SetColor,
    SetFades,
    SetFraming,
    SetSpeed,
    SetTransition,
    SetVolume,
)
from app.application.ports import ThumbnailProvider, UserPrompts, WaveformProvider
from app.application.task_manager import TaskContext, TaskHandle, TaskManager, TaskProgress
from app.application.use_cases import (
    CaptionGenerator,
    ExportService,
    HighlightFinder,
    ImportBatch,
    MediaImporter,
    ModelManager,
    PreferencesOperationError,
    ProjectDocument,
    ProjectUseCases,
    RecentProjectEntry,
    RecentProjectsUseCases,
    SettingsUseCases,
    Workspace,
    gameplay_clips,
    safe_file_name,
)
from app.domain.export.plan import RenderError
from app.domain.media import MediaSource
from app.domain.models import CATALOG
from app.domain.preferences import AppSettings
from app.domain.project import Resolution
from app.ui.captions import CaptionsController
from app.ui.dialogs import (
    NewProjectDialog,
    NewProjectRequest,
    QtUserPrompts,
    SettingsChoice,
    SettingsDialog,
)
from app.ui.dialogs.format_dialog import FormatChoice, FormatDialog
from app.ui.gameplay import GameplayFlow
from app.ui.highlights import HighlightsController
from app.ui.models import ModelsController, ModelsDialog
from app.ui.preview import PreviewController, PreviewPlayer, QtPreviewPlayer
from app.ui.preview.captions import LiveCaptions
from app.ui.preview.exact import ExactFrames
from app.ui.screens import EditorScreen, StartScreen
from app.ui.style import WINDOW_STYLESHEET
from app.ui.tasks import TaskRunner
from app.ui.timeline.visuals import ClipVisuals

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


def _import_summary(added: int, skipped: int, failed: int) -> str:
    parts = [f"{added} arquivo(s) importado(s)"]
    if skipped:
        parts.append(f"{skipped} já estava(m) no projeto")
    if failed:
        parts.append(f"{failed} com erro")
    return "; ".join(parts) + "."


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
        visual_tasks: TaskManager | None = None,
        preview_player: PreviewPlayer | None = None,
        export: ExportService | None = None,
        export_tasks: TaskManager | None = None,
        highlights: HighlightFinder | None = None,
        analysis_tasks: TaskManager | None = None,
        models: ModelManager | None = None,
        model_tasks: TaskManager | None = None,
        stills_folder: Path | None = None,
    ) -> None:
        super().__init__()
        self.setWindowTitle(APP_TITLE)
        self.resize(1280, 800)
        self.setMinimumSize(960, 600)
        self.setStyleSheet(WINDOW_STYLESHEET)

        self._recent = recent_projects
        self._settings = settings
        self._prompts = prompts or QtUserPrompts(self)
        self._ask_new_project = ask_new_project
        self._ask_settings = ask_settings
        self._ask_format = ask_format
        self._runner = TaskRunner(tasks, self)
        self._recent_request = 0
        self._importer = media_import
        self._import_task: TaskHandle[ImportBatch] | None = None
        self._media_check_request = 0
        self._checked_media: tuple | None = None
        self._last_media_dir: Path | None = None
        self._thumbnails = thumbnails
        self._export = export or ExportService(None, "Exportação indisponível.")
        self._export_runner = TaskRunner(export_tasks or tasks, self)
        self._export_task: TaskHandle | None = None
        self._thumbnail_runner = TaskRunner(thumbnail_tasks or tasks, self)
        self._thumbnail_tasks: dict[str, TaskHandle] = {}
        self.clip_visuals = ClipVisuals(
            thumbnails, waveforms, TaskRunner(visual_tasks or tasks, self), self
        )
        self._thumbnails_done: set[str] = set()  # prontas ou sem miniatura: não repetir
        self.workspace = Workspace(projects, self._prompts)
        self._shown_document: ProjectDocument | None = None

        self.start_screen = StartScreen()
        self.editor_screen = EditorScreen()
        self._stack = QStackedWidget()
        self._stack.addWidget(self.start_screen)
        self._stack.addWidget(self.editor_screen)
        self.setCentralWidget(self._stack)

        self._preview_player = preview_player or QtPreviewPlayer(self)
        self.preview = PreviewController(
            self._preview_player, self.editor_screen.media_panel.is_missing, self
        )
        self._connect_preview()
        self.editor_screen.timeline_panel.view.set_visuals(self.clip_visuals)
        finder = highlights or HighlightFinder(None, "Análise indisponível.")
        # destaques e legendas transcrevem: uma fila só, nunca duas transcrições ao mesmo tempo
        self._analysis_runner = TaskRunner(analysis_tasks or tasks, self)
        self.highlights = HighlightsController(
            self.editor_screen.highlights_panel,
            finder,
            self._analysis_runner,
            self.workspace,
            self.editor_screen.timeline_panel.view,
            self,
            model_missing=lambda: models is not None and models.can_install and finder.needs_model,
        )
        self.captions = CaptionsController(
            self.editor_screen.captions_panel,
            CaptionGenerator(finder),
            self._analysis_runner,
            self.workspace,
            self.editor_screen.timeline_panel.view,
            self._prompts,
            self,
            model_missing=lambda: models is not None and models.can_install and finder.needs_model,
        )
        self.editor_screen.captions_panel.models_requested.connect(self.show_models)
        self.gameplay = GameplayFlow(
            self.start_screen,
            self._prompts,
            self.workspace,
            self.highlights,
            self.captions,
            frame_rate=lambda: self._settings.current.new_project_frame_rate,
            import_paths=self.import_paths,
            open_highlights=self._open_highlights,
            export=self.export_video,
            unavailable=lambda: gameplay_clips.unavailable_reason(
                None if self._importer.available else self._importer.unavailable_reason,
                finder.unavailable_reason,
                None if self._export.available else self._export.unavailable_reason,
            ),
            model_missing=lambda: models is not None and models.can_install and finder.needs_model,
            parent=self,
        )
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
        self._create_status_bar()
        self._create_actions()
        self._create_top_bar()
        self._connect_start_screen()
        self._connect_media_panel()
        self.workspace.subscribe(self._on_document_changed)
        self._on_document_changed(None)
        self._check_export()

    # --- preview ---
    def _connect_preview(self) -> None:
        panel = self.editor_screen.preview_panel
        view = self.editor_screen.timeline_panel.view
        panel.set_video_widget(self._preview_player.video_widget())
        panel.play_toggled.connect(self.preview.toggle)
        view.play_requested.connect(self.preview.toggle)
        view.playhead_changed.connect(self.preview.set_frame)
        self.preview.frame_changed.connect(view.set_playhead)
        self.preview.playing_changed.connect(panel.set_playing)
        self.preview.message_changed.connect(panel.show_message)
        self.live_captions = LiveCaptions(self)
        self.preview.state_changed.connect(self.live_captions.update)
        self.live_captions.text_changed.connect(panel.show_caption)
        self.live_captions.available_changed.connect(panel.set_captions_available)

    # --- exportação ---
    def _create_status_bar(self) -> None:
        self.export_progress = QProgressBar()
        self.export_progress.setRange(0, 100)
        self.export_progress.setFixedWidth(220)
        self.export_cancel_button = QPushButton("Cancelar exportação")
        self.export_cancel_button.clicked.connect(self.cancel_export)
        for widget in (self.export_progress, self.export_cancel_button):
            widget.hide()
            self.statusBar().addPermanentWidget(widget)

    def _check_export(self) -> None:
        """Detecta já na abertura se o FFmpeg consegue exportar, sem travar a janela."""
        if not self._export.available:
            return

        def check(context: TaskContext) -> None:
            self._export.check(context.raise_if_cancelled)

        def failed(message: str) -> None:
            self._export.disable(message)
            self._update_export_action()
            self.gameplay.refresh()
            self.statusBar().showMessage(f"Exportação desabilitada: {message}")

        self._export_runner.run_with_context(
            "Verificar exportação", check, lambda _result: None, failed
        )

    def export_video(self, suggested: Path | None = None) -> None:
        document = self.workspace.document
        if document is None or self._export_task is not None or not self._export.available:
            return
        if suggested is None:
            name = f"{safe_file_name(document.display_name)}.mp4"
            suggested = (document.path.parent if document.path else Path.home()) / name
        output = self._prompts.choose_export_path(suggested)
        if output is None or self.workspace.document is not document:
            return
        try:
            plan, output = self._export.prepare(document.project, output)
        except RenderError as error:
            self._prompts.show_error("Exportar vídeo", str(error))
            return
        self.preview.pause()

        def render(context: TaskContext) -> Path:
            def report(frames: int) -> None:
                fraction = frames / plan.total_frames
                context.report_progress(fraction, f"Exportando… {fraction:.0%}")

            return self._export.run(plan, output, report, context.raise_if_cancelled)

        def progress(value: TaskProgress) -> None:
            self.export_progress.setValue(int((value.fraction or 0) * 100))
            self.statusBar().showMessage(value.message)

        def finished(path: Path) -> None:
            self._end_export(f"Vídeo exportado: {path}")

        def failed(message: str) -> None:
            self._end_export("A exportação falhou.")
            self._prompts.show_error("Exportar vídeo", message)

        def cancelled() -> None:
            self._end_export("Exportação cancelada.")

        self.export_progress.setValue(0)
        self.export_progress.show()
        self.export_cancel_button.show()
        self.statusBar().showMessage("Exportando…")
        self._export_task = self._export_runner.run_with_context(
            "Exportação", render, finished, failed, on_cancel=cancelled, on_progress=progress
        )
        self._update_export_action()

    def cancel_export(self) -> None:
        if self._export_task is not None:
            self._export_task.cancel()

    def _end_export(self, message: str) -> None:
        self._export_task = None
        self.export_progress.hide()
        self.export_cancel_button.hide()
        self.statusBar().showMessage(message)
        self._update_export_action()

    def _update_history_actions(self) -> None:
        history = self.workspace.history
        for item, verb, label in (
            (self.undo_action, "&Desfazer", history.undo_label),
            (self.redo_action, "&Refazer", history.redo_label),
        ):
            item.setEnabled(label is not None)
            item.setText(f"{verb}: {label}" if label else verb)
        self.editor_screen.timeline_panel.set_history(history.undo_label, history.redo_label)

    def _update_export_action(self) -> None:
        reason = None if self._export.available else self._export.unavailable_reason
        self.editor_screen.set_export_unavailable(reason)
        self.export_action.setStatusTip(reason or "")
        self.export_button.setToolTip(reason or "Exportar vídeo (Ctrl+E)")
        document = self.workspace.document
        self.export_action.setEnabled(
            document is not None
            and document.project.timeline.has_clips
            and self._export.available
            and self._export_task is None
        )
        self.export_button.setEnabled(self.export_action.isEnabled())
        self.export_button.setVisible(document is not None)

    def _connect_exact_frames(self, folder: Path | None) -> None:
        """Sem pasta de cache (testes simples), o preview fica só com o player."""
        if folder is None:
            return
        self.exact_frames = ExactFrames(self._export, self._thumbnail_runner, folder, self)
        panel = self.editor_screen.preview_panel
        self.preview.state_changed.connect(self.exact_frames.update)
        self.exact_frames.image_ready.connect(panel.show_still)
        self.exact_frames.cleared.connect(panel.clear_still)

    # --- propriedades e marcadores ---
    def _connect_properties(self) -> None:
        inspector = self.editor_screen.inspector
        inspector.speed_changed.connect(
            lambda clip_id, speed: self.workspace.run_timeline(SetSpeed(clip_id, speed))
        )

        def change_transition(clip_id: str, transition: object) -> None:
            if not self.workspace.run_timeline(SetTransition(clip_id, transition)):
                inspector.refresh()  # recusada: o controle volta ao que o projeto tem

        inspector.transition_changed.connect(change_transition)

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
        def action(text: str, slot: Callable[[], object], shortcut=None) -> QAction:
            item = QAction(text, self)
            if shortcut is not None:
                item.setShortcut(shortcut)
            item.triggered.connect(lambda _checked=False: slot())
            return item

        self.undo_action = action("&Desfazer", self.workspace.undo)
        self.undo_action.setShortcuts([QKeySequence("Ctrl+Z")])
        self.redo_action = action("&Refazer", self.workspace.redo)
        self.redo_action.setShortcuts([QKeySequence("Ctrl+Y"), QKeySequence("Ctrl+Shift+Z")])
        timeline = self.editor_screen.timeline_panel
        timeline.undo_requested.connect(self.workspace.undo)
        timeline.redo_requested.connect(self.workspace.redo)
        self.new_action = action("&Novo projeto…", self.new_project, QKeySequence.StandardKey.New)
        self.open_action = action(
            "&Abrir projeto…", self.workspace.open_project, QKeySequence.StandardKey.Open
        )
        self.save_action = action("&Salvar", self.workspace.save, QKeySequence.StandardKey.Save)
        self.save_as_action = action(
            "Salvar &como…", self.workspace.save_as, QKeySequence("Ctrl+Shift+S")
        )
        self.close_project_action = action("&Fechar projeto", self.workspace.close_project)
        self.import_action = action("&Importar mídia…", self.import_media, QKeySequence("Ctrl+I"))
        self.export_action = action("&Exportar vídeo…", self.export_video, QKeySequence("Ctrl+E"))
        self.models_action = action("&Modelos de IA…", self.show_models)
        self.format_action = action("&Formato do projeto…", self.change_format)
        self.settings_action = action("Confi&gurações…", self.edit_settings, QKeySequence("Ctrl+,"))
        self.quit_action = action("Sai&r", self.close, QKeySequence("Ctrl+Q"))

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
        file_menu.addSeparator()
        file_menu.addAction(self.quit_action)

        edit_menu = self.menuBar().addMenu("&Editar")
        edit_menu.addActions([self.undo_action, self.redo_action])

    def _connect_start_screen(self) -> None:
        self.start_screen.new_requested.connect(self.new_project)
        self.start_screen.open_requested.connect(lambda: self.workspace.open_project())
        self.start_screen.recent_activated.connect(self._open_recent)
        self.start_screen.recent_remove_requested.connect(self._remove_recent)
        self.start_screen.clear_recent_requested.connect(self._clear_recent)

    def _connect_media_panel(self) -> None:
        panel = self.editor_screen.media_panel
        panel.import_requested.connect(self.import_media)
        panel.cancel_requested.connect(self.cancel_import)
        panel.remove_requested.connect(self.workspace.remove_media)
        self._connect_properties()
        panel.add_to_timeline_requested.connect(self.add_to_timeline)
        self.editor_screen.timeline_panel.command_requested.connect(self.workspace.run_timeline)

    def add_to_timeline(self, media_id: str) -> None:
        self.workspace.run_timeline(AddMediaToTimeline(media_id))

    # --- importação ---
    def import_media(self) -> None:
        document = self.workspace.document
        if document is None or self._import_task is not None or not self._importer.available:
            return
        project_dir = document.path.parent if document.path else None
        paths = self._prompts.choose_media_files(self._last_media_dir or project_dir)
        if not paths or self.workspace.document is not document:
            return
        self.import_paths(paths)

    def import_paths(
        self, paths: list[Path], on_done: Callable[[ImportBatch], None] | None = None
    ) -> bool:
        """Lê ``paths`` em background e adiciona ao projeto aberto. ``on_done`` roda depois,
        se o projeto ainda for o mesmo. Devolve se a leitura começou."""
        document = self.workspace.document
        if document is None or self._import_task is not None or not self._importer.available:
            return False
        self._last_media_dir = paths[0].parent
        panel = self.editor_screen.media_panel

        def read(context: TaskContext) -> ImportBatch:
            def report(done: int, total: int, name: str) -> None:
                context.report_progress(done / total, f"Lendo {done + 1} de {total}: {name}")

            return self._importer.read(paths, report, context.raise_if_cancelled)

        def finished(batch: ImportBatch) -> None:
            self._end_import()
            added, skipped = self.workspace.add_media(document, batch.sources)
            if self.workspace.document is document:
                panel.set_status(_import_summary(added, skipped, len(batch.failures)))
                if batch.failures:
                    details = "\n".join(f"{f.path.name}: {f.message}" for f in batch.failures)
                    self._prompts.show_error("Importar mídia", details)
                if on_done is not None:
                    on_done(batch)

        def failed(message: str) -> None:
            self._end_import()
            self._prompts.show_error("Importar mídia", message)

        def cancelled() -> None:
            self._end_import()
            if self.workspace.document is document:
                panel.set_status("Importação cancelada.")

        panel.set_busy(True, "Lendo arquivos…")
        self._import_task = self._runner.run_with_context(
            "Importar mídia",
            read,
            finished,
            failed,
            on_cancel=cancelled,
            on_progress=lambda progress: panel.set_status(progress.message),
        )
        self._update_import_controls()
        return True

    def cancel_import(self) -> None:
        if self._import_task is not None:
            self._import_task.cancel()

    def _end_import(self) -> None:
        self._import_task = None
        self.editor_screen.media_panel.set_busy(False)
        self._update_import_controls()

    def _update_import_controls(self) -> None:
        enabled = (
            self.workspace.document is not None
            and self._importer.available
            and self._import_task is None
        )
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

    # --- miniaturas ---
    def _refresh_thumbnails(self, document: ProjectDocument) -> None:
        if self._thumbnails is None:
            return
        sources = {source.media_id: source for source in document.project.media}
        for media_id in list(self._thumbnail_tasks):
            if media_id not in sources:  # mídia removida
                self._thumbnail_tasks.pop(media_id).cancel()
        for media_id, source in sources.items():
            if media_id not in self._thumbnails_done and media_id not in self._thumbnail_tasks:
                self._request_thumbnail(source)

    def _request_thumbnail(self, source: MediaSource) -> None:
        provider = self._thumbnails
        media_id = source.media_id

        def create(context: TaskContext) -> Path | None:
            return provider.thumbnail(source, context.raise_if_cancelled)

        def done(path: Path | None) -> None:
            if self._thumbnail_tasks.pop(media_id, None) is None:
                return  # pedido cancelado: o projeto mudou
            self._thumbnails_done.add(media_id)
            if path is not None:
                self.editor_screen.media_panel.set_thumbnail(media_id, path)

        def failed(_message: str) -> None:
            if self._thumbnail_tasks.pop(media_id, None) is not None:
                self._thumbnails_done.add(media_id)  # fica o espaço reservado; detalhe no log

        self._thumbnail_tasks[media_id] = self._thumbnail_runner.run_with_context(
            "Miniatura", create, done, failed
        )

    def _reset_thumbnails(self) -> None:
        for handle in self._thumbnail_tasks.values():
            handle.cancel()
        self._thumbnail_tasks.clear()
        self._thumbnails_done.clear()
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
        self.workspace.open_project(entry.path)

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
        has_document = document is not None
        for item in (
            self.save_action,
            self.save_as_action,
            self.close_project_action,
            self.format_action,
        ):
            item.setEnabled(has_document)
        panel = self.editor_screen.media_panel
        if document is not self._shown_document:
            # Outro projeto (ou nenhum): a leitura em andamento não interessa mais.
            self.cancel_import()
            self._reset_thumbnails()
            self.clip_visuals.reset()
            self.highlights.reset()
            self.captions.reset()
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
        self._refresh_thumbnails(document)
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
            self.cancel_export()
            self.preview.clear()
            event.accept()
        else:
            event.ignore()
