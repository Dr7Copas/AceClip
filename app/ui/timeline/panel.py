"""Barra de ferramentas da timeline e a área rolável com o desenho."""

from collections.abc import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.domain.project import AceClipProject
from app.ui.formatting import format_position
from app.ui.style import MUTED_STYLE
from app.ui.timeline.widget import TimelineWidget

EMPTY_HINT = "Arraste uma mídia para cá ou use “Adicionar à timeline”."


class TimelinePanel(QWidget):
    command_requested = Signal(object)  # TimelineCommand
    undo_requested = Signal()
    redo_requested = Signal()
    silence_requested = Signal()
    voice_requested = Signal()
    motion_requested = Signal()
    sounds_requested = Signal()
    presets_requested = Signal()
    beats_requested = Signal()
    suggestions_requested = Signal()
    transitions_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("panel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)

        bar = QHBoxLayout()
        self.undo_button = QPushButton("Desfazer")
        self.redo_button = QPushButton("Refazer")
        self.split_button = QPushButton("Dividir")
        self.cut_left_button = QPushButton("⇤ Apagar")
        self.cut_right_button = QPushButton("Apagar ⇥")
        self.delete_button = QPushButton("Apagar")
        self.delete_close_button = QPushButton("Apagar e juntar")
        self.snap_button = QPushButton("Encaixe")
        self.snap_button.setCheckable(True)
        self.snap_button.setChecked(True)
        self.snap_button.setToolTip(
            "Bordas grudam em outros clipes, no cursor, nos marcadores e nas batidas (Alt: ignora)"
        )
        self.marker_button = QPushButton("Marcador")
        self.silence_button = QPushButton("Cortar silêncios…")
        self.silence_button.setToolTip("Tira as pausas da fala e junta o resto, com prévia")
        self.voice_button = QPushButton("Música e voz…")
        self.voice_button.setToolTip("Abaixa a música na fala e nivela o volume da voz")
        self.motion_button = QPushButton("Zoom e tremida…")
        self.motion_button.setToolTip("Zoom rápido ou tremida nos cortes e nos sons fortes")
        self.sounds_button = QPushButton("Sons nos cortes…")
        self.sounds_button.setToolTip("Põe sons da Biblioteca nos cortes ou nos marcadores")
        self.transitions_button = QPushButton("Transições…")
        self.transitions_button.setToolTip(
            "Mostra as transições se mexendo no corte mais perto do cursor, para escolher"
        )
        self.suggestions_button = QPushButton("Sugestões…")
        self.suggestions_button.setToolTip(
            "Sugere transições, zoom nos impactos e palavras de destaque; você escolhe"
        )
        self.beats_button = QPushButton("Batidas…")
        self.beats_button.setToolTip("Mostra as batidas de uma música e encaixa os cortes nelas")
        self.presets_button = QPushButton("Presets…")
        self.presets_button.setToolTip(
            "Aplica, cria, importa e exporta conjuntos de ajustes (cor, efeitos, zoom, "
            "transição e legendas)"
        )
        self.zoom_out_button = QPushButton("−")
        self.zoom_in_button = QPushButton("+")
        self.position_label = QLabel()
        self.position_label.setMinimumWidth(60)  # numa janela estreita, corta o texto
        self.position_label.setStyleSheet(MUTED_STYLE)
        self.hint_label = QLabel()
        self.hint_label.setStyleSheet(MUTED_STYLE)
        # uma mensagem longa é cortada em vez de alargar a janela (inteira na dica)
        self.hint_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        bar.addWidget(self.undo_button)
        bar.addWidget(self.redo_button)
        bar.addSpacing(12)
        bar.addWidget(self.split_button)
        bar.addWidget(self.cut_left_button)
        bar.addWidget(self.cut_right_button)
        bar.addWidget(self.delete_button)
        bar.addWidget(self.delete_close_button)
        bar.addStretch()
        bar.addWidget(self.suggestions_button)
        bar.addWidget(self.beats_button)
        bar.addWidget(self.presets_button)
        layout.addLayout(bar)
        bar = QHBoxLayout()  # numa linha só, a janela não caberia em telas menores
        bar.addWidget(self.snap_button)
        bar.addWidget(self.marker_button)
        bar.addWidget(self.transitions_button)
        bar.addWidget(self.silence_button)
        bar.addWidget(self.voice_button)
        bar.addWidget(self.motion_button)
        bar.addWidget(self.sounds_button)
        bar.addSpacing(12)
        bar.addWidget(self.position_label)
        bar.addSpacing(12)
        bar.addWidget(self.hint_label, 1)
        bar.addWidget(self.zoom_out_button)
        bar.addWidget(self.zoom_in_button)
        for button in (
            self.undo_button,
            self.redo_button,
            self.split_button,
            self.cut_left_button,
            self.cut_right_button,
            self.delete_button,
            self.delete_close_button,
            self.snap_button,
            self.marker_button,
            self.silence_button,
            self.voice_button,
            self.motion_button,
            self.sounds_button,
            self.suggestions_button,
            self.transitions_button,
            self.beats_button,
            self.presets_button,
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
        self.silence_button.clicked.connect(self.silence_requested)
        self.voice_button.clicked.connect(self.voice_requested)
        self.motion_button.clicked.connect(self.motion_requested)
        self.sounds_button.clicked.connect(self.sounds_requested)
        self.presets_button.clicked.connect(self.presets_requested)
        self.beats_button.clicked.connect(self.beats_requested)
        self.suggestions_button.clicked.connect(self.suggestions_requested)
        self.transitions_button.clicked.connect(self.transitions_requested)
        self.marker_button.clicked.connect(
            lambda: self.view.marker_requested.emit(self.view.playhead)
        )
        self.snap_button.toggled.connect(self._set_snapping)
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

    def set_history(self, undo: str | None, redo: str | None) -> None:
        """Nomes das próximas ações de desfazer/refazer (None = não há)."""
        for button, verb, label in (
            (self.undo_button, "Desfazer", undo),
            (self.redo_button, "Refazer", redo),
        ):
            button.setEnabled(label is not None)
            button.setToolTip(f"{verb}: {label}" if label else f"Nada para {verb.lower()}")

    def show_shortcuts(self, hint: Callable[[str, str], str]) -> None:
        """``hint(texto, ação)`` junta a tecla em vigor."""
        for button, text, action in (
            (self.split_button, "Corta o clipe no cursor", "split"),
            (self.cut_left_button, "Apaga do começo do clipe até o cursor e junta", "cut_left"),
            (self.cut_right_button, "Apaga do cursor até o fim do clipe e junta", "cut_right"),
            (self.delete_button, "Apaga o clipe e deixa o espaço", "delete"),
            (self.delete_close_button, "Apaga o clipe e fecha o espaço", "delete_close"),
            (self.marker_button, "Põe um marcador no cursor", "marker"),
        ):
            button.setToolTip(hint(text, action))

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
        for button in (self.split_button, self.cut_left_button, self.cut_right_button):
            button.setEnabled(self.view.split_target() is not None)
        for button in (self.delete_button, self.delete_close_button):
            button.setEnabled(self.view.selected_id is not None)
        self.marker_button.setEnabled(project is not None)
        self.silence_button.setEnabled(has_clips)
        self.voice_button.setEnabled(has_clips)
        self.motion_button.setEnabled(has_clips)
        self.sounds_button.setEnabled(has_clips)
        self.beats_button.setEnabled(has_clips)
        self.suggestions_button.setEnabled(has_clips)
        self.transitions_button.setEnabled(has_clips)
        self.hint_label.setText(self._message or ("" if has_clips else EMPTY_HINT))
        self.hint_label.setToolTip(self._message)
        self.position_label.setText(
            format_position(self.view.playhead, project.frame_rate) if project else ""
        )
