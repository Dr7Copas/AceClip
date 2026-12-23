"""Os quadros do player como imagens, sem travar a interface.

Converter um quadro 1080p leva cerca de 10 ms: numa thread à parte, um de cada vez. Quadros que
chegam durante uma conversão são pulados, menos o último (parado, ele é o que fica na tela).
"""

from PySide6.QtCore import QObject, QRunnable, QSize, Qt, QThreadPool, Signal
from PySide6.QtGui import QImage
from PySide6.QtMultimedia import QVideoFrame

LARGEST = QSize(1280, 1280)


def shrunk(image: QImage) -> QImage:
    if image.width() <= LARGEST.width() and image.height() <= LARGEST.height():
        return image
    return image.scaled(
        LARGEST, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
    )


class _Signals(QObject):
    done = Signal(int, QImage)


class _Convert(QRunnable):
    def __init__(self, turn: int, frame: QVideoFrame, signals: _Signals) -> None:
        super().__init__()
        self._turn, self._frame, self._signals = turn, frame, signals

    def run(self) -> None:
        self._signals.done.emit(self._turn, shrunk(self._frame.toImage()))


class PictureFeed(QObject):
    picture = Signal(QImage)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._signals = _Signals(self)
        self._signals.done.connect(self._on_done, Qt.ConnectionType.QueuedConnection)
        self._busy = False
        self._latest: QVideoFrame | None = None
        self._turn = 0

    def push(self, frame: QVideoFrame) -> None:
        if not frame.isValid():
            return
        if self._busy:
            self._latest = frame
            return
        self._busy = True
        self._pool.start(_Convert(self._turn, frame, self._signals))

    def forget(self) -> None:
        """O que ainda está sendo convertido é de outro vídeo: não vale mais."""
        self._turn += 1
        self._latest = None

    def _on_done(self, turn: int, image: QImage) -> None:
        self._busy = False
        if turn == self._turn and not image.isNull():
            self.picture.emit(image)
        latest, self._latest = self._latest, None
        if latest is not None:
            self.push(latest)
