"""Dois players de vídeo, um tocando e outro de reserva com o próximo trecho já aberto.

Abrir um arquivo e buscar a posição leva ~140 ms (medido em 1080p, sintético e gravações
reais): numa montagem com corte a cada meio segundo, o preview engasgava em cada corte.
Enquanto um player toca, o outro abre o próximo trecho e fica parado no quadro certo; no
corte eles trocam de lugar (~20–30 ms até o quadro seguinte). Se a reserva não estiver
pronta, o controlador abre o arquivo no player ativo, como antes.

Para o controlador, a dupla é um ``PreviewPlayer`` comum (vale o ativo) com ``preload`` e
``take`` a mais.
"""

import logging
from collections.abc import Callable
from pathlib import Path

from PySide6.QtWidgets import QStackedLayout, QWidget

from app.ui.preview.player import PictureHandler, PreviewPlayer

TAKE_TOLERANCE_MS = 50  # a reserva serve se estiver parada até aqui do alvo

_logger = logging.getLogger(__name__)


class VideoLane:
    def __init__(self, first: PreviewPlayer, second: PreviewPlayer) -> None:
        self._active = first
        self._standby = second
        self._players = (first, second)
        self._widget: QWidget | None = None
        self._preloaded: tuple[Path, int] | None = None  # (arquivo, ms) parado na reserva
        self._active_path: Path | None = None  # arquivo aberto em cada player
        self._standby_path: Path | None = None
        self._error_handler: Callable[[str], None] = lambda _detail: None
        self._picture_handler: PictureHandler | None = None
        for player in self._players:
            player.set_error_handler(lambda detail, p=player: self._on_error(p, detail))

    # --- a reserva ---
    def preload(self, path: Path, milliseconds: int, track: int | None, rate: float) -> None:
        """Abre ``path`` na reserva, parado em ``milliseconds`` e sem som."""
        if self._preloaded == (path, milliseconds):
            return
        standby = self._standby
        if self._standby_path != path:
            standby.load(path)
            self._standby_path = path
        standby.set_volume(0.0)
        standby.set_audio_track(track)
        standby.set_rate(rate)
        standby.seek(milliseconds)
        standby.pause()
        self._preloaded = (path, milliseconds)

    def take(self, path: Path, milliseconds: int) -> bool:
        """Passa a mostrar a reserva, se ela já estiver pronta em ``path`` perto de
        ``milliseconds``. Quem chama ajusta faixa, velocidade e volume e dá play."""
        ready = (
            self._preloaded is not None
            and self._preloaded[0] == path
            and abs(self._preloaded[1] - milliseconds) <= TAKE_TOLERANCE_MS
            and self._standby.is_ready()
        )
        if not ready:
            return False
        old = self._active
        self._active, self._standby = self._standby, old
        self._active_path, self._standby_path = path, self._active_path
        self._preloaded = None
        self._active.play()
        self._raise(self._active)
        old.pause()
        if self._picture_handler is not None:
            old.set_picture_handler(None)
            self._active.set_picture_handler(self._picture_handler)
        return True

    def drop_preload(self) -> None:
        """A reserva não vale mais (pausa, cursor movido): fica aberta, mas não é usada."""
        self._preloaded = None

    @property
    def preloaded(self) -> tuple[Path, int] | None:
        return self._preloaded

    # --- PreviewPlayer: vale o player ativo ---
    def video_widget(self) -> QWidget:
        if self._widget is None:
            self._widget = QWidget()
            layout = QStackedLayout(self._widget)
            layout.setStackingMode(QStackedLayout.StackingMode.StackAll)
            for player in self._players:
                layout.addWidget(player.video_widget())
            self._raise(self._active)
        return self._widget

    def load(self, path: Path) -> None:
        self._active_path = path
        self._active.load(path)

    def seek(self, milliseconds: int) -> None:
        self._active.seek(milliseconds)

    def set_audio_track(self, track: int | None) -> None:
        self._active.set_audio_track(track)

    def set_volume(self, level: float) -> None:
        self._active.set_volume(level)

    def set_rate(self, rate: float) -> None:
        self._active.set_rate(rate)

    def play(self) -> None:
        self._active.play()

    def pause(self) -> None:
        self._active.pause()

    def position(self) -> int:
        return self._active.position()

    def is_ready(self) -> bool:
        return self._active.is_ready()

    def unload(self) -> None:
        for player in self._players:
            player.unload()
        self._preloaded = None
        self._standby_path = None
        self._active_path = None

    def set_error_handler(self, handler: Callable[[str], None]) -> None:
        self._error_handler = handler

    def set_picture_handler(self, handler: PictureHandler | None) -> None:
        self._picture_handler = handler
        self._active.set_picture_handler(handler)

    # --- interno ---
    def _raise(self, player: PreviewPlayer) -> None:
        if self._widget is not None:
            self._widget.layout().setCurrentWidget(player.video_widget())

    def _on_error(self, player: PreviewPlayer, detail: str) -> None:
        if player is self._active:
            self._error_handler(detail)
            return
        # a reserva falhou: o trecho atual segue; o próximo será aberto no ativo (e aí, se
        # falhar de novo, o aviso aparece para o arquivo certo)
        _logger.warning("A reserva do preview não abriu %s: %s", self._standby_path, detail)
        self._preloaded = None
        self._standby_path = None
