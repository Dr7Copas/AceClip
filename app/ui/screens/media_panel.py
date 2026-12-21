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
from app.ui.formatting import describe_media, format_duration
from app.ui.style import BACKGROUND, HEADING_STYLE, MUTED, MUTED_STYLE, RAISED

MISSING_MEDIA_SUFFIX = "\nnão encontrado"
THUMBNAIL_SIZE = QSize(128, 72)
CELL_SIZE = QSize(148, 152)


def _placeholder(text: str) -> QIcon:
    pixmap = QPixmap(THUMBNAIL_SIZE)
    pixmap.fill(QColor(RAISED))
    painter = QPainter(pixmap)
    painter.setPen(QColor(MUTED))
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, text)
    painter.end()
    return QIcon(pixmap)


class MediaPanel(QWidget):
    import_requested = Signal()
    cancel_requested = Signal()
    remove_requested = Signal(str)  # media_id
    add_to_timeline_requested = Signal(str)  # media_id
    analyze_music_requested = Signal(str)  # media_id
    cancel_music_requested = Signal()
    adjust_beats_requested = Signal(str)  # media_id
    montage_requested = Signal(str)  # media_id da música
    variation_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("panel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)

        title = QLabel("Mídia")
        title.setStyleSheet(HEADING_STYLE)
        layout.addWidget(title)

        buttons = QHBoxLayout()
        self.import_button = QPushButton("Importar")
        self.import_button.setToolTip("Importar mídia (Ctrl+I)")
        self.import_button.clicked.connect(self.import_requested)
        self.add_button = QPushButton("Adicionar à timeline")
        self.add_button.setEnabled(False)
        self.add_button.clicked.connect(self._on_add_selected)
        self.cancel_button = QPushButton("Cancelar")
        self.cancel_button.clicked.connect(self.cancel_requested)
        self.cancel_button.hide()
        self.music_cancel_button = QPushButton("Cancelar análise")
        self.music_cancel_button.clicked.connect(self.cancel_music_requested)
        self.music_cancel_button.hide()
        buttons.addWidget(self.import_button)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.music_cancel_button)
        buttons.addWidget(self.add_button)
        buttons.addStretch()
        layout.addLayout(buttons)

        self.status_label = QLabel()
        self.status_label.setStyleSheet(MUTED_STYLE)
        self.status_label.setWordWrap(True)
        self.status_label.setTextFormat(Qt.TextFormat.PlainText)
        self.status_label.hide()
        layout.addWidget(self.status_label)

        self._music_reason: str | None = None
        self._thumbnails: dict[str, QIcon] = {}
        self._missing: set[str] = set()
        self._shown: tuple | None = None  # evita reconstruir a lista a cada edição
        self.media_list = QListWidget()
        self.media_list.setViewMode(QListWidget.ViewMode.IconMode)
        self.media_list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.media_list.setMovement(QListWidget.Movement.Static)
        self.media_list.setIconSize(THUMBNAIL_SIZE)
        self.media_list.setGridSize(CELL_SIZE)
        self.media_list.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.media_list.setContextMenuPolicy(Qt.ContextMenuPolicy.ActionsContextMenu)
        self.media_list.itemActivated.connect(lambda _item: self._on_add_selected())
        self.media_list.currentItemChanged.connect(
            lambda current, _previous: self.add_button.setEnabled(current is not None)
        )
        add_action = QAction("Adicionar à timeline", self.media_list)
        add_action.triggered.connect(self._on_add_selected)
        self.media_list.addAction(add_action)
        self.analyze_music_action = QAction(
            "Analisar música (andamento e batidas)", self.media_list
        )
        self.analyze_music_action.triggered.connect(self._on_analyze_selected)
        self.media_list.addAction(self.analyze_music_action)
        self.adjust_beats_action = QAction("Ajustar batidas…", self.media_list)
        self.adjust_beats_action.triggered.connect(self._on_adjust_beats_selected)
        self.media_list.addAction(self.adjust_beats_action)
        self.montage_action = QAction("Montar nas batidas…", self.media_list)
        self.montage_action.triggered.connect(self._on_montage_selected)
        self.media_list.addAction(self.montage_action)
        self.variation_action = QAction("Nova variação da montagem", self.media_list)
        self.variation_action.setEnabled(False)
        self.variation_action.triggered.connect(self.variation_requested)
        self.media_list.addAction(self.variation_action)
        remove_action = QAction("Remover do projeto", self.media_list)
        remove_action.triggered.connect(self._on_remove_selected)
        self.media_list.addAction(remove_action)
        layout.addWidget(self.media_list, 1)

    def show_media(self, media: Sequence[MediaSource]) -> None:
        signature = tuple((source.media_id, source.path) for source in media)
        if signature == self._shown:
            return
        self._shown = signature
        selected = self.selected_media_id()
        self.media_list.clear()
        for source in media:
            duration = format_duration(source.info.duration)
            item = QListWidgetItem(f"{source.display_name}\n{duration}")
            item.setData(Qt.ItemDataRole.UserRole, source.media_id)
            item.setToolTip(f"{source.path}\n{describe_media(source.info)}")
            icon = self._thumbnails.get(source.media_id)
            if icon is None:
                icon = _placeholder("Áudio" if source.info.video is None else "Sem imagem")
            item.setIcon(icon)
            self.media_list.addItem(item)
            if source.media_id == selected:
                self.media_list.setCurrentItem(item)
        self._apply_missing()

    def is_missing(self, media_id: str) -> bool:
        return media_id in self._missing

    def mark_missing(self, media_ids: set[str]) -> None:
        self._missing = media_ids
        self._apply_missing()

    def _apply_missing(self) -> None:
        for row in range(self.media_list.count()):
            item = self.media_list.item(row)
            missing = item.data(Qt.ItemDataRole.UserRole) in self._missing
            text = item.text().removesuffix(MISSING_MEDIA_SUFFIX)
            item.setText(text + MISSING_MEDIA_SUFFIX if missing else text)
            item.setForeground(Qt.GlobalColor.gray if missing else self.palette().text())

    def set_thumbnail(self, media_id: str, path: Path) -> None:
        pixmap = QPixmap(str(path))
        if pixmap.isNull():
            return
        # Centraliza numa moldura fixa para vídeos verticais não desalinharem a lista.
        frame = QPixmap(THUMBNAIL_SIZE)
        frame.fill(QColor(BACKGROUND))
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

    def reset(self) -> None:
        """Outro projeto: esquece miniaturas, ausentes e força reconstruir a lista."""
        self._thumbnails.clear()
        self._missing = set()
        self._shown = None

    def set_busy(self, busy: bool, message: str = "") -> None:
        self.cancel_button.setVisible(busy)
        self.set_status(message)

    def set_music_busy(self, busy: bool, message: str | None = None) -> None:
        """``message`` None mantém a linha de status como está."""
        self.music_cancel_button.setVisible(busy)
        self.analyze_music_action.setEnabled(not busy and self._music_reason is None)
        if message is not None:
            self.set_status(message)

    def set_music_unavailable(self, reason: str | None) -> None:
        self._music_reason = reason
        self.analyze_music_action.setEnabled(reason is None)
        self.analyze_music_action.setToolTip(reason or "")

    def set_status(self, message: str) -> None:
        self.status_label.setText(message)
        self.status_label.setVisible(bool(message))

    def selected_media_id(self) -> str | None:
        item = self.media_list.currentItem()
        return None if item is None else item.data(Qt.ItemDataRole.UserRole)

    def _on_add_selected(self) -> None:
        media_id = self.selected_media_id()
        if media_id is not None:
            self.add_to_timeline_requested.emit(media_id)

    def _on_analyze_selected(self) -> None:
        media_id = self.selected_media_id()
        if media_id is not None:
            self.analyze_music_requested.emit(media_id)

    def _on_adjust_beats_selected(self) -> None:
        media_id = self.selected_media_id()
        if media_id is not None:
            self.adjust_beats_requested.emit(media_id)

    def _on_montage_selected(self) -> None:
        media_id = self.selected_media_id()
        if media_id is not None:
            self.montage_requested.emit(media_id)

    def _on_remove_selected(self) -> None:
        media_id = self.selected_media_id()
        if media_id is not None:
            self.remove_requested.emit(media_id)
