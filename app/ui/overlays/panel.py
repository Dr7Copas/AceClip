"""Aba Sobreposições: lista das imagens, vídeos e textos por cima do vídeo. Só mostra e emite
pedidos."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.ui.style import HEADING_STYLE, MUTED_STYLE

HINT = (
    "Logo, efeito em vídeo ou um texto fixo por cima do vídeo. Nada é posto sozinho: cada "
    "uma entra por aqui ou pela Biblioteca. A de cima na lista fica por cima das outras."
)


class OverlaysPanel(QWidget):
    image_requested = Signal()
    video_requested = Signal()
    text_requested = Signal()
    edit_requested = Signal(str)  # overlay_id
    remove_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("panel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        title = QLabel("Sobreposições · imagens, vídeos e textos")
        title.setStyleSheet(HEADING_STYLE)
        layout.addWidget(title)
        row = QHBoxLayout()
        self.image_button = QPushButton("Imagem…")
        self.image_button.setToolTip("Pôr uma imagem (PNG, JPG ou WebP) por cima do vídeo")
        self.video_button = QPushButton("Vídeo…")
        self.video_button.setToolTip(
            "Pôr um vídeo por cima, sem o som dele: com transparência, ou de fundo preto "
            "(fogo, fumaça, luz)"
        )
        self.text_button = QPushButton("Texto…")
        self.text_button.setToolTip("Pôr um texto fixo por cima do vídeo")
        row.addWidget(self.image_button)
        row.addWidget(self.video_button)
        row.addWidget(self.text_button)
        row.addStretch()
        layout.addLayout(row)
        self.list = QListWidget()
        layout.addWidget(self.list, 1)
        row = QHBoxLayout()
        self.edit_button = QPushButton("Editar…")
        self.remove_button = QPushButton("Tirar")
        row.addWidget(self.edit_button)
        row.addWidget(self.remove_button)
        row.addStretch()
        layout.addLayout(row)
        self.status_label = QLabel()
        self.status_label.setStyleSheet(MUTED_STYLE)
        self.status_label.setWordWrap(True)
        self.status_label.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status_label)
        hint = QLabel(HINT)
        hint.setStyleSheet(MUTED_STYLE)
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.image_button.clicked.connect(self.image_requested)
        self.video_button.clicked.connect(self.video_requested)
        self.text_button.clicked.connect(self.text_requested)
        self.edit_button.clicked.connect(lambda: self._emit(self.edit_requested))
        self.remove_button.clicked.connect(lambda: self._emit(self.remove_requested))
        self.list.itemDoubleClicked.connect(lambda _item: self._emit(self.edit_requested))
        self.list.currentItemChanged.connect(lambda *_: self._update())
        self.set_enabled(False)

    def show_items(self, rows: list[tuple[str, str]]) -> None:
        current = self.selected_id()
        self.list.clear()
        for overlay_id, text in rows:
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, overlay_id)
            self.list.addItem(item)
            if overlay_id == current:
                self.list.setCurrentItem(item)
        self._update()

    def selected_id(self) -> str | None:
        item = self.list.currentItem()
        return None if item is None else item.data(Qt.ItemDataRole.UserRole)

    def set_status(self, message: str) -> None:
        self.status_label.setText(message)

    def set_enabled(self, enabled: bool) -> None:
        self.image_button.setEnabled(enabled)
        self.video_button.setEnabled(enabled)
        self.text_button.setEnabled(enabled)
        self._update()

    def _emit(self, signal) -> None:
        overlay_id = self.selected_id()
        if overlay_id is not None:
            signal.emit(overlay_id)

    def _update(self) -> None:
        selected = self.selected_id() is not None
        self.edit_button.setEnabled(selected)
        self.remove_button.setEnabled(selected)
