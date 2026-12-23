"""A tela de enquadramento: guarda o rascunho enquanto o mouse arrasta e avisa ao soltar."""

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStackedLayout,
    QVBoxLayout,
    QWidget,
)

from app.domain.timeline.layout import (
    SCALE,
    Crop,
    Layout,
    Size,
    Stack,
    first_stack,
    full_crop,
    full_layout,
    leaves_bars,
    moved,
    placed,
    resized,
    resized_full,
    shape_for,
    stack_shapes,
    with_split,
)
from app.ui.framing.views import BOTTOM, TOP, ResultView, SourceView
from app.ui.style import MUTED, TEXT


def _icon(stacked: bool) -> QIcon:
    pixmap = QPixmap(32, 32)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor(TEXT), 3))
    painter.drawRoundedRect(QRectF(8, 3, 16, 26), 3, 3)
    if stacked:
        painter.drawLine(8, 13, 24, 13)
    painter.end()
    return QIcon(pixmap)


class FramingStage(QWidget):
    layout_chosen = Signal(object)  # Layout: o mouse soltou ou o modo mudou
    wide_toggled = Signal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.source_view = SourceView()
        self.result_view = ResultView()
        self.dragging = False
        self._layout = Layout()
        self._full = Crop(0, 0, SCALE, SCALE)
        self._before: tuple[Layout, Crop] = (self._layout, self._full)  # no clique
        self._last_stack: Stack | None = None  # voltar a Empilhado, ou a próxima gravação
        self._exact: QPixmap | None = None
        self._ready = False

        self.full_button = QPushButton("Cheia")
        self.full_button.setToolTip(
            "Uma parte da gravação na tela toda. Puxe um canto além da altura para mostrar mais "
            "dos lados: em cima e embaixo fica a imagem borrada"
        )
        self.stack_button = QPushButton("Empilhado")
        self.stack_button.setToolTip(
            "Duas partes da gravação, uma em cima da outra: por exemplo, a webcam e o jogo"
        )
        self._modes = QButtonGroup(self)
        for stacked, button in enumerate((self.full_button, self.stack_button)):
            button.setCheckable(True)
            button.setIcon(_icon(bool(stacked)))
            button.setIconSize(QSize(16, 16))
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self._modes.addButton(button, stacked)
        self._modes.idClicked.connect(lambda number: self._choose_mode(bool(number)))
        self.everywhere_box = QCheckBox("Todos os clipes")
        self.everywhere_box.setToolTip(
            "Marcado: o que você mudar aqui vale para todos os clipes desta gravação que estão "
            "na timeline. Desmarcado: só para o clipe no cursor."
        )
        self.wide_button = QPushButton("Ampliar")
        self.wide_button.setCheckable(True)
        self.wide_button.setToolTip("Esconde os painéis dos lados para dar mais espaço")
        self.wide_button.toggled.connect(self.wide_toggled)
        for widget in (self.everywhere_box, self.wide_button):
            widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        editor = QWidget()
        columns = QHBoxLayout(editor)
        columns.setContentsMargins(0, 0, 0, 0)
        left, right = QVBoxLayout(), QVBoxLayout()
        left.addWidget(self.source_view, 1)
        options = QHBoxLayout()
        options.addWidget(self.everywhere_box)
        options.addStretch()
        options.addWidget(self.wide_button)
        left.addLayout(options)
        right.addWidget(self.result_view, 1)
        modes = QHBoxLayout()
        modes.addStretch()
        modes.addWidget(self.full_button)
        modes.addWidget(self.stack_button)
        modes.addStretch()
        right.addLayout(modes)
        columns.addLayout(left, 7)
        columns.addLayout(right, 3)

        self.message = QLabel()
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message.setWordWrap(True)
        self.message.setStyleSheet(f"color: {MUTED};")
        self._pages = QStackedLayout(self)
        self._pages.addWidget(self.message)
        self._pages.addWidget(editor)
        self._editor = editor

        source, result = self.source_view, self.result_view
        for view in (source, result):
            view.pressed.connect(self._begin)
            view.released.connect(self._finish)
        source.crop_moved.connect(self._move)
        source.corner_pulled.connect(self._pull)
        result.split_moved.connect(self._move_split)

    # --- estado vindo do controlador ---
    def show_message(self, text: str) -> None:
        self.message.setText(text)
        self._pages.setCurrentWidget(self.message)

    def show_layout(
        self, layout: Layout, source: Size, canvas: Size, *, editable: bool, planned: bool
    ) -> None:
        """``planned``: ainda não há clipe; o enquadramento vale para os que forem criados."""
        self._pages.setCurrentWidget(self._editor)
        self.everywhere_box.setVisible(not planned)
        state = (layout, source, canvas, editable)
        views = (self.source_view, self.result_view)
        if self._ready and state == (self._layout, views[0].source, views[0].canvas,
                                     views[0].editable):  # fmt: skip
            return
        self._ready = True
        for view in views:
            view.source, view.canvas, view.editable = source, canvas, editable
        for button in (self.full_button, self.stack_button, self.everywhere_box):
            button.setEnabled(editable)
        self._layout = layout
        if layout.stack is None:
            self._full = full_crop(layout, source, canvas)
        else:
            self._last_stack = layout.stack
        self._draw()

    def set_picture(self, image: QImage | None) -> None:
        self.source_view.set_image(image)
        self.result_view.set_image(image)

    def set_exact(self, picture: QPixmap | None) -> None:
        """O quadro parado como sai na exportação; arrastando, vale o rascunho."""
        self._exact = picture
        self._draw_exact()

    @property
    def layout_shown(self) -> Layout:
        return self._layout

    # --- edição ---
    @property
    def _sizes(self) -> tuple[Size, Size]:
        return self.source_view.source, self.source_view.canvas

    def _choose_mode(self, stacked: bool) -> None:
        source, canvas = self._sizes
        current = self._layout.stack
        if stacked == (current is not None):
            return
        if stacked:
            last = self._last_stack
            stack = (
                first_stack(source, canvas, self._full.center)
                if last is None
                else with_split(last, last.split, source, canvas)
            )
            self._change(Layout(stack))
        else:
            crop = placed(current.bottom.center, SCALE, shape_for(canvas, source))
            self._change_full(crop)
        self.layout_chosen.emit(self._layout)

    def _begin(self) -> None:
        self.dragging = True
        self._before = (self._layout, self._full)
        self._draw_exact()

    def _finish(self) -> None:
        self.dragging = False
        if self._layout != self._before[0]:
            self.layout_chosen.emit(self._layout)
        self._draw_exact()

    def _crop(self, name: str) -> Crop:
        """O recorte como estava no clique."""
        layout, full = self._before
        if layout.stack is None:
            return full
        return layout.stack.top if name == TOP else layout.stack.bottom

    def _move(self, name: str, dx: float, dy: float) -> None:
        self._set_crop(name, moved(self._crop(name), dx, dy))

    def _pull(self, name: str, right: int, down: int, x: float, y: float) -> None:
        source, canvas = self._sizes
        stack = self._layout.stack
        if stack is None:
            crop = resized_full(self._crop(name), (right, down), (x, y), source, canvas)
        else:
            shape = stack_shapes(stack.split, source, canvas)[name == BOTTOM]
            crop = resized(self._crop(name), (right, down), (x, y), shape)
        self._set_crop(name, crop)

    def _set_crop(self, name: str, crop: Crop) -> None:
        stack = self._layout.stack
        if stack is None:
            self._change_full(crop)
        elif name == TOP:
            self._change(Layout(Stack(crop, stack.bottom, stack.split)))
        else:
            self._change(Layout(Stack(stack.top, crop, stack.split)))

    def _move_split(self, split: int) -> None:
        stack = self._before[0].stack
        if stack is not None:
            self._change(Layout(with_split(stack, split, *self._sizes)))

    def _change_full(self, crop: Crop) -> None:
        """O que passa do que cabe na tela recebe o fundo borrado. Só mover um clipe que está
        com bordas pretas não muda isso."""
        before, full = self._before
        only_moved = (crop.width, crop.height) == (full.width, full.height)
        had_bars = before.stack is None and leaves_bars(full, *self._sizes)
        keeps = self.dragging and had_bars and only_moved
        blur = before.blur_background if keeps else True
        self._full = crop
        self._change(full_layout(crop, *self._sizes, blur))

    def _change(self, layout: Layout) -> None:
        self._layout = layout
        if layout.stack is not None:
            self._last_stack = layout.stack
        self._draw()

    # --- desenho ---
    def _draw(self) -> None:
        stack = self._layout.stack
        self.source_view.crops = (
            {BOTTOM: self._full} if stack is None else {TOP: stack.top, BOTTOM: stack.bottom}
        )
        self.result_view.layout_shown = self._layout
        (self.full_button if stack is None else self.stack_button).setChecked(True)
        self._draw_exact()
        self.source_view.update()

    def _draw_exact(self) -> None:
        self.result_view.exact = None if self.dragging else self._exact
        self.result_view.update()
