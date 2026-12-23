"""Janela "Amostras das transições": cada tipo se mexendo no corte escolhido. Só mostra o que
recebe e emite pedidos; marcar uma amostra não muda o projeto."""

from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.domain.timeline import Direction, TransitionKind
from app.ui.screens.transition_section import DIRECTION_CHOICES, TRANSITION_GROUPS
from app.ui.style import HEADING_STYLE, MUTED_STYLE

COLUMNS = 5
VISIBLE_HEIGHT = 540  # numa tela baixa, a janela encolhe e a lista rola
PICTURE = QSize(168, 128)
TICK_MS = 70
REST_TICKS = 6  # parada no clipe que entra, antes de repetir
NOTE = (
    "Amostras feitas com as imagens deste corte. Na linha do tempo, a transição usa a duração "
    "escolhida no painel."
)
NO_SAMPLE = "sem amostra"
FAILED = "Não foi possível gerar {n} amostra(s). Confira se os arquivos do corte ainda existem."


class TransitionGallery(QDialog):
    direction_changed = Signal(object)  # Direction
    use_requested = Signal(object, object)  # TransitionKind, Direction
    use_everywhere_requested = Signal(object, object)

    def __init__(
        self,
        kind: TransitionKind | None,
        direction: Direction,
        pictures: int,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Amostras das transições")
        self._pictures = pictures
        self._frames: dict[TransitionKind, list[QIcon]] = {}
        self._failed: set[TransitionKind] = set()
        self._tick = 0
        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        self.direction_combo = QComboBox()
        for text, value in DIRECTION_CHOICES:
            self.direction_combo.addItem(text, value)
        self.direction_combo.setCurrentIndex([d for _t, d in DIRECTION_CHOICES].index(direction))
        self.direction_combo.setToolTip(
            "Só para as transições que têm direção. No giro: esquerda e cima são anti-horário; "
            "direita e baixo, horário."
        )
        top.addWidget(QLabel("Direção"))
        top.addWidget(self.direction_combo)
        top.addStretch()
        self.status_label = QLabel()
        self.status_label.setStyleSheet(MUTED_STYLE)
        top.addWidget(self.status_label)
        layout.addLayout(top)
        holder = QWidget()
        rows = QVBoxLayout(holder)
        rows.setContentsMargins(0, 0, 0, 0)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        layout.addWidget(self.area, 1)
        self._group = QButtonGroup(self)
        self.buttons: dict[TransitionKind, QToolButton] = {}
        self._names: dict[TransitionKind, str] = {}  # texto inteiro, para a dica
        for title, choices in TRANSITION_GROUPS:
            heading = QLabel(title)
            heading.setStyleSheet(HEADING_STYLE)
            rows.addWidget(heading)
            grid = QGridLayout()
            grid.setColumnStretch(COLUMNS, 1)
            rows.addLayout(grid)
            self._fill(grid, choices, kind)
        self.area.setWidget(holder)
        bar = self.area.verticalScrollBar().sizeHint().width()
        self.area.setMinimumWidth(holder.sizeHint().width() + bar + 4)
        self.resize(self.sizeHint().width(), VISIBLE_HEIGHT + 130)
        note = QLabel(NOTE)
        note.setStyleSheet(MUTED_STYLE)
        note.setWordWrap(True)
        layout.addWidget(note)
        bottom = QHBoxLayout()
        bottom.addStretch()
        self.everywhere_button = QPushButton("Usar em todos os cortes")
        self.use_button = QPushButton("Usar neste corte")
        self.use_button.setObjectName("primary")
        close = QPushButton("Fechar")
        for button in (close, self.everywhere_button, self.use_button):
            button.setAutoDefault(False)
            bottom.addWidget(button)
        layout.addLayout(bottom)

        self.use_button.clicked.connect(lambda: self._ask(self.use_requested))
        self.everywhere_button.clicked.connect(lambda: self._ask(self.use_everywhere_requested))
        close.clicked.connect(self.reject)
        self._group.buttonToggled.connect(lambda _b, _on: self._sync())
        self.direction_combo.currentIndexChanged.connect(
            lambda _i: self.direction_changed.emit(self.direction())
        )
        self._timer = QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self.advance)
        self._timer.start()
        self._sync()

    def _fill(self, grid: QGridLayout, choices, kind: TransitionKind | None) -> None:
        for index, (text, value) in enumerate(choices):
            button = QToolButton()
            button.setText(text.split(" (")[0])
            button.setToolTip(text)
            self._names[value] = text
            button.setCheckable(True)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            button.setIconSize(PICTURE)
            button.setFixedSize(PICTURE.width() + 16, PICTURE.height() + 34)
            button.setChecked(value == kind)
            self._group.addButton(button)
            self.buttons[value] = button
            grid.addWidget(button, index // COLUMNS, index % COLUMNS)

    def show_chosen(self) -> None:
        """Rola até a transição que o corte já tem."""
        kind = self.chosen()
        if kind is not None:
            self.area.widget().adjustSize()
            self.area.ensureWidgetVisible(self.buttons[kind])

    def direction(self) -> Direction:
        return Direction(self.direction_combo.currentData())

    def chosen(self) -> TransitionKind | None:
        return next((kind for kind, button in self.buttons.items() if button.isChecked()), None)

    def clear_sample(self, kind: TransitionKind) -> None:
        self._frames.pop(kind, None)
        self._failed.discard(kind)
        self.buttons[kind].setIcon(QIcon())
        self.buttons[kind].setToolTip(self._names[kind])

    def show_sample(self, kind: TransitionKind, strip: Path | None) -> None:
        """``strip``: os quadros lado a lado; None = não deu para gerar."""
        picture = QPixmap(str(strip)) if strip is not None else QPixmap()
        self.clear_sample(kind)
        if picture.isNull():
            self._failed.add(kind)
            self.buttons[kind].setToolTip(f"{self._names[kind]}: {NO_SAMPLE}")
            return
        width = picture.width() // self._pictures
        self._frames[kind] = [
            QIcon(
                picture.copy(index * width, 0, width, picture.height()).scaled(
                    PICTURE,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
            for index in range(self._pictures)
        ]
        self.buttons[kind].setIcon(self._frames[kind][0])

    def set_progress(self, done: int, total: int) -> None:
        if done < total:
            text = f"Preparando amostras… {done} de {total}"
        else:
            text = FAILED.format(n=len(self._failed)) if self._failed else ""
        self.status_label.setText(text)

    def advance(self) -> None:
        self._tick = (self._tick + 1) % (self._pictures + REST_TICKS)
        index = min(self._tick, self._pictures - 1)
        for kind, frames in self._frames.items():
            self.buttons[kind].setIcon(frames[index])

    def _sync(self) -> None:
        chosen = self.chosen()
        self.use_button.setEnabled(chosen is not None)
        self.everywhere_button.setEnabled(chosen is not None)

    def _ask(self, signal) -> None:
        kind = self.chosen()
        if kind is not None:
            direction = self.direction()
            self.accept()
            signal.emit(kind, direction)
