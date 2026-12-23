"""Legendas do projeto na ordem da timeline: gerar da fala, ir até, editar texto e tempos.

Só exibe e emite sinais; as regras ficam no controlador e no domínio.
"""

from collections.abc import Sequence
from fractions import Fraction

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.domain.captions import MAX_TEXT_LENGTH, PlacedCaption
from app.domain.frame_rate import FrameRate
from app.domain.timing import frames_to_seconds
from app.ui.formatting import format_clock
from app.ui.style import HEADING_STYLE, MUTED_STYLE

HINT = (
    "Gere as legendas da fala das gravações que estão na timeline. Elas ficam presas ao que "
    "foi dito: cortar, mover ou acelerar o clipe não as desalinha. Na exportação elas são "
    "gravadas sobre o vídeo; pause o preview para ver exatamente como ficam."
)


def describe(placed: PlacedCaption, rate: FrameRate) -> str:
    start = format_clock(frames_to_seconds(placed.start, rate))
    end = format_clock(frames_to_seconds(placed.end, rate))
    return f"{start} – {end}\n{placed.caption.text}"


class CaptionsPanel(QWidget):
    generate_requested = Signal()
    cancel_requested = Signal()
    models_requested = Signal()
    seek_requested = Signal(object)  # PlacedCaption
    text_requested = Signal(object, str)  # PlacedCaption, texto
    retime_requested = Signal(object, float, float)  # PlacedCaption, início e fim (s timeline)
    remove_requested = Signal(object)  # PlacedCaption
    emphasis_requested = Signal(object, object)  # PlacedCaption, posições das palavras
    remove_outside_requested = Signal()
    style_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("panel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        title = QLabel("Legendas")
        title.setStyleSheet(HEADING_STYLE)
        layout.addWidget(title)

        buttons = QHBoxLayout()
        self.generate_button = QPushButton("Gerar da fala")
        self.generate_button.setObjectName("primary")
        self.generate_button.clicked.connect(self.generate_requested)
        self.cancel_button = QPushButton("Cancelar")
        self.cancel_button.clicked.connect(self.cancel_requested)
        self.cancel_button.hide()
        self.models_button = QPushButton("Instalar modelo…")
        self.models_button.clicked.connect(self.models_requested)
        self.models_button.hide()
        self.style_button = QPushButton("Estilo…")
        self.style_button.setToolTip("Fonte, cores, tamanho e posição das legendas do projeto")
        self.style_button.clicked.connect(self.style_requested)
        for button in (self.generate_button, self.cancel_button, self.models_button):
            buttons.addWidget(button)
        buttons.addStretch()
        buttons.addWidget(self.style_button)
        layout.addLayout(buttons)

        self.status_label = QLabel(HINT)
        self.status_label.setStyleSheet(MUTED_STYLE)
        self.status_label.setWordWrap(True)
        self.status_label.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status_label)

        outside = QHBoxLayout()
        self.outside_label = QLabel()
        self.outside_label.setStyleSheet(MUTED_STYLE)
        self.outside_label.setWordWrap(True)
        self.outside_button = QPushButton("Remover")
        self.outside_button.setToolTip(
            "Apaga do projeto as legendas de trechos que não estão mais na timeline"
        )
        self.outside_button.clicked.connect(self.remove_outside_requested)
        outside.addWidget(self.outside_label, 1)
        outside.addWidget(self.outside_button)
        layout.addLayout(outside)

        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.list.setSpacing(2)
        self.list.currentItemChanged.connect(lambda *_: self._show_current())
        self.list.itemActivated.connect(lambda item: self.seek_requested.emit(self._of(item)))
        layout.addWidget(self.list, 1)

        form = QFormLayout()
        self.text_edit = QPlainTextEdit()
        self.text_edit.setFixedHeight(56)
        self.text_edit.setPlaceholderText("Texto da legenda (Enter quebra a linha)")
        form.addRow("Texto", self.text_edit)
        self.start_spin = self._spin()
        self.end_spin = self._spin()
        times = QHBoxLayout()
        times.addWidget(self.start_spin)
        times.addWidget(QLabel("até"))
        times.addWidget(self.end_spin)
        form.addRow("Tempo (s)", times)
        layout.addLayout(form)

        actions = QHBoxLayout()
        self.apply_button = QPushButton("Aplicar")
        self.apply_button.setToolTip("Grava o texto e os tempos editados (dá para desfazer)")
        self.apply_button.clicked.connect(self._apply)
        self.seek_button = QPushButton("Ir até")
        self.seek_button.clicked.connect(self._seek)
        self.remove_button = QPushButton("Remover")
        self.remove_button.clicked.connect(self._remove)
        self.words_button = QPushButton("Destacar")
        self.words_button.setToolTip("Palavras desta legenda que saem noutra cor (Estilo…)")
        self.words_menu = QMenu(self.words_button)
        self.words_menu.aboutToShow.connect(self._fill_words)
        self.words_button.setMenu(self.words_menu)
        for button in (
            self.apply_button, self.seek_button, self.words_button, self.remove_button,
        ):  # fmt: skip
            actions.addWidget(button)
        actions.addStretch()
        layout.addLayout(actions)

        self._rate = FrameRate.FPS_30
        self._placed: tuple[PlacedCaption, ...] | None = None
        self.show_captions((), self._rate)
        self.set_outside(0)

    # --- estado vindo do controlador ---
    def set_available(self, unavailable: str | None, offer_install: bool = False) -> None:
        self.generate_button.setEnabled(unavailable is None)
        self.generate_button.setToolTip(unavailable or "")
        self.models_button.setVisible(offer_install)
        if unavailable:
            self.set_status(unavailable)

    def set_busy(self, busy: bool, message: str = "") -> None:
        self.cancel_button.setVisible(busy)
        self.generate_button.setVisible(not busy)
        if message:
            self.set_status(message)

    def set_outside(self, count: int) -> None:
        """Legendas guardadas cujo trecho não está mais na timeline (não aparecem na lista)."""
        self.outside_label.setText(
            f"{count} legenda(s) de trechos fora da timeline (ficam no projeto)." if count else ""
        )
        self.outside_label.setVisible(count > 0)
        self.outside_button.setVisible(count > 0)

    def clear(self) -> None:
        self.show_captions((), self._rate)

    def set_status(self, message: str) -> None:
        self.status_label.setText(message)

    def show_captions(self, placed: Sequence[PlacedCaption], rate: FrameRate) -> None:
        """Mantém a legenda selecionada (mesmo id e posição) quando possível."""
        placed = tuple(placed)
        if placed == self._placed and rate == self._rate:
            return  # nada mudou (ex.: edição de cor num clipe): não refaz a lista
        self._placed = placed
        current = self.current()
        key = None if current is None else (current.caption.caption_id, current.clip_id)
        self._rate = rate
        self.list.blockSignals(True)
        self.list.clear()
        for item_placed in placed:
            item = QListWidgetItem(describe(item_placed, rate))
            item.setData(Qt.ItemDataRole.UserRole, item_placed)
            self.list.addItem(item)
            if key == (item_placed.caption.caption_id, item_placed.clip_id):
                self.list.setCurrentItem(item)
        self.list.blockSignals(False)
        self._show_current()

    # --- leitura ---
    def current(self) -> PlacedCaption | None:
        item = self.list.currentItem()
        return None if item is None else self._of(item)

    def captions(self) -> list[PlacedCaption]:
        return [self._of(self.list.item(row)) for row in range(self.list.count())]

    def _of(self, item: QListWidgetItem) -> PlacedCaption:
        return item.data(Qt.ItemDataRole.UserRole)

    def _spin(self) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setDecimals(2)
        spin.setSingleStep(0.1)
        spin.setRange(0, 10**6)
        spin.setKeyboardTracking(False)
        return spin

    def _show_current(self) -> None:
        placed = self.current()
        enabled = placed is not None
        for widget in (self.text_edit, self.start_spin, self.end_spin, self.apply_button,
                       self.seek_button, self.words_button, self.remove_button):  # fmt: skip
            widget.setEnabled(enabled)
        if placed is None:
            self.text_edit.setPlainText("")
            return
        self.text_edit.setPlainText(placed.caption.text)
        self.start_spin.setValue(float(frames_to_seconds(placed.start, self._rate)))
        self.end_spin.setValue(float(frames_to_seconds(placed.end, self._rate)))

    def _apply(self) -> None:
        placed = self.current()
        if placed is None:
            return
        # lê tudo antes: gravar o texto atualiza a lista e os campos
        text = self.text_edit.toPlainText()[: MAX_TEXT_LENGTH + 1]
        start = Fraction(self.start_spin.value()).limit_denominator(1000)
        end = Fraction(self.end_spin.value()).limit_denominator(1000)
        shown_start = frames_to_seconds(placed.start, self._rate)
        shown_end = frames_to_seconds(placed.end, self._rate)
        moved = abs(start - shown_start) >= Fraction(1, 100) or abs(end - shown_end) >= Fraction(
            1, 100
        )
        if text.strip() != placed.caption.text:
            self.text_requested.emit(placed, text)
        if moved:
            self.retime_requested.emit(placed, float(start), float(end))

    def _fill_words(self) -> None:
        self.words_menu.clear()
        placed = self.current()
        if placed is None:
            return
        for index, word in enumerate(placed.caption.text.split()):
            action = self.words_menu.addAction(word.replace("&", "&&"))
            action.setCheckable(True)
            action.setChecked(index in placed.caption.emphasis)
            action.triggered.connect(lambda _c, i=index: self._toggle_word(placed, i))

    def _toggle_word(self, placed: PlacedCaption, index: int) -> None:
        self.emphasis_requested.emit(placed, tuple({index} ^ set(placed.caption.emphasis)))

    def _seek(self) -> None:
        placed = self.current()
        if placed is not None:
            self.seek_requested.emit(placed)

    def _remove(self) -> None:
        placed = self.current()
        if placed is not None:
            self.remove_requested.emit(placed)
