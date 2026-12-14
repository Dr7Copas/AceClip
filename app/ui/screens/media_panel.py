"""Lista das mídias do projeto e controles de importação. Só exibe e emite sinais."""

from collections.abc import Sequence
from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.domain.media import MediaSource
from app.ui.formatting import describe_media
from app.ui.style import HEADING_STYLE, MUTED_STYLE

MISSING_MEDIA_SUFFIX = " — arquivo não encontrado"
THUMBNAIL_SIZE = QSize(128, 72)


def _placeholder(text: str) -> QIcon:
    pixmap = QPixmap(THUMBNAIL_SIZE)
    pixmap.fill(QColor("#2b303b"))
    painter = QPainter(pixmap)
    painter.setPen(QColor("#7d8696"))
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, text)
    painter.end()
    return QIcon(pixmap)


class MediaPanel(QWidget):
    import_requested = Signal()
    cancel_requested = Signal()
    remove_requested = Signal(str)  # media_id

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        header = QHBoxLayout()
        title = QLabel("Mídia do projeto")
        title.setStyleSheet(HEADING_STYLE)
        header.addWidget(title)
        header.addStretch()
        self.cancel_button = QPushButton("Cancelar")
        self.cancel_button.clicked.connect(self.cancel_requested)
        self.cancel_button.hide()
        self.import_button = QPushButton("Importar mídia…")
        self.import_button.clicked.connect(self.import_requested)
        header.addWidget(self.cancel_button)
        header.addWidget(self.import_button)
        layout.addLayout(header)

        self.status_label = QLabel()
        self.status_label.setStyleSheet(MUTED_STYLE)
        self.status_label.setWordWrap(True)
        self.status_label.setTextFormat(Qt.TextFormat.PlainText)
        self.status_label.hide()
        layout.addWidget(self.status_label)

        self._thumbnails: dict[str, QIcon] = {}
        self.media_list = QListWidget()
        self.media_list.setIconSize(THUMBNAIL_SIZE)
        self.media_list.setContextMenuPolicy(Qt.ContextMenuPolicy.ActionsContextMenu)
        remove_action = QAction("Remover do projeto", self.media_list)
        remove_action.triggered.connect(self._on_remove_selected)
        self.media_list.addAction(remove_action)
        layout.addWidget(self.media_list, 1)

    def show_media(self, media: Sequence[MediaSource]) -> None:
        selected = self.selected_media_id()
        self.media_list.clear()
        for source in media:
            item = QListWidgetItem(f"{source.display_name}\n{describe_media(source.info)}")
            item.setData(Qt.ItemDataRole.UserRole, source.media_id)
            item.setToolTip(str(source.path))
            icon = self._thumbnails.get(source.media_id)
            if icon is None:
                icon = _placeholder("Áudio" if source.info.video is None else "Sem imagem")
            item.setIcon(icon)
            self.media_list.addItem(item)
            if source.media_id == selected:
                self.media_list.setCurrentItem(item)

    def mark_missing(self, media_ids: set[str]) -> None:
        for row in range(self.media_list.count()):
            item = self.media_list.item(row)
            missing = item.data(Qt.ItemDataRole.UserRole) in media_ids
            text = item.text().removesuffix(MISSING_MEDIA_SUFFIX)
            item.setText(text + MISSING_MEDIA_SUFFIX if missing else text)
            item.setForeground(Qt.GlobalColor.gray if missing else self.palette().text())

    def set_thumbnail(self, media_id: str, path: Path) -> None:
        pixmap = QPixmap(str(path))
        if pixmap.isNull():
            return
        # Centraliza numa moldura fixa para vídeos verticais não desalinharem a lista.
        frame = QPixmap(THUMBNAIL_SIZE)
        frame.fill(QColor("#111318"))
        scaled = pixmap.scaled(
            THUMBNAIL_SIZE,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        painter = QPainter(frame)
        painter.drawPixmap(
            (frame.width() - scaled.width()) // 2, (frame.height() - scaled.height()) // 2, scaled
        )
        painter.end()
        icon = QIcon(frame)
        self._thumbnails[media_id] = icon
        for row in range(self.media_list.count()):
            item = self.media_list.item(row)
            if item.data(Qt.ItemDataRole.UserRole) == media_id:
                item.setIcon(icon)

    def clear_thumbnails(self) -> None:
        self._thumbnails.clear()

    def set_busy(self, busy: bool, message: str = "") -> None:
        self.cancel_button.setVisible(busy)
        self.set_status(message)

    def set_status(self, message: str) -> None:
        self.status_label.setText(message)
        self.status_label.setVisible(bool(message))

    def selected_media_id(self) -> str | None:
        item = self.media_list.currentItem()
        return None if item is None else item.data(Qt.ItemDataRole.UserRole)

    def _on_remove_selected(self) -> None:
        media_id = self.selected_media_id()
        if media_id is not None:
            self.remove_requested.emit(media_id)
