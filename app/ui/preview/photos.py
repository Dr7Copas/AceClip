"""A foto do quadro atual enquanto o trecho preparado não fica pronto, ou com "Efeitos ao tocar"
desligado: o player só abre vídeo. Aparece encaixada na tela do projeto, sem efeitos."""

import logging
from collections import OrderedDict
from pathlib import Path

from PySide6.QtCore import QObject, QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QImage, QImageReader, QPainter

from app.application.use_cases.effect_preview import preview_size
from app.application.use_cases.preview import preview_at
from app.domain.project import AceClipProject
from app.ui.tasks import TaskRunner

KEPT = 12
MAX_MEGABYTES = 1024  # o Qt recusa por padrão acima de 256 MB (uma foto de 64 megapixels)

_logger = logging.getLogger(__name__)


def fitted_photo(path: Path, canvas: tuple[int, int]) -> QImage | None:
    """A foto em pé, no meio de uma tela preta (roda fora da interface)."""
    reader = QImageReader(str(path))
    reader.setDecideFormatFromContent(True)
    reader.setAutoTransform(True)
    reader.setAllocationLimit(MAX_MEGABYTES)
    size = reader.size()
    if size.isValid():  # o JPG já é lido pequeno; de lado, a caixa também gira
        turned = reader.transformation().value & 4
        box = QSize(*(reversed(canvas) if turned else canvas))
        if size.width() > box.width() or size.height() > box.height():
            size.scale(box, Qt.AspectRatioMode.KeepAspectRatio)
            reader.setScaledSize(size.expandedTo(QSize(1, 1)))
    photo = reader.read()
    if photo.isNull():
        _logger.warning("Foto não abriu no preview: %s", reader.errorString())
        return None
    result = QImage(*canvas, QImage.Format.Format_RGB32)
    result.fill(Qt.GlobalColor.black)
    size = photo.size().scaled(result.size(), Qt.AspectRatioMode.KeepAspectRatio)
    corner = QPoint((canvas[0] - size.width()) // 2, (canvas[1] - size.height()) // 2)
    painter = QPainter(result)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    painter.drawImage(QRect(corner, size), photo)
    painter.end()
    return result


class PhotoPictures(QObject):
    changed = Signal(object)  # QImage da foto na tela, ou None
    failed = Signal()  # a foto na tela não abriu

    def __init__(self, runner: TaskRunner, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._runner = runner
        self._kept: OrderedDict[tuple, QImage | None] = OrderedDict()
        self._loading: set[tuple] = set()
        self._wanted: tuple | None = None

    def update(self, project: AceClipProject | None, frame: int, _playing: bool) -> None:
        key = None
        if project is not None and project.timeline.has_clips:
            source = preview_at(project, min(frame, project.timeline.duration - 1))
            if source is not None and source.is_photo:
                key = (source.media.path, preview_size(project.resolution))
        if key == self._wanted:
            return
        self._wanted = key
        if project is None:
            self._kept.clear()
        if key in self._kept:
            self._show(self._kept[key])
        else:
            self.changed.emit(None)
        if key is not None and key not in self._kept and key not in self._loading:
            self._load(key)

    def _show(self, image: QImage | None) -> None:
        self.changed.emit(image)
        if image is None:
            self.failed.emit()

    def _load(self, key: tuple) -> None:
        self._loading.add(key)

        def done(image: QImage | None) -> None:
            self._loading.discard(key)
            self._kept[key] = image
            while len(self._kept) > KEPT:
                self._kept.popitem(last=False)
            if key == self._wanted:
                self._show(image)

        def failed(_message: str) -> None:
            self._loading.discard(key)

        self._runner.run_with_context(
            "Foto do preview", lambda _c: fitted_photo(*key), done, failed
        )
