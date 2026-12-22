"""Tela inicial: Projeto de vídeo (editor livre), Gameplay Clips, Music Edits, abrir projeto
e projetos recentes.

Só exibe e emite sinais; quem carrega a lista e decide o que fazer é a ``MainWindow``.
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction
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

from app.application.use_cases import RecentProjectEntry
from app.ui.style import HEADING_STYLE, MUTED_STYLE, TITLE_STYLE

MISSING_SUFFIX = " — arquivo não encontrado"


class StartScreen(QWidget):
    new_requested = Signal()
    open_requested = Signal()
    recent_activated = Signal(object)  # RecentProjectEntry
    recent_remove_requested = Signal(object)  # RecentProjectEntry
    clear_recent_requested = Signal()
    gameplay_requested = Signal()  # começar o fluxo Gameplay Clips
    models_requested = Signal()  # instalar o modelo de transcrição
    music_requested = Signal()  # começar o fluxo Music Edits

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(36, 28, 36, 28)
        layout.setSpacing(14)

        title = QLabel("AceClip")
        title.setStyleSheet(TITLE_STYLE)
        layout.addWidget(title)

        actions = QHBoxLayout()
        self.open_button = QPushButton("Abrir projeto…")
        self.open_button.clicked.connect(self.open_requested)
        actions.addWidget(self.open_button)
        actions.addStretch()
        layout.addLayout(actions)
        cards = QHBoxLayout()
        cards.addWidget(self._video_card(), 1)
        cards.addWidget(self._gameplay_card(), 1)
        cards.addWidget(self._music_card(), 1)
        layout.addLayout(cards)

        recent_header = QHBoxLayout()
        recent_title = QLabel("Projetos recentes")
        recent_title.setStyleSheet(HEADING_STYLE)
        recent_header.addWidget(recent_title)
        recent_header.addStretch()
        self.clear_button = QPushButton("Limpar lista")
        self.clear_button.clicked.connect(self.clear_recent_requested)
        recent_header.addWidget(self.clear_button)
        layout.addLayout(recent_header)

        self.status_label = QLabel()
        self.status_label.setStyleSheet(MUTED_STYLE)
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        self.recent_list = QListWidget()
        self.recent_list.itemActivated.connect(self._on_item_activated)
        self.recent_list.setContextMenuPolicy(Qt.ContextMenuPolicy.ActionsContextMenu)
        remove_action = QAction("Remover da lista", self.recent_list)
        remove_action.triggered.connect(self._on_remove_selected)
        self.recent_list.addAction(remove_action)
        layout.addWidget(self.recent_list, 1)

        self.set_loading()

    @staticmethod
    def _card(title_text: str, about_text: str) -> tuple[QWidget, QVBoxLayout, QLabel]:
        """Cartão de fluxo: título, explicação e (embaixo) o motivo de estar indisponível."""
        card = QWidget()
        card.setObjectName("panel")
        card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        box = QVBoxLayout(card)
        box.setContentsMargins(16, 12, 16, 12)
        title = QLabel(title_text)
        title.setStyleSheet(HEADING_STYLE)
        box.addWidget(title)
        about = QLabel(about_text)
        about.setWordWrap(True)
        about.setStyleSheet(MUTED_STYLE)
        box.addWidget(about)
        reason = QLabel()
        reason.setWordWrap(True)
        reason.setStyleSheet(MUTED_STYLE)
        reason.hide()
        return card, box, reason

    def _video_card(self) -> QWidget:
        card, box, _reason = self._card(
            "Projeto de vídeo",
            "O editor livre: junte vídeos e músicas na timeline, corte, e use transições, cor, "
            "velocidade, legendas, textos, imagens por cima e efeitos sonoros.",
        )
        self.new_button = QPushButton("Novo projeto de vídeo…")
        self.new_button.setObjectName("primary")
        self.new_button.clicked.connect(self.new_requested)
        row = QHBoxLayout()
        row.addWidget(self.new_button)
        row.addStretch()
        box.addLayout(row)
        box.addStretch()
        return card

    def _music_card(self) -> QWidget:
        card, box, self.music_reason = self._card(
            "Music Edits",
            "Uma música e os seus clipes viram um edit cortado nas batidas: o AceClip analisa "
            "o ritmo e monta; você escolhe o trecho e o estilo, ajusta e exporta.",
        )
        row = QHBoxLayout()
        self.music_button = QPushButton("Começar com uma música…")
        self.music_button.setObjectName("primary")
        self.music_button.clicked.connect(self.music_requested)
        self.music_format = QComboBox()
        self.music_format.addItem("Vertical 9:16 (Shorts)", True)
        self.music_format.addItem("Horizontal 16:9", False)
        row.addWidget(self.music_button)
        row.addStretch()
        box.addLayout(row)
        shape = QHBoxLayout()  # embaixo: três cartões cabem na janela mínima
        shape.addWidget(self.music_format)
        shape.addStretch()
        box.addLayout(shape)
        box.addWidget(self.music_reason)
        box.addStretch()
        return card

    def music_vertical(self) -> bool:
        return bool(self.music_format.currentData())

    def set_music(self, unavailable: str | None) -> None:
        self.music_button.setEnabled(unavailable is None)
        self.music_reason.setText(unavailable or "")
        self.music_reason.setVisible(unavailable is not None)

    def _gameplay_card(self) -> QWidget:
        card, box, self.gameplay_reason = self._card(
            "Gameplay Clips",
            "De uma gravação longa a um clipe vertical: o AceClip transcreve a fala e sugere os "
            "momentos com reação; você escolhe, e o clipe sai preenchendo a tela 9:16, com "
            "legendas, pronto para exportar.",
        )
        row = QHBoxLayout()
        self.gameplay_button = QPushButton("Começar com uma gravação…")
        self.gameplay_button.setObjectName("primary")
        self.gameplay_button.clicked.connect(self.gameplay_requested)
        self.gameplay_models_button = QPushButton("Instalar modelo…")
        self.gameplay_models_button.clicked.connect(self.models_requested)
        self.gameplay_models_button.hide()
        row.addWidget(self.gameplay_button)
        row.addWidget(self.gameplay_models_button)
        row.addStretch()
        box.addLayout(row)
        box.addWidget(self.gameplay_reason)
        box.addStretch()
        return card

    def set_gameplay(self, unavailable: str | None, offer_install: bool = False) -> None:
        """Indisponível: botão desligado com o motivo (e, se for só o modelo, instalar)."""
        self.gameplay_button.setEnabled(unavailable is None)
        self.gameplay_reason.setText(unavailable or "")
        self.gameplay_reason.setVisible(unavailable is not None)
        self.gameplay_models_button.setVisible(unavailable is not None and offer_install)

    # --- estado exibido ---
    def set_loading(self) -> None:
        self.recent_list.clear()
        self.recent_list.hide()
        self.clear_button.setEnabled(False)
        self.status_label.setText("Carregando projetos recentes…")
        self.status_label.show()

    def set_entries(self, entries: list[RecentProjectEntry]) -> None:
        self.recent_list.clear()
        for entry in entries:
            text = f"{entry.name}\n{entry.path}"
            if not entry.exists:
                text += MISSING_SUFFIX
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, entry)
            item.setToolTip(str(entry.path))
            if not entry.exists:
                item.setForeground(Qt.GlobalColor.gray)
            self.recent_list.addItem(item)
        has_entries = bool(entries)
        self.recent_list.setVisible(has_entries)
        self.clear_button.setEnabled(has_entries)
        self.status_label.setText("" if has_entries else "Nenhum projeto recente.")
        self.status_label.setVisible(not has_entries)

    def set_error(self, message: str) -> None:
        self.recent_list.clear()
        self.recent_list.hide()
        self.clear_button.setEnabled(False)
        self.status_label.setText(f"Não foi possível carregar os projetos recentes: {message}")
        self.status_label.show()

    def entries(self) -> list[RecentProjectEntry]:
        return [
            self.recent_list.item(i).data(Qt.ItemDataRole.UserRole)
            for i in range(self.recent_list.count())
        ]

    # --- interno ---
    def _on_item_activated(self, item: QListWidgetItem) -> None:
        self.recent_activated.emit(item.data(Qt.ItemDataRole.UserRole))

    def _on_remove_selected(self) -> None:
        item = self.recent_list.currentItem()
        if item is not None:
            self.recent_remove_requested.emit(item.data(Qt.ItemDataRole.UserRole))
