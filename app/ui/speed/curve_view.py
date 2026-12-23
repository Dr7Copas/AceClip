"""Desenho da curva de velocidade, com os pontos arrastáveis. Só mostra e devolve pontos."""

import math
from dataclasses import replace
from fractions import Fraction

from PySide6.QtCore import QPoint, QPointF, QRect, Qt, Signal
from PySide6.QtGui import QColor, QKeyEvent, QMouseEvent, QPainter, QPaintEvent, QPen, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QWidget

from app.application.use_cases.speed_ramp import (
    MIN_GAP,
    Curve,
    CurvePoint,
    percent_at,
)
from app.domain.timeline.speed import MAX_POINTS, PERCENT_RANGE
from app.ui.style import ACCENT, ACCENT_HOVER, BORDER, MUTED, PANEL, TEXT

RADIUS = 6
GRAB = 12  # pixels em volta do ponto que ainda o pegam
_LINES = (25, 50, 100, 200, 400)


class CurveView(QWidget):
    changed = Signal()
    selected = Signal(int)  # posição do ponto escolhido; -1: nenhum

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.curve: Curve = ()
        self.current = -1
        self.cursor_place: Fraction | None = None  # onde está o cursor da timeline
        self._dragging = False
        self.setMinimumSize(420, 200)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Curva de velocidade")

    def set_curve(self, curve: Curve, current: int = -1) -> None:
        self.curve = curve
        self.select(current if current < len(curve) else -1)
        self.changed.emit()

    def select(self, index: int) -> None:
        self.current = index
        self.selected.emit(index)
        self.update()

    def change_point(self, index: int, place: Fraction, percent: int) -> None:
        """Move um ponto sem passar dos vizinhos."""
        low = self.curve[index - 1].place + MIN_GAP if index else Fraction(0)
        last = index == len(self.curve) - 1
        high = Fraction(1) if last else self.curve[index + 1].place - MIN_GAP
        moved = replace(
            self.curve[index],
            place=max(low, min(high, place)),
            percent=max(PERCENT_RANGE[0], min(PERCENT_RANGE[1], percent)),
        )
        if moved != self.curve[index]:
            self.curve = (*self.curve[:index], moved, *self.curve[index + 1 :])
            self.changed.emit()
            self.update()

    def add_point(self, place: Fraction, percent: int | None = None) -> bool:
        """Falso se já há pontos demais ou um deles está colado ali."""
        near = any(abs(p.place - place) < MIN_GAP for p in self.curve)
        if near or len(self.curve) >= MAX_POINTS or not 0 <= place <= 1:
            return False
        if percent is None:
            percent = percent_at(self.curve, place)
        point = CurvePoint(place, percent)
        curve = tuple(sorted((*self.curve, point), key=lambda p: p.place))
        self.set_curve(curve, curve.index(point))
        return True

    def remove_current(self) -> bool:
        """Uma rampa precisa de pelo menos dois pontos."""
        if self.current < 0 or len(self.curve) <= 2:
            return False
        self.set_curve(self.curve[: self.current] + self.curve[self.current + 1 :])
        return True

    # --- medidas ---
    def _area(self) -> QRect:
        return self.rect().adjusted(48, 12, -14, -14)

    def position(self, place: Fraction | float, percent: float) -> QPointF:
        """Escala logarítmica: metade e dobro da velocidade ficam à mesma distância de 1x."""
        area = self._area()
        low, high = (math.log2(v) for v in PERCENT_RANGE)
        height = (math.log2(percent) - low) / (high - low)
        return QPointF(area.left() + float(place) * area.width(), area.bottom() -
                       height * area.height())  # fmt: skip

    def _values(self, point: QPoint) -> tuple[Fraction, int]:
        area = self._area()
        low, high = (math.log2(v) for v in PERCENT_RANGE)
        place = Fraction(point.x() - area.left(), max(1, area.width()))
        height = (area.bottom() - point.y()) / max(1, area.height())
        percent = 2 ** (low + max(0.0, min(1.0, height)) * (high - low))
        return max(Fraction(0), min(Fraction(1), place)), round(percent / 5) * 5

    def _at(self, point: QPoint) -> int:
        found = [
            ((self.position(p.place, p.percent) - QPointF(point)).manhattanLength(), n)
            for n, p in enumerate(self.curve)
        ]
        distance, index = min(found, default=(GRAB + 1, -1))
        return index if distance <= GRAB else -1

    # --- mouse e teclado ---
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() is Qt.MouseButton.LeftButton:
            self.select(self._at(event.position().toPoint()))
            self._dragging = self.current >= 0

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._dragging and self.current >= 0:
            self.change_point(self.current, *self._values(event.position().toPoint()))

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._dragging = False

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        point = event.position().toPoint()
        if self._at(point) < 0:
            self.add_point(*self._values(point))

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and self.remove_current():
            return
        super().keyPressEvent(event)

    # --- desenho ---
    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor(PANEL))
        area = self._area()
        for percent in _LINES:
            y = round(self.position(0, percent).y())
            normal = percent == 100
            painter.setPen(QPen(QColor(MUTED if normal else BORDER), 1))
            painter.drawLine(area.left(), y, area.right(), y)
            painter.setPen(QColor(MUTED))
            label = QRect(0, y - 9, area.left() - 8, 18)
            text = f"{percent / 100:g}x".replace(".", ",")
            painter.drawText(
                label, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, text
            )
        if self.cursor_place is not None:
            x = self.position(self.cursor_place, 100).x()
            painter.setPen(QPen(QColor(TEXT), 1, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(x, area.top()), QPointF(x, area.bottom()))
        steps = max(2, area.width() // 3)
        line = [
            self.position(n / steps, percent_at(self.curve, Fraction(n, steps)))
            for n in range(steps + 1)
        ]
        painter.setPen(QPen(QColor(ACCENT), 2))
        painter.drawPolyline(QPolygonF(line))
        for index, point in enumerate(self.curve):
            chosen = index == self.current
            painter.setPen(QPen(QColor(TEXT if chosen else PANEL), 2))
            painter.setBrush(QColor(ACCENT_HOVER if chosen else ACCENT))
            painter.drawEllipse(self.position(point.place, point.percent), RADIUS, RADIUS)
        painter.end()
