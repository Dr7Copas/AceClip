"""Aba Biblioteca: efeitos sonoros do AceClip e os seus. Só mostra e emite pedidos."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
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
    "Os efeitos do AceClip são gerados por ele (sem licença de terceiros). Os seus sons, "
    "imagens e fontes ficam onde estão: a biblioteca só guarda o caminho, e tirar da lista "
    "não apaga o arquivo. Use só arquivos que você pode usar (licença de fontes e imagens)."
)
KINDS = (("Sons", "som"), ("Imagens", "imagem"), ("Fontes", "fonte"))
PLACE = {
    "som": ("Pôr na timeline", "Coloca o efeito no cursor, numa trilha de áudio livre"),
    "imagem": ("Pôr por cima do vídeo", "Abre a janela da imagem, do cursor até o fim do vídeo"),
    "fonte": ("", ""),
}
ADD_TIP = {
    "som": "Adicionar seus arquivos de som (eles ficam onde estão)",
    "imagem": "Adicionar suas imagens PNG, JPG ou WebP (elas ficam onde estão)",
    "fonte": "Adicionar suas fontes .ttf ou .otf; aparecem no estilo das legendas e nos textos",
}


class LibraryPanel(QWidget):
    listen_requested = Signal(str)  # item_id
    stop_requested = Signal()
    place_requested = Signal(str)  # item_id
    add_requested = Signal()
    remove_requested = Signal(str)  # item_id
    kind_changed = Signal(str)  # valor de LibraryKind

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("panel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        top = QHBoxLayout()
        title = QLabel("Biblioteca")
        title.setStyleSheet(HEADING_STYLE)
        self.kind_combo = QComboBox()
        for text, value in KINDS:
            self.kind_combo.addItem(text, value)
        top.addWidget(title)
        top.addStretch()
        top.addWidget(self.kind_combo)
        layout.addLayout(top)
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
        self._place_reason = ""
        self._available: str | None = None
        self._removable: set[str] = set()
        self.kind_combo.currentIndexChanged.connect(self._on_kind)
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

    def kind(self) -> str:
        return self.kind_combo.currentData()

    def set_can_place(self, can: bool, reason: str = "") -> None:
        self._can_place = can
        self._place_reason = reason
        self._update()

    def set_listening(self, listening: bool) -> None:
        self.listen_button.blockSignals(True)
        self.listen_button.setChecked(listening)
        self.listen_button.setText("Parar" if listening else "Ouvir")
        self.listen_button.blockSignals(False)

    def set_available(self, reason: str | None) -> None:
        self._available = reason
        self.add_button.setEnabled(reason is None)
        self.add_button.setToolTip(reason or ADD_TIP[self.kind()])

    def _on_kind(self) -> None:
        if self.listen_button.isChecked():
            self.listen_button.setChecked(False)
        self.set_available(self._available)
        self.kind_changed.emit(self.kind())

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
        kind = self.kind()
        text, tip = PLACE[kind]
        self.listen_button.setVisible(kind == "som")
        self.place_button.setVisible(bool(text))
        self.place_button.setText(text)
        self.place_button.setToolTip(self._place_reason or tip)
        self.listen_button.setEnabled(selected is not None)
        self.place_button.setEnabled(selected is not None and self._can_place)
        self.remove_button.setEnabled(selected in self._removable)
