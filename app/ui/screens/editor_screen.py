"""Tela do projeto aberto.

Mostra dados do projeto, mídia importada, preview e timeline; a exportação fica no menu.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QLabel, QSplitter, QVBoxLayout, QWidget

from app.application.use_cases import ProjectDocument
from app.ui.formatting import format_frame_rate, format_resolution
from app.ui.preview.panel import PreviewPanel
from app.ui.screens.media_panel import MediaPanel
from app.ui.style import MUTED_STYLE, TITLE_STYLE
from app.ui.timeline import TimelinePanel

EXPORT_HINT = "Exporte em Arquivo → Exportar vídeo (MP4, pelo processador)."
NO_UNDO_NOTE = "Não há desfazer: para reverter uma edição, feche o projeto sem salvar."


class EditorScreen(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(36, 28, 36, 28)
        layout.setSpacing(14)

        self.name_label = QLabel()
        self.name_label.setStyleSheet(TITLE_STYLE)
        layout.addWidget(self.name_label)

        details = QGridLayout()
        details.setHorizontalSpacing(12)
        self.frame_rate_label = QLabel()
        self.resolution_label = QLabel()
        self.path_label = QLabel()
        self.path_label.setWordWrap(True)
        self.state_label = QLabel()
        # Nome e caminho são texto do usuário: nunca interpretar como HTML.
        self.name_label.setTextFormat(Qt.TextFormat.PlainText)
        self.path_label.setTextFormat(Qt.TextFormat.PlainText)
        for column, (title, value) in enumerate(
            [
                ("Taxa de quadros:", self.frame_rate_label),
                ("Resolução:", self.resolution_label),
                ("Estado:", self.state_label),
            ]
        ):
            details.addWidget(QLabel(title), 0, column * 2)
            details.addWidget(value, 0, column * 2 + 1)
        details.addWidget(QLabel("Arquivo:"), 1, 0)
        details.addWidget(self.path_label, 1, 1, 1, 5)
        details.setColumnStretch(5, 1)
        layout.addLayout(details)

        self.media_panel = MediaPanel()
        self.preview_panel = PreviewPanel()
        self.timeline_panel = TimelinePanel()
        top = QSplitter(Qt.Orientation.Horizontal)
        top.addWidget(self.media_panel)
        top.addWidget(self.preview_panel)
        top.setChildrenCollapsible(False)
        top.setSizes([600, 600])
        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(top)
        splitter.addWidget(self.timeline_panel)
        splitter.setChildrenCollapsible(False)
        splitter.setSizes([260, 260])
        layout.addWidget(splitter, 1)

        self.note_label = QLabel()
        self.note_label.setWordWrap(True)
        self.note_label.setTextFormat(Qt.TextFormat.PlainText)
        self.note_label.setStyleSheet(MUTED_STYLE)
        layout.addWidget(self.note_label)
        self.set_export_unavailable(None)

    def set_export_unavailable(self, reason: str | None) -> None:
        """Só diz como exportar quando dá para exportar; senão, mostra o motivo."""
        self.note_label.setText(f"{reason or EXPORT_HINT} {NO_UNDO_NOTE}")

    def show_document(self, document: ProjectDocument) -> None:
        project = document.project
        self.name_label.setText(document.display_name)
        self.frame_rate_label.setText(format_frame_rate(project.frame_rate))
        self.resolution_label.setText(format_resolution(project.resolution))
        self.path_label.setText(str(document.path) if document.path else "Ainda não salvo")
        self.state_label.setText(
            "Alterações não salvas" if document.has_unsaved_changes else "Salvo"
        )
        self.media_panel.show_media(project.media)
        self.timeline_panel.show_project(project)
