"""Barra de ferramentas da timeline e a área rolável com o desenho."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.domain.project import AceClipProject
from app.ui.formatting import format_position
from app.ui.style import MUTED_STYLE
from app.ui.timeline.widget import TimelineWidget

EMPTY_HINT = "Selecione uma mídia e use “Adicionar à timeline”."


class TimelinePanel(QWidget):
    command_requested = Signal(object)  # TimelineCommand
    undo_requested = Signal()
    redo_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("panel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)

        bar = QHBoxLayout()
        self.undo_button = QPushButton("Desfazer")
        self.redo_button = QPushButton("Refazer")
        self.split_button = QPushButton("Dividir (S)")
        self.split_button.setToolTip("Corta o clipe no cursor (S ou Ctrl+B)")
        self.delete_button = QPushButton("Apagar (Del)")
        self.snap_button = QPushButton("Encaixe")
        self.snap_button.setCheckable(True)
        self.snap_button.setChecked(True)
        self.snap_button.setToolTip("Bordas grudam em outros clipes e no cursor (Alt: ignora)")
        self.beats_button = QPushButton("Batidas")
        self.beats_button.setCheckable(True)
        self.beats_button.setChecked(True)
        self.beats_button.setToolTip(
            "Mostra as batidas das músicas analisadas e encaixa nelas (Alt: ignora)"
        )
        self.marker_button = QPushButton("Marcador (M)")
        self.zoom_out_button = QPushButton("−")
        self.zoom_in_button = QPushButton("+")
        self.position_label = QLabel()
        self.position_label.setStyleSheet(MUTED_STYLE)
        self.hint_label = QLabel()
        self.hint_label.setStyleSheet(MUTED_STYLE)
        bar.addWidget(self.undo_button)
        bar.addWidget(self.redo_button)
        bar.addSpacing(12)
        bar.addWidget(self.split_button)
        bar.addWidget(self.delete_button)
        bar.addSpacing(12)
        bar.addWidget(self.snap_button)
        bar.addWidget(self.beats_button)
        bar.addWidget(self.marker_button)
        bar.addSpacing(12)
        bar.addWidget(self.position_label)
        bar.addSpacing(12)
        bar.addWidget(self.hint_label)
        bar.addStretch()
        bar.addWidget(self.zoom_out_button)
        bar.addWidget(self.zoom_in_button)
        for button in (
            self.undo_button,
            self.redo_button,
            self.split_button,
            self.delete_button,
            self.snap_button,
            self.beats_button,
            self.marker_button,
            self.zoom_out_button,
            self.zoom_in_button,
        ):
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        layout.addLayout(bar)

        self.view = TimelineWidget()
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setWidget(self.view)
        layout.addWidget(self.scroll, 1)

        # Os nomes das trilhas mudam de lugar na rolagem: redesenhar tudo.
        self.scroll.horizontalScrollBar().valueChanged.connect(lambda _v: self.view.update())
        self.view.command_requested.connect(self.command_requested)
        self.view.playhead_changed.connect(self._on_playhead)
        self.view.selection_changed.connect(lambda _id: self._clear_message())
        self.view.edit_rejected.connect(self.show_message)
        self.view.zoom_requested.connect(self._zoom)
        self.undo_button.clicked.connect(self.undo_requested)
        self.redo_button.clicked.connect(self.redo_requested)
        self.split_button.clicked.connect(self.view.split_at_playhead)
        self.delete_button.clicked.connect(self.view.delete_selected)
        self.marker_button.clicked.connect(
            lambda: self.view.marker_requested.emit(self.view.playhead)
        )
        self.snap_button.toggled.connect(self._set_snapping)
        self.beats_button.toggled.connect(self._set_beats)
        self.zoom_in_button.clicked.connect(lambda: self._zoom(1))
        self.zoom_out_button.clicked.connect(lambda: self._zoom(-1))
        self._project: AceClipProject | None = None
        self._message = ""
        self._update_controls()

    def show_project(self, project: AceClipProject | None) -> None:
        had_clips = self.view.duration > 0
        self._project = project
        self._message = ""
        self.view.set_project(project)
        if not had_clips and self.view.duration > 0:
            self.view.fit_to(self.scroll.viewport().width())
        self._update_controls()

    def _set_snapping(self, enabled: bool) -> None:
        self.view.snapping_enabled = enabled

    def _set_beats(self, enabled: bool) -> None:
        self.view.beats.enabled = enabled
        self.view.update()

    def set_history(self, undo: str | None, redo: str | None) -> None:
        """Nomes das próximas ações de desfazer/refazer (None = não há)."""
        for button, verb, label in (
            (self.undo_button, "Desfazer", undo),
            (self.redo_button, "Refazer", redo),
        ):
            button.setEnabled(label is not None)
            button.setToolTip(f"{verb}: {label}" if label else f"Nada para {verb.lower()}")

    def reset(self) -> None:
        self.view.set_project(None)
        self.view.reset()
        self.scroll.horizontalScrollBar().setValue(0)

    def _zoom(self, steps: int) -> None:
        self.view.set_zoom(steps)
        self._scroll_to_playhead()

    def _on_playhead(self, _frame: int) -> None:
        self._scroll_to_playhead()
        self._update_controls()

    def _scroll_to_playhead(self) -> None:
        """Rola só na horizontal, para não mexer na posição vertical das trilhas."""
        bar = self.scroll.horizontalScrollBar()
        x, width, margin = (
            self.view.geometry_model.x_of(self.view.playhead),
            self.scroll.viewport().width(),
            40,
        )
        if x < bar.value() + margin:
            bar.setValue(x - margin)
        elif x > bar.value() + width - margin:
            bar.setValue(x - width + margin)

    def show_message(self, message: str) -> None:
        self._message = message
        self._update_controls()

    def _clear_message(self) -> None:
        self._message = ""
        self._update_controls()

    def _update_controls(self) -> None:
        project = self._project
        has_clips = project is not None and project.timeline.has_clips
        self.split_button.setEnabled(self.view.split_target() is not None)
        self.delete_button.setEnabled(self.view.selected_id is not None)
        self.marker_button.setEnabled(project is not None)
        self.hint_label.setText(self._message or ("" if has_clips else EMPTY_HINT))
        self.position_label.setText(
            format_position(self.view.playhead, project.frame_rate) if project else ""
        )
