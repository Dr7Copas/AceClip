"""Aba Biblioteca: efeitos sonoros do AceClip e os seus. Só mostra e emite pedidos."""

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

NOTE = (
    "Os efeitos do AceClip são gerados por ele (sem licença de terceiros). Os seus ficam "
    "onde estão: a biblioteca só guarda o caminho, e tirar da lista não apaga o arquivo."
)


class LibraryPanel(QWidget):
    listen_requested = Signal(str)  # item_id
    stop_requested = Signal()
    place_requested = Signal(str)  # item_id
    add_requested = Signal()
    remove_requested = Signal(str)  # item_id

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("panel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        title = QLabel("Biblioteca · efeitos sonoros")
        title.setStyleSheet(HEADING_STYLE)
        layout.addWidget(title)
        self.list = QListWidget()
        layout.addWidget(self.list, 1)

        row = QHBoxLayout()
        self.listen_button = QPushButton("Ouvir")
        self.listen_button.setCheckable(True)
        self.listen_button.setToolTip("Toca o efeito sozinho")
        self.place_button = QPushButton("Pôr na timeline")
        self.place_button.setObjectName("primary")
        self.place_button.setToolTip("Coloca o efeito no cursor, numa trilha de áudio livre")
        row.addWidget(self.listen_button)
        row.addWidget(self.place_button)
        row.addStretch()
        layout.addLayout(row)
        row = QHBoxLayout()
        self.add_button = QPushButton("Adicionar…")
        self.add_button.setToolTip("Adicionar seus arquivos de som (eles ficam onde estão)")
        self.remove_button = QPushButton("Tirar")
        self.remove_button.setToolTip("Tirar o som da lista (o arquivo não é apagado)")
        row.addWidget(self.add_button)
        row.addWidget(self.remove_button)
        row.addStretch()
        layout.addLayout(row)
        self.status_label = QLabel()
        self.status_label.setStyleSheet(MUTED_STYLE)
        self.status_label.setWordWrap(True)
        self.status_label.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status_label)
        note = QLabel(NOTE)
        note.setStyleSheet(MUTED_STYLE)
        note.setWordWrap(True)
        layout.addWidget(note)

        self._can_place = False
        self._removable: set[str] = set()
        self.list.currentItemChanged.connect(lambda *_: self._update())
        self.list.itemDoubleClicked.connect(lambda _item: self._emit(self.place_requested))
        self.listen_button.toggled.connect(self._on_listen)
        self.place_button.clicked.connect(lambda: self._emit(self.place_requested))
        self.add_button.clicked.connect(self.add_requested)
        self.remove_button.clicked.connect(lambda: self._emit(self.remove_requested))
        self._update()

    def show_items(self, rows: list[tuple[str, str, bool]]) -> None:
        """(item_id, texto, pode sair da lista), mantendo a seleção quando der."""
        current = self.selected_id()
        self.list.clear()
        self._removable = {item_id for item_id, _, removable in rows if removable}
        for item_id, text, _ in rows:
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, item_id)
            self.list.addItem(item)
            if item_id == current:
                self.list.setCurrentItem(item)
        if self.list.currentItem() is None and self.list.count():
            self.list.setCurrentRow(0)
        self._update()

    def selected_id(self) -> str | None:
        item = self.list.currentItem()
        return None if item is None else item.data(Qt.ItemDataRole.UserRole)

    def set_status(self, message: str) -> None:
        self.status_label.setText(message)

    def set_can_place(self, can: bool, reason: str = "") -> None:
        self._can_place = can
        self.place_button.setToolTip(
            reason or "Coloca o efeito no cursor, numa trilha de áudio livre"
        )
        self._update()

    def set_listening(self, listening: bool) -> None:
        self.listen_button.blockSignals(True)
        self.listen_button.setChecked(listening)
        self.listen_button.setText("Parar" if listening else "Ouvir")
        self.listen_button.blockSignals(False)

    def set_available(self, reason: str | None) -> None:
        self.add_button.setEnabled(reason is None)
        self.add_button.setToolTip(
            reason or "Adicionar seus arquivos de som (eles ficam onde estão)"
        )

    def _on_listen(self, checked: bool) -> None:
        if checked:
            self._emit(self.listen_requested)
        else:
            self.stop_requested.emit()

    def _emit(self, signal) -> None:
        item_id = self.selected_id()
        if item_id is not None:
            signal.emit(item_id)

    def _update(self) -> None:
        selected = self.selected_id()
        self.listen_button.setEnabled(selected is not None)
        self.place_button.setEnabled(selected is not None and self._can_place)
        self.remove_button.setEnabled(selected in self._removable)
