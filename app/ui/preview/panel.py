"""Área do preview: vídeo (ou aviso), botão de tocar e posição."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.ui.style import HEADING_STYLE, MUTED_STYLE


class PreviewPanel(QWidget):
    play_toggled = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        title = QLabel("Preview")
        title.setStyleSheet(HEADING_STYLE)
        layout.addWidget(title)

        self.message_label = QLabel()
        self.message_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message_label.setStyleSheet("background:#000000; color:#7d8696;")
        self.stack = QStackedWidget()
        self.stack.addWidget(self.message_label)
        self.stack.setMinimumHeight(120)
        layout.addWidget(self.stack, 1)

        bar = QHBoxLayout()
        self.play_button = QPushButton("Tocar")
        self.play_button.setToolTip("Ou Espaço, depois de clicar na timeline")
        self.play_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.play_button.clicked.connect(self.play_toggled)
        bar.addWidget(self.play_button)
        note = QLabel("Aproximado: pode engasgar nos cortes e toca uma faixa de áudio.")
        note.setStyleSheet(MUTED_STYLE)
        note.setWordWrap(True)
        bar.addWidget(note, 1)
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
