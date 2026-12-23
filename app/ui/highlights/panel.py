"""Lista de destaques sugeridos para a mídia selecionada. Só exibe e emite sinais."""

from collections.abc import Callable, Sequence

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

from app.domain.highlights import Highlight
from app.domain.media import MediaSource
from app.ui.formatting import format_duration
from app.ui.style import HEADING_STYLE, MUTED_STYLE

HINT = (
    "Selecione uma gravação com fala (live, sessão com amigos) e clique em Analisar. O áudio é "
    "transcrito e os momentos com reações (“boa!”, “nossa”, risadas, palavrões) viram "
    "candidatos: confira antes de usar."
)


def describe(highlight: Highlight) -> str:
    span = f"{format_duration(highlight.start)} – {format_duration(highlight.end)}"
    seconds = round(float(highlight.duration))
    text = f"{highlight.score}  ·  {span}  ({seconds} s)\n{', '.join(highlight.reasons)}"
    if highlight.quote:
        quote = highlight.quote if len(highlight.quote) <= 90 else highlight.quote[:89] + "…"
        text += f"\n“{quote}”"
    return text


class HighlightsPanel(QWidget):
    analyze_requested = Signal()
    cancel_requested = Signal()
    add_requested = Signal(list)  # [Highlight] marcados
    clip_requested = Signal(list)  # [Highlight] marcados: clipe pronto para exportar
    show_requested = Signal(object)  # Highlight
    mark_requested = Signal(object)  # Highlight
    discard_requested = Signal(object)  # Highlight
    current_changed = Signal(object)  # Highlight na linha escolhida, ou None
    models_requested = Signal()  # abrir "Modelos de IA"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("panel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)

        title = QLabel("Destaques")
        title.setStyleSheet(HEADING_STYLE)
        layout.addWidget(title)
        self.media_label = QLabel()
        self.media_label.setWordWrap(True)
        self.media_label.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.media_label)

        buttons = QHBoxLayout()
        self.analyze_button = QPushButton("Analisar")
        self.analyze_button.setObjectName("primary")
        self.analyze_button.clicked.connect(self.analyze_requested)
        self.cancel_button = QPushButton("Cancelar")
        self.cancel_button.clicked.connect(self.cancel_requested)
        self.cancel_button.hide()
        buttons.addWidget(self.analyze_button)
        buttons.addWidget(self.cancel_button)
        self.models_button = QPushButton("Instalar modelo…")
        self.models_button.clicked.connect(self.models_requested)
        self.models_button.hide()
        buttons.addWidget(self.models_button)
        buttons.addStretch()
        layout.addLayout(buttons)

        self.status_label = QLabel(HINT)
        self.status_label.setStyleSheet(MUTED_STYLE)
        self.status_label.setWordWrap(True)
        self.status_label.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status_label)

        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.list.setSpacing(2)
        self.list.itemActivated.connect(lambda item: self.show_requested.emit(self._of(item)))
        self.list.currentItemChanged.connect(lambda *_: self._on_current())
        self.list.itemChanged.connect(lambda _item: self._update_buttons())
        layout.addWidget(self.list, 1)

        self.clip_button = QPushButton("Criar clipe com os marcados")
        self.clip_button.setObjectName("primary")
        self.clip_button.setToolTip(
            "Põe os marcados no fim da timeline com o enquadramento escolhido no preview, gera "
            "as legendas da fala e abre a exportação"
        )
        self.clip_button.clicked.connect(lambda: self.clip_requested.emit(self.checked()))
        layout.addWidget(self.clip_button)

        actions = QHBoxLayout()
        self.add_button = QPushButton("Adicionar à timeline")
        self.add_button.setToolTip("Coloca os destaques marcados no fim da timeline, em ordem")
        self.add_button.clicked.connect(lambda: self.add_requested.emit(self.checked()))
        self.show_button = QPushButton("Ver")
        self.show_button.setToolTip("Leva o cursor ao trecho, se ele já estiver na timeline")
        self.show_button.clicked.connect(self._show_current)
        self.mark_button = QPushButton("Marcar")
        self.mark_button.setToolTip("Marcador no pico, se o trecho já estiver na timeline")
        self.mark_button.clicked.connect(self._mark_current)
        self.discard_button = QPushButton("Descartar")
        self.discard_button.setToolTip("Tira a sugestão da lista")
        self.discard_button.clicked.connect(self._discard_current)
        for button in (self.add_button, self.show_button, self.mark_button, self.discard_button):
            actions.addWidget(button)
        actions.addStretch()
        layout.addLayout(actions)

        self._can_show: Callable[[Highlight], bool] = lambda _highlight: False
        self.set_media(None)

    # --- estado vindo do controlador ---
    def set_media(
        self, source: MediaSource | None, unavailable: str | None = None, offer_install=False
    ) -> None:
        self.models_button.setVisible(offer_install)
        self.media_label.setText(source.display_name if source else "Nenhuma mídia selecionada")
        self.analyze_button.setEnabled(source is not None and unavailable is None)
        self.analyze_button.setToolTip(unavailable or "")
        if unavailable:
            self.set_status(unavailable)

    def set_busy(self, busy: bool, message: str = "") -> None:
        self.cancel_button.setVisible(busy)
        self.analyze_button.setVisible(not busy)
        if message:
            self.set_status(message)

    def set_status(self, message: str) -> None:
        self.status_label.setText(message)

    def set_locator(self, can_show: Callable[[Highlight], bool]) -> None:
        self._can_show = can_show
        self._update_buttons()

    def show_highlights(self, highlights: Sequence[Highlight] | None) -> None:
        """``None``: ainda não analisada (a lista fica vazia, com a dica)."""
        self.list.blockSignals(True)
        self.list.clear()
        for highlight in highlights or ():
            item = QListWidgetItem(describe(highlight))
            item.setData(Qt.ItemDataRole.UserRole, highlight)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            self.list.addItem(item)
        self.list.blockSignals(False)
        if highlights is None:
            self.set_status(HINT)
        elif not highlights:
            self.set_status(
                "Nenhuma reação encontrada na fala (a lista de reações é em português)."
            )
        else:
            self.set_status(
                f"{len(highlights)} candidatos para revisar, do mais forte para o mais fraco. "
                "Leia a frase, confira e marque os bons."
            )
        self._update_buttons()

    # --- leitura ---
    def highlights(self) -> list[Highlight]:
        return [self._of(self.list.item(row)) for row in range(self.list.count())]

    def checked(self) -> list[Highlight]:
        return [
            self._of(self.list.item(row))
            for row in range(self.list.count())
            if self.list.item(row).checkState() is Qt.CheckState.Checked
        ]

    def _of(self, item: QListWidgetItem) -> Highlight:
        return item.data(Qt.ItemDataRole.UserRole)

    def _on_current(self) -> None:
        self._update_buttons()
        current = self.list.currentItem()
        self.current_changed.emit(None if current is None else self._of(current))

    def _update_buttons(self) -> None:
        current = self.list.currentItem()
        self.add_button.setEnabled(bool(self.checked()))
        self.clip_button.setEnabled(bool(self.checked()))
        self.discard_button.setEnabled(current is not None)
        located = current is not None and self._can_show(self._of(current))
        self.show_button.setEnabled(located)
        self.mark_button.setEnabled(located)

    def _mark_current(self) -> None:
        current = self.list.currentItem()
        if current is not None:
            self.mark_requested.emit(self._of(current))

    def _show_current(self) -> None:
        current = self.list.currentItem()
        if current is not None:
            self.show_requested.emit(self._of(current))

    def _discard_current(self) -> None:
        row = self.list.currentRow()
        if row >= 0:
            item = self.list.takeItem(row)
            self.discard_requested.emit(self._of(item))
            self._update_buttons()
