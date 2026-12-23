"""Adaptador do ``QMediaPlayer``: o controlador só conhece estes poucos métodos.

Posição e faixa pedidas antes de o arquivo terminar de abrir são guardadas e aplicadas
quando ele fica pronto.
"""

from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from PySide6.QtCore import QObject, QUrl
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoFrame
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import QWidget

_READY = (
    QMediaPlayer.MediaStatus.LoadedMedia,
    QMediaPlayer.MediaStatus.BufferingMedia,
    QMediaPlayer.MediaStatus.BufferedMedia,
    QMediaPlayer.MediaStatus.EndOfMedia,
)


PictureHandler = Callable[[QVideoFrame], None]


class PreviewPlayer(Protocol):
    def video_widget(self) -> QWidget: ...

    def load(self, path: Path) -> None: ...

    def seek(self, milliseconds: int) -> None: ...

    def set_audio_track(self, track: int | None) -> None: ...

    def set_volume(self, level: float) -> None: ...

    def set_rate(self, rate: float) -> None: ...

    def play(self) -> None: ...

    def pause(self) -> None: ...

    def position(self) -> int: ...

    def is_ready(self) -> bool: ...

    def unload(self) -> None: ...

    def set_error_handler(self, handler: Callable[[str], None]) -> None: ...

    def set_picture_handler(self, handler: PictureHandler | None) -> None: ...


class QtPreviewPlayer(QObject):
    def __init__(self, parent: QObject | None = None, *, video: bool = True) -> None:
        """``video=False``: só som (segundo player, áudio extra)."""
        super().__init__(parent)
        self._widget = QVideoWidget() if video else None
        self._audio = QAudioOutput(self)
        self._player = QMediaPlayer(self)
        if self._widget is not None:
            self._player.setVideoOutput(self._widget)
        self._player.setAudioOutput(self._audio)
        self._player.mediaStatusChanged.connect(self._on_status)
        self._player.errorOccurred.connect(self._on_error)
        self._error_handler: Callable[[str], None] = lambda _detail: None
        self._picture_handler: PictureHandler | None = None
        self._pending_seek: int | None = None
        self._track: int | None = None

    def video_widget(self) -> QWidget:
        if self._widget is None:
            raise RuntimeError("player só de som")
        return self._widget

    def load(self, path: Path) -> None:
        self._pending_seek = None
        self._player.setSource(QUrl.fromLocalFile(str(path)))

    def seek(self, milliseconds: int) -> None:
        if self.is_ready():
            self._player.setPosition(milliseconds)
        else:
            self._pending_seek = milliseconds

    def set_audio_track(self, track: int | None) -> None:
        self._track = track
        self._apply_track()

    def set_volume(self, level: float) -> None:
        self._audio.setVolume(max(0.0, min(level, 1.0)))  # o player não passa de 100%

    def set_rate(self, rate: float) -> None:
        # Mantém o tom da voz, como a exportação (atempo), quando o backend permite.
        if (
            self._player.pitchCompensationAvailability()
            != QMediaPlayer.PitchCompensationAvailability.Unavailable
        ):
            self._player.setPitchCompensation(True)
        self._player.setPlaybackRate(rate)

    def play(self) -> None:
        self._player.play()

    def pause(self) -> None:
        self._player.pause()

    def position(self) -> int:
        return self._player.position()

    def is_ready(self) -> bool:
        return self._player.mediaStatus() in _READY

    def unload(self) -> None:
        self._pending_seek = None
        self._player.stop()
        self._player.setSource(QUrl())  # solta o arquivo

    def set_error_handler(self, handler: Callable[[str], None]) -> None:
        self._error_handler = handler

    def set_picture_handler(self, handler: PictureHandler | None) -> None:
        """Quem também quer os quadros (a tela de enquadramento). Recebe na hora o que já está
        na tela, porque parado não chega outro."""
        if self._widget is None:
            return
        sink = self._widget.videoSink()
        if self._picture_handler is None and handler is not None:
            sink.videoFrameChanged.connect(self._on_picture)
        elif self._picture_handler is not None and handler is None:
            sink.videoFrameChanged.disconnect(self._on_picture)
        self._picture_handler = handler
        if handler is not None:
            self._on_picture(sink.videoFrame())

    def _on_picture(self, frame: QVideoFrame) -> None:
        if self._picture_handler is not None and frame.isValid():
            self._picture_handler(frame)

    def source(self) -> str:
        return self._player.source().toString()

    def _on_error(self, error: QMediaPlayer.Error, detail: str) -> None:
        if error != QMediaPlayer.Error.NoError:
            self._error_handler(detail or error.name)

    def _on_status(self, status: QMediaPlayer.MediaStatus) -> None:
        if status not in _READY:
            return
        self._apply_track()
        if self._pending_seek is not None:
            position, self._pending_seek = self._pending_seek, None
            self._player.setPosition(position)

    def _apply_track(self) -> None:
        self._audio.setMuted(self._track is None)
        if self._track is not None and self._track < len(self._player.audioTracks()):
            self._player.setActiveAudioTrack(self._track)
