"""Painel da direita: dados do projeto, ou do clipe selecionado. Só leitura."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFormLayout, QLabel, QStackedWidget, QVBoxLayout, QWidget

from app.application.use_cases import ProjectDocument
from app.domain.project import AceClipProject
from app.domain.timeline import Clip, TrackKind
from app.domain.timing import frames_to_seconds
from app.ui.formatting import (
    format_clock,
    format_frame_rate,
    format_resolution,
)
from app.ui.style import HEADING_STYLE, MUTED_STYLE

EXPORT_HINT = "Exporte com o botão Exportar (MP4, pelo processador)."
NO_UNDO_NOTE = "Não há desfazer: para reverter uma edição, feche o projeto sem salvar."


def _value() -> QLabel:
    label = QLabel()
    label.setWordWrap(True)
    # Nomes e caminhos são texto do usuário: nunca interpretar como HTML.
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label


def _page(title: QLabel, rows: list[tuple[str, QLabel]]) -> QWidget:
    page = QWidget()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(0, 0, 0, 0)
    title.setStyleSheet(HEADING_STYLE)
    layout.addWidget(title)
    form = QFormLayout()
    form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
    for text, value in rows:
        name = QLabel(text)
        name.setStyleSheet(MUTED_STYLE)
        form.addRow(name, value)
    layout.addLayout(form)
    layout.addStretch()
    return page


class Inspector(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("panel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)

        self.name_label = _value()
        self.frame_rate_label = _value()
        self.resolution_label = _value()
        self.path_label = _value()
        self.state_label = _value()
        self.project_page = _page(
            self.name_label,
            [
                ("Taxa de quadros", self.frame_rate_label),
                ("Resolução", self.resolution_label),
                ("Arquivo", self.path_label),
                ("Estado", self.state_label),
            ],
        )

        self.clip_name_label = _value()
        self.clip_kind_label = _value()
        self.clip_start_label = _value()
        self.clip_duration_label = _value()
        self.clip_source_label = _value()
        self.clip_page = _page(
            self.clip_name_label,
            [
                ("Tipo", self.clip_kind_label),
                ("Começa em", self.clip_start_label),
                ("Duração", self.clip_duration_label),
                ("Trecho do original", self.clip_source_label),
            ],
        )

        self.stack = QStackedWidget()
        self.stack.addWidget(self.project_page)
        self.stack.addWidget(self.clip_page)
        layout.addWidget(self.stack, 1)

        self.note_label = _value()
        self.note_label.setStyleSheet(MUTED_STYLE)
        layout.addWidget(self.note_label)
        self.set_export_unavailable(None)

    def set_export_unavailable(self, reason: str | None) -> None:
        """Só diz como exportar quando dá para exportar; senão, mostra o motivo."""
        self.note_label.setText(f"{reason or EXPORT_HINT}\n\n{NO_UNDO_NOTE}")

    def show_document(self, document: ProjectDocument) -> None:
        project = document.project
        self.name_label.setText(document.display_name)
        self.frame_rate_label.setText(format_frame_rate(project.frame_rate))
        self.resolution_label.setText(format_resolution(project.resolution))
        self.path_label.setText(str(document.path) if document.path else "Ainda não salvo")
        self.state_label.setText(
            "Alterações não salvas" if document.has_unsaved_changes else "Salvo"
        )

    def show_clip(self, project: AceClipProject | None, clip: Clip | None) -> None:
        """Sem clipe selecionado, volta aos dados do projeto."""
        if project is None or clip is None:
            self.stack.setCurrentWidget(self.project_page)
            return
        source = project.media_by_id[clip.media_id]
        rate = project.frame_rate
        length = frames_to_seconds(clip.duration, rate)
        self.clip_name_label.setText(source.display_name)
        self.clip_kind_label.setText("Vídeo" if clip.kind is TrackKind.VIDEO else "Áudio")
        self.clip_start_label.setText(format_clock(frames_to_seconds(clip.start, rate)))
        self.clip_duration_label.setText(format_clock(length))
        self.clip_source_label.setText(
            f"{format_clock(clip.source_in)} – {format_clock(clip.source_in + length)}"
        )
        self.stack.setCurrentWidget(self.clip_page)
