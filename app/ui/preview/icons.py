"""Ícones de tocar e pausar, desenhados na hora (nítidos em qualquer escala de tela)."""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap, QPolygonF

from app.ui.style import BACKGROUND

_SIZE = 64


def play_icon(playing: bool) -> QIcon:
    """Triângulo parado; duas barras tocando. Escuro, para o fundo dourado do botão."""
    pixmap = QPixmap(_SIZE, _SIZE)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(BACKGROUND))
    if playing:
        painter.drawRect(QRectF(12, 6, 14, 52))
        painter.drawRect(QRectF(38, 6, 14, 52))
    else:
        painter.drawPolygon(QPolygonF([QPointF(12, 4), QPointF(58, 32), QPointF(12, 60)]))
    painter.end()
    return QIcon(pixmap)
