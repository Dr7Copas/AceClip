"""As duas imagens da tela de enquadramento. Só desenham e traduzem o mouse; as contas dos
recortes ficam em ``domain.timeline.layout``."""

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QSizePolicy, QWidget

from app.domain.timeline.layout import SCALE, Crop, Layout, Size, split_heights

TOP, BOTTOM = "top", "bottom"
TOP_COLOR = QColor("#f04fd8")  # a webcam
BOTTOM_COLOR = QColor("#35d5e6")  # o jogo (e a tela cheia)
SHADE = QColor(0, 0, 0, 140)
MARGIN = 7  # as alças dos cantos passam da imagem
HANDLE = 10
REACH = 12  # distância do canto em que o mouse já pega a alça
GRIP = QSize(58, 18)
BLUR = QSize(12, 12)  # quanto menor, mais borrado
CORNERS = ((-1, -1), (1, -1), (-1, 1), (1, 1))


def fitted(size: Size, area: QRectF) -> QRectF:
    """O maior retângulo com a proporção de ``size`` no meio da área."""
    if area.width() <= 0 or area.height() <= 0:
        return QRectF()
    scale = min(area.width() / size[0], area.height() / size[1])
    width, height = size[0] * scale, size[1] * scale
    return QRectF(area.center().x() - width / 2, area.center().y() - height / 2, width, height)


class _View(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.image: QImage | None = None
        self.source: Size = (16, 9)
        self.canvas: Size = (9, 16)
        self.editable = False

    def set_image(self, image: QImage | None) -> None:
        self.image = image
        self.update()


class SourceView(_View):
    """A gravação inteira, com as caixas do que aparece no vídeo."""

    pressed = Signal()
    crop_moved = Signal(str, float, float)  # caixa, quanto o mouse andou desde o clique
    corner_pulled = Signal(str, int, int, float, float)  # caixa, canto, ponto do mouse
    released = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(150, 100)
        self.setAccessibleName("Gravação inteira")
        self.crops: dict[str, Crop] = {}
        self._drag: tuple[str, tuple[int, int] | None, QPointF] | None = None

    @property
    def picture_rect(self) -> QRectF:
        area = QRectF(self.rect()).adjusted(MARGIN, MARGIN, -MARGIN, -MARGIN)
        return fitted(self.source, area)

    def box(self, name: str) -> QRectF:
        picture, crop = self.picture_rect, self.crops[name]
        return QRectF(
            picture.x() + picture.width() * crop.x / SCALE,
            picture.y() + picture.height() * crop.y / SCALE,
            picture.width() * crop.width / SCALE,
            picture.height() * crop.height / SCALE,
        )

    # --- mouse ---
    def _at(self, position: QPointF) -> tuple[str, tuple[int, int] | None] | None:
        """O que está sob o mouse: os cantos primeiro, a webcam antes do jogo."""
        names = [name for name in (TOP, BOTTOM) if name in self.crops]
        for name in names:
            for corner in CORNERS:
                distance = position - _corner(self.box(name), corner)
                if max(abs(distance.x()), abs(distance.y())) <= REACH:
                    return name, corner
        return next(((n, None) for n in names if self.box(n).contains(position)), None)

    def _point(self, position: QPointF) -> tuple[float, float]:
        picture = self.picture_rect
        return (
            (position.x() - picture.x()) * SCALE / picture.width(),
            (position.y() - picture.y()) * SCALE / picture.height(),
        )

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() is not Qt.MouseButton.LeftButton or not self.editable:
            return
        found = self._at(event.position())
        if found is not None and self.picture_rect.width() > 0:
            self._drag = (*found, event.position())
            self.pressed.emit()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag is None:
            found = self._at(event.position()) if self.editable else None
            self.setCursor(_cursor(found))
            return
        name, corner, start = self._drag
        x, y = self._point(event.position())
        if corner is None:
            from_x, from_y = self._point(start)
            self.crop_moved.emit(name, x - from_x, y - from_y)
        else:
            self.corner_pulled.emit(name, *corner, x, y)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() is Qt.MouseButton.LeftButton and self._drag is not None:
            self._drag = None
            self.released.emit()

    # --- desenho ---
    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        picture = self.picture_rect
        painter.fillRect(picture, Qt.GlobalColor.black)
        if self.image is not None:
            painter.drawImage(picture, self.image)
        outside = QPainterPath()
        outside.addRect(picture)
        for name in self.crops:
            shown = QPainterPath()
            shown.addRect(self.box(name))
            outside = outside.subtracted(shown)
        painter.fillPath(outside, SHADE)
        for name in (BOTTOM, TOP):  # a webcam por cima
            if name in self.crops:
                self._draw_box(painter, self.box(name), _color(name))

    def _draw_box(self, painter: QPainter, box: QRectF, color: QColor) -> None:
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(color, 2))
        painter.drawRect(box)
        if not self.editable:
            return
        painter.setBrush(Qt.GlobalColor.white)
        painter.setPen(QPen(color, 1.5))
        for corner in CORNERS:
            handle = QRectF(0, 0, HANDLE, HANDLE)
            handle.moveCenter(_corner(box, corner))
            painter.drawRect(handle)


class ResultView(_View):
    """Como o vídeo vai ficar."""

    pressed = Signal()
    split_moved = Signal(int)  # milésimos da altura para a parte de cima
    released = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(90, 100)
        self.setAccessibleName("Resultado")
        self.layout_shown = Layout()
        self.exact: QPixmap | None = None  # pausado: o quadro como sai na exportação
        self._dragging = False

    @property
    def canvas_rect(self) -> QRectF:
        return fitted(self.canvas, QRectF(self.rect()).adjusted(1, 1, -1, -1))

    @property
    def grip(self) -> QRectF:
        """A alça entre as duas partes."""
        area, stack = self.canvas_rect, self.layout_shown.stack
        if stack is None:
            return QRectF()
        top, _bottom = stack.heights(self.canvas[1])
        grip = QRectF(0, 0, GRIP.width(), GRIP.height())
        grip.moveCenter(QPointF(area.center().x(), area.y() + area.height() * top / self.canvas[1]))
        return grip

    def _on_grip(self, position: QPointF) -> bool:
        return self.editable and self.grip.adjusted(-8, -6, 8, 6).contains(position)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() is Qt.MouseButton.LeftButton and self._on_grip(event.position()):
            self._dragging = True
            self.pressed.emit()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._dragging:
            area = self.canvas_rect
            self.split_moved.emit(round((event.position().y() - area.y()) * 1000 / area.height()))
            return
        over = self._on_grip(event.position())
        self.setCursor(Qt.CursorShape.SizeVerCursor if over else Qt.CursorShape.ArrowCursor)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() is Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            self.released.emit()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        area, stack = self.canvas_rect, self.layout_shown.stack
        painter.fillRect(area, Qt.GlobalColor.black)
        if self.exact is not None:
            painter.drawPixmap(area, self.exact, QRectF(self.exact.rect()))
        elif self.image is not None:
            self._draw_parts(painter, area)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if stack is None:
            painter.setPen(QPen(BOTTOM_COLOR, 2))
            painter.drawRect(area)
            return
        for part, color in zip(self._parts(area), (TOP_COLOR, BOTTOM_COLOR), strict=True):
            painter.setPen(QPen(color, 2))
            painter.drawRect(part)
        if self.editable:
            self._draw_grip(painter)

    def _parts(self, area: QRectF) -> tuple[QRectF, QRectF]:
        top, _bottom = split_heights(self.layout_shown.stack.split, self.canvas[1])
        middle = area.height() * top / self.canvas[1]
        return (
            QRectF(area.x(), area.y(), area.width(), middle),
            QRectF(area.x(), area.y() + middle, area.width(), area.height() - middle),
        )

    def _draw_parts(self, painter: QPainter, area: QRectF) -> None:
        shown, (wide, tall) = self.layout_shown, self.source
        if shown.stack is None:
            fit = min(self.canvas[0] / wide, self.canvas[1] / tall)
            scale = fit * shown.zoom / 100 * area.width() / self.canvas[0]
            center = QPointF(shown.focus_x / 1000, shown.focus_y / 1000)
            if shown.blur_background:
                painter.drawImage(area, _blurred(self.image, self.canvas, center))
            self._draw(painter, area, scale, center)
            return
        crops = (shown.stack.top, shown.stack.bottom)
        for part, crop in zip(self._parts(area), crops, strict=True):
            scale = max(
                part.width() * SCALE / (crop.width * wide),
                part.height() * SCALE / (crop.height * tall),
            )
            x, y = crop.center
            self._draw(painter, part, scale, QPointF(x / SCALE, y / SCALE))

    def _draw(self, painter: QPainter, part: QRectF, scale: float, center: QPointF) -> None:
        """A gravação inteira ampliada, aparecendo só dentro de ``part``."""
        width, height = self.source[0] * scale, self.source[1] * scale
        target = QRectF(
            part.center().x() - width * center.x(),
            part.center().y() - height * center.y(),
            width,
            height,
        )
        painter.save()
        painter.setClipRect(part)
        painter.drawImage(target, self.image)
        painter.restore()

    def _draw_grip(self, painter: QPainter) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        grip = self.grip
        painter.setPen(QPen(QColor(0, 0, 0, 180), 1.5))
        painter.setBrush(Qt.GlobalColor.white)
        painter.drawRoundedRect(grip, grip.height() / 2, grip.height() / 2)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#6b6f78"))
        for column in range(4):
            for row in (-1, 1):
                dot = QPointF(grip.center().x() + (column - 1.5) * 6, grip.center().y() + row * 3)
                painter.drawEllipse(dot, 1.4, 1.4)


def _blurred(image: QImage, canvas: Size, center: QPointF) -> QImage:
    """Parecido com o fundo da exportação e leve para cada quadro: encolher bem e ampliar."""
    shown = fitted(canvas, QRectF(image.rect()))
    shown.moveCenter(QPointF(image.width() * center.x(), image.height() * center.y()))
    shown.moveLeft(min(max(shown.left(), 0), image.width() - shown.width()))
    shown.moveTop(min(max(shown.top(), 0), image.height() - shown.height()))
    smooth = Qt.TransformationMode.SmoothTransformation
    tiny = image.copy(shown.toRect()).scaled(BLUR, Qt.AspectRatioMode.KeepAspectRatio, smooth)
    return tiny.scaled(tiny.size() * 16, Qt.AspectRatioMode.IgnoreAspectRatio, smooth)


def _corner(box: QRectF, corner: tuple[int, int]) -> QPointF:
    return QPointF(
        box.right() if corner[0] > 0 else box.left(),
        box.bottom() if corner[1] > 0 else box.top(),
    )


def _color(name: str) -> QColor:
    return TOP_COLOR if name == TOP else BOTTOM_COLOR


def _cursor(found: tuple[str, tuple[int, int] | None] | None) -> Qt.CursorShape:
    if found is None:
        return Qt.CursorShape.ArrowCursor
    if found[1] is None:
        return Qt.CursorShape.SizeAllCursor
    same = found[1][0] == found[1][1]
    return Qt.CursorShape.SizeFDiagCursor if same else Qt.CursorShape.SizeBDiagCursor
