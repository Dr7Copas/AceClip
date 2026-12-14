"""Área do preview: vídeo (ou aviso) e os controles de reprodução."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.domain.frame_rate import FrameRate
from app.domain.timing import frames_to_seconds
from app.ui.formatting import format_clock
from app.ui.style import ACCENT, HEADING_STYLE, MUTED, MUTED_STYLE

PREVIEW_NOTE = "Aproximado: pode engasgar nos cortes e toca uma faixa de áudio."


class PreviewPanel(QWidget):
    play_toggled = Signal()
    start_requested = Signal()
    end_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("panel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        title = QLabel("Preview")
        title.setStyleSheet(HEADING_STYLE)
        title.setToolTip(PREVIEW_NOTE)
        layout.addWidget(title)

        self.message_label = QLabel()
        self.message_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message_label.setStyleSheet(f"background: #000000; color: {MUTED};")
        self.stack = QStackedWidget()
        self.stack.addWidget(self.message_label)
        self.stack.setMinimumHeight(120)
        layout.addWidget(self.stack, 1)

        bar = QHBoxLayout()
        self.time_label = QLabel()
        self.time_label.setStyleSheet(f"color: {ACCENT}; font-weight: 600;")
        self.total_label = QLabel()
        self.total_label.setStyleSheet(MUTED_STYLE)
        bar.addWidget(self.time_label)
        bar.addWidget(self.total_label)
        bar.addStretch()
        self.start_button = QPushButton("|◀")
        self.start_button.setToolTip("Ir para o início (Home)")
        self.play_button = QPushButton("Tocar")
        self.play_button.setObjectName("primary")
        self.play_button.setMinimumWidth(96)
        self.play_button.setToolTip("Ou Espaço, depois de clicar na timeline. " + PREVIEW_NOTE)
        self.end_button = QPushButton("▶|")
        self.end_button.setToolTip("Ir para o fim (End)")
        self.play_button.clicked.connect(self.play_toggled)
        self.start_button.clicked.connect(self.start_requested)
        self.end_button.clicked.connect(self.end_requested)
        for button in (self.start_button, self.play_button, self.end_button):
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            bar.addWidget(button)
        bar.addStretch()
        layout.addLayout(bar)

    def set_video_widget(self, widget: QWidget) -> None:
        self.stack.addWidget(widget)

    def show_message(self, message: str | None) -> None:
        """``None`` mostra o vídeo; texto (mesmo vazio) cobre com tela preta e aviso."""
        if message is None and self.stack.count() > 1:
            self.stack.setCurrentIndex(1)
        else:
            self.message_label.setText(message or "")
            self.stack.setCurrentIndex(0)

    def set_playing(self, playing: bool) -> None:
        self.play_button.setText("Pausar" if playing else "Tocar")

    def set_time(self, frame: int, duration: int, frame_rate: FrameRate) -> None:
        self.time_label.setText(format_clock(frames_to_seconds(frame, frame_rate)))
        self.total_label.setText(f"/ {format_clock(frames_to_seconds(duration, frame_rate))}")
