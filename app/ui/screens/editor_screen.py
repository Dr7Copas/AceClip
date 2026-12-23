"""Tela do projeto: mídia à esquerda, preview no centro, propriedades à direita e a
timeline embaixo."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QSplitter, QTabWidget, QVBoxLayout, QWidget

from app.application.use_cases import ProjectDocument
from app.domain.project import AceClipProject
from app.ui.captions import CaptionsPanel
from app.ui.highlights import HighlightsPanel
from app.ui.library import LibraryPanel
from app.ui.overlays.panel import OverlaysPanel
from app.ui.preview.panel import PreviewPanel
from app.ui.screens.inspector import Inspector
from app.ui.screens.media_panel import MediaPanel
from app.ui.timeline import TimelinePanel

WIDE_TIMELINE = 200  # altura da timeline com o preview ampliado


class EditorScreen(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 0)

        self.media_panel = MediaPanel()
        self.highlights_panel = HighlightsPanel()
        self.left_tabs = QTabWidget()
        self.left_tabs.addTab(self.media_panel, "Mídia")
        self.left_tabs.addTab(self.highlights_panel, "Destaques")
        self.captions_panel = CaptionsPanel()
        self.left_tabs.addTab(self.captions_panel, "Legendas")
        self.library_panel = LibraryPanel()
        self.left_tabs.addTab(self.library_panel, "Biblioteca")
        self.overlays_panel = OverlaysPanel()
        self.left_tabs.addTab(self.overlays_panel, "Sobreposições")
        self.left_tabs.setDocumentMode(True)
        self.preview_panel = PreviewPanel()
        self.inspector = Inspector()
        self.timeline_panel = TimelinePanel()
        self.left_tabs.setMinimumWidth(316)  # cabem os quatro botões da aba Legendas
        self.preview_panel.setMinimumWidth(320)
        self.inspector.setMinimumWidth(220)

        top = QSplitter(Qt.Orientation.Horizontal)
        for widget, stretch in (
            (self.left_tabs, 2),
            (self.preview_panel, 5),
            (self.inspector, 2),
        ):
            top.addWidget(widget)
            top.setStretchFactor(top.indexOf(widget), stretch)
        top.setChildrenCollapsible(False)
        top.setSizes([330, 640, 290])
        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(top)
        splitter.addWidget(self.timeline_panel)
        splitter.setChildrenCollapsible(False)
        splitter.setSizes([440, 300])
        self._rows = splitter
        self._normal_sizes: list[int] = []  # como estava antes de ampliar o preview
        layout.addWidget(splitter, 1)

        self._project: AceClipProject | None = None
        view = self.timeline_panel.view
        view.selection_changed.connect(lambda _id: self._update_selection())
        view.playhead_changed.connect(lambda _frame: self._update_time())
        view.playhead_changed.connect(self.inspector.set_playhead)
        self.preview_panel.start_requested.connect(lambda: view.set_playhead(0))
        self.preview_panel.end_requested.connect(lambda: view.set_playhead(view.duration))

        # Os rótulos do projeto moram no painel de propriedades.
        inspector = self.inspector
        self.name_label = inspector.name_label
        self.frame_rate_label = inspector.frame_rate_label
        self.resolution_label = inspector.resolution_label
        self.path_label = inspector.path_label
        self.state_label = inspector.state_label
        self.note_label = inspector.note_label

    def set_wide_preview(self, wide: bool) -> None:
        """Só o preview em cima, para enquadrar com mais espaço."""
        self.left_tabs.setVisible(not wide)
        self.inspector.setVisible(not wide)
        if wide:
            self._normal_sizes = self._rows.sizes()
            self._rows.setSizes([sum(self._normal_sizes) - WIDE_TIMELINE, WIDE_TIMELINE])
        elif self._normal_sizes:
            self._rows.setSizes(self._normal_sizes)
            self._normal_sizes = []

    def set_export_unavailable(self, reason: str | None) -> None:
        self.inspector.set_export_unavailable(reason)

    def show_document(self, document: ProjectDocument) -> None:
        project = document.project
        self._project = project
        self.inspector.show_document(document)
        self.media_panel.show_media(project.media)
        self.timeline_panel.show_project(project)
        self._update_selection()
        self._update_time()

    def _update_selection(self) -> None:
        view = self.timeline_panel.view
        clip = view.clip(view.selected_id) if view.selected_id else None
        self.inspector._playhead = view.playhead
        self.inspector.show_clip(self._project, clip)

    def _update_time(self) -> None:
        if self._project is not None:
            view = self.timeline_panel.view
            self.preview_panel.set_time(view.playhead, view.duration, self._project.frame_rate)
