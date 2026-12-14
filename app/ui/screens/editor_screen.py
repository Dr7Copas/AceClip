"""Tela do projeto aberto.

Mostra o que existe hoje: dados do projeto e a mídia importada. Timeline e preview
ainda não existem (Fase 2) e a tela diz isso, sem controles falsos.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFormLayout, QLabel, QVBoxLayout, QWidget

from app.application.use_cases import ProjectDocument
from app.ui.formatting import format_frame_rate, format_resolution
from app.ui.screens.media_panel import MediaPanel
from app.ui.style import MUTED_STYLE, TITLE_STYLE

NOT_IMPLEMENTED_NOTE = (
    "O preview e a timeline ainda não foram implementados (Fase 2 do roadmap). "
    "Por enquanto é possível importar mídia e salvar o projeto."
)


class EditorScreen(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(36, 28, 36, 28)
        layout.setSpacing(14)

        self.name_label = QLabel()
        self.name_label.setStyleSheet(TITLE_STYLE)
        layout.addWidget(self.name_label)

        details = QFormLayout()
        self.frame_rate_label = QLabel()
        self.resolution_label = QLabel()
        self.path_label = QLabel()
        self.path_label.setWordWrap(True)
        self.state_label = QLabel()
        # Nome e caminho são texto do usuário: nunca interpretar como HTML.
        self.name_label.setTextFormat(Qt.TextFormat.PlainText)
        self.path_label.setTextFormat(Qt.TextFormat.PlainText)
        details.addRow("Taxa de quadros:", self.frame_rate_label)
        details.addRow("Resolução:", self.resolution_label)
        details.addRow("Arquivo:", self.path_label)
        details.addRow("Estado:", self.state_label)
        layout.addLayout(details)

        self.media_panel = MediaPanel()
        layout.addWidget(self.media_panel, 1)

        note = QLabel(NOT_IMPLEMENTED_NOTE)
        note.setWordWrap(True)
        note.setStyleSheet(MUTED_STYLE)
        layout.addWidget(note)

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
