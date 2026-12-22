"""Gera ``resources/icons/aceclip.ico`` (desenho próprio do AceClip, nas cores da interface).

Uso: ``.venv\\Scripts\\python.exe scripts\\make_icon.py``. O ICO guarda um PNG por tamanho.
"""

import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPainterPath

SIZES = (16, 24, 32, 48, 64, 128, 256)
BACKGROUND, RAISED, ACCENT = "#141518", "#2a2d33", "#f2a81d"
TARGET = Path(__file__).resolve().parents[1] / "resources" / "icons" / "aceclip.ico"


def draw(size: int) -> bytes:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    s = size / 256
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(BACKGROUND))
    p.drawRoundedRect(QRectF(8 * s, 8 * s, 240 * s, 240 * s), 52 * s, 52 * s)
    p.setBrush(QColor(RAISED))
    p.drawRoundedRect(QRectF(30 * s, 30 * s, 196 * s, 196 * s), 36 * s, 36 * s)
    p.setBrush(QColor(ACCENT))
    p.drawRoundedRect(QRectF(62 * s, 70 * s, 26 * s, 116 * s), 8 * s, 8 * s)  # o corte
    play = QPainterPath(QPointF(108 * s, 70 * s))
    play.lineTo(196 * s, 128 * s)
    play.lineTo(108 * s, 186 * s)
    play.closeSubpath()
    p.drawPath(play)
    p.end()
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(data)


def ico(pngs: list[tuple[int, bytes]]) -> bytes:
    header = struct.pack("<HHH", 0, 1, len(pngs))
    offset = 6 + 16 * len(pngs)
    entries, blobs = b"", b""
    for size, png in pngs:
        side = 0 if size >= 256 else size  # 0 quer dizer 256
        entries += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(png), offset)
        blobs += png
        offset += len(png)
    return header + entries + blobs


def main() -> int:
    _app = QGuiApplication(sys.argv[:1])
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_bytes(ico([(size, draw(size)) for size in SIZES]))
    print(f"Ícone gravado: {TARGET}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
