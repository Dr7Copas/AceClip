"""Lista das mídias do projeto e controles de importação. Só exibe e emite sinais."""

from collections.abc import Sequence
from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.application.commands.timeline import PHOTO_SECONDS
from app.domain.media import MediaSource
from app.ui.drag_items import MEDIA_MIME, DragList
from app.ui.formatting import describe_media, format_duration
from app.ui.style import BACKGROUND, HEADING_STYLE, MUTED, MUTED_STYLE, RAISED

MISSING_MEDIA_SUFFIX = "\nnão encontrado"
THUMBNAIL_SIZE = QSize(128, 72)
CELL_SIZE = QSize(148, 152)
_IS_PHOTO = Qt.ItemDataRole.UserRole + 1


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
    remove_requested = Signal(list)  # media_ids
    add_to_timeline_requested = Signal(str)  # media_id
    add_many_requested = Signal(list)  # media_ids, na ordem da lista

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
        buttons.addWidget(self.import_button)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.add_button)
        buttons.addStretch()
        layout.addLayout(buttons)

        self.status_label = QLabel()
        self.status_label.setStyleSheet(MUTED_STYLE)
        self.status_label.setWordWrap(True)
        self.status_label.setTextFormat(Qt.TextFormat.PlainText)
        self.status_label.hide()
        layout.addWidget(self.status_label)

        self.photo_spin = QDoubleSpinBox()
        self.photo_spin.setRange(0.1, 600)
        self.photo_spin.setDecimals(1)
        self.photo_spin.setSingleStep(0.5)
        self.photo_spin.setSuffix(" s")
        self.photo_spin.setValue(PHOTO_SECONDS)
        self.photo_spin.setToolTip(
            "Quanto dura cada foto ao entrar na timeline; depois, é só arrastar as bordas do clipe"
        )
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(QLabel("Duração de cada foto"))
        row.addWidget(self.photo_spin)
        row.addStretch()
        self.photo_row = QWidget()
        self.photo_row.setLayout(row)
        self.photo_row.hide()
        layout.addWidget(self.photo_row)

        self._thumbnails: dict[str, QIcon] = {}
        self._missing: set[str] = set()
        self._shown: tuple | None = None  # evita reconstruir a lista a cada edição
        self.media_list = DragList(MEDIA_MIME, self.selected_media_ids)
        self.media_list.setViewMode(QListWidget.ViewMode.IconMode)
        self.media_list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.media_list.setMovement(QListWidget.Movement.Static)
        self.media_list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.media_list.allow_drag()
        self.media_list.setIconSize(THUMBNAIL_SIZE)
        self.media_list.setGridSize(CELL_SIZE)
        self.media_list.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.media_list.setContextMenuPolicy(Qt.ContextMenuPolicy.ActionsContextMenu)
        self.media_list.itemActivated.connect(lambda _item: self._on_add_selected())
        self.media_list.currentItemChanged.connect(
            lambda current, _previous: self.add_button.setEnabled(current is not None)
        )
        self.media_list.itemSelectionChanged.connect(self._on_selection_changed)
        add_action = QAction("Adicionar à timeline", self.media_list)
        add_action.triggered.connect(self._on_add_selected)
        self.media_list.addAction(add_action)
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
            detail = "Foto" if source.info.is_photo else format_duration(source.info.duration)
            item = QListWidgetItem(f"{source.display_name}\n{detail}")
            item.setData(_IS_PHOTO, source.info.is_photo)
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

    def set_status(self, message: str) -> None:
        self.status_label.setText(message)
        self.status_label.setVisible(bool(message))

    def selected_media_id(self) -> str | None:
        item = self.media_list.currentItem()
        return None if item is None else item.data(Qt.ItemDataRole.UserRole)

    def selected_media_ids(self) -> list[str]:
        """Na ordem da lista (Ctrl ou Shift marcam várias)."""
        items = sorted(self.media_list.selectedItems(), key=self.media_list.row)
        return [item.data(Qt.ItemDataRole.UserRole) for item in items]

    def _on_selection_changed(self) -> None:
        items = self.media_list.selectedItems()
        self.photo_row.setVisible(any(item.data(_IS_PHOTO) for item in items))
        # Ctrl+A marca todas sem que nenhuma seja a atual
        self.add_button.setEnabled(bool(items) or self.media_list.currentItem() is not None)

    def _on_add_selected(self) -> None:
        chosen = self.selected_media_ids()
        media_id = self.selected_media_id()
        if len(chosen) > 1:
            self.add_many_requested.emit(chosen)
        elif media_id is not None:
            self.add_to_timeline_requested.emit(media_id)

    def _on_remove_selected(self) -> None:
        current = self.selected_media_id()
        chosen = self.selected_media_ids() or [current] * (current is not None)
        if chosen:
            self.remove_requested.emit(chosen)
