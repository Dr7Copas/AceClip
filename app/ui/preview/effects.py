"""Efeitos com o vídeo tocando.

O player do vídeo original continua mandando no som e no tempo. Por cima dele entra um segundo
par de players, sem som, com trechos curtos já prontos com os efeitos (feitos em background por
``EffectPreparer``). Se um trecho não está pronto, aparece o original, como antes: tocar nunca
espera.

O trecho acompanha a posição real do player do vídeo, não só o relógio: o que importa é a boca
bater com a voz. Entrar no meio de um trecho, ou corrigir um atraso, é sempre abrir a reserva um
pouco à frente e trocar quando a hora chegar, sem buraco na imagem.
"""

import logging
from collections import deque
from collections.abc import Callable
from fractions import Fraction
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QStackedLayout, QWidget

from app.application.use_cases import build_still_plan
from app.domain.project import AceClipProject
from app.domain.timing import frames_to_seconds
from app.ui.preview.effect_preparer import EffectPreparer
from app.ui.preview.video_lane import TAKE_TOLERANCE_MS, VideoLane

LEAD_MS = 300  # abrir e buscar leva ~140 ms
MAX_LEAD_MS = 1200
MISSED_MS = 250
SWAP_MS = 20  # a troca acontece até um tique (30 ms) depois do começo do trecho
HOLD_SECONDS = 0.25  # o último quadro de um trecho segura a imagem até o seguinte entrar
PRELOAD_AHEAD_SECONDS = 3
DRIFT_LIMIT_MS = 70
DRIFT_SAMPLES = 9

_logger = logging.getLogger(__name__)


class PreviewStack(QWidget):
    """O vídeo original e os trechos com efeitos, um por cima do outro (os dois visíveis: a
    troca não pisca)."""

    def __init__(self, original: QWidget, effects: QWidget) -> None:
        super().__init__()
        self._original, self._effects = original, effects
        self._layout = QStackedLayout(self)
        self._layout.setStackingMode(QStackedLayout.StackingMode.StackAll)
        self._layout.addWidget(effects)
        self._layout.addWidget(original)
        self.show_effects(False)

    def show_effects(self, shown: bool) -> None:
        self._layout.setCurrentWidget(self._effects if shown else self._original)

    @property
    def showing_effects(self) -> bool:
        return self._layout.currentWidget() is self._effects


class EffectPlayback(QObject):
    showing_changed = Signal(bool)  # a imagem na tela é a dos efeitos

    def __init__(
        self,
        lane: VideoLane,
        preparer: EffectPreparer,
        clock_offset_ms: Callable[[], float] = lambda: 0.0,
        parent: QObject | None = None,
    ) -> None:
        """``clock_offset_ms``: quanto a imagem original está à frente do começo do quadro
        atual, em tempo de tela."""
        super().__init__(parent)
        self._lane = lane
        self.preparer = preparer
        self._offset = clock_offset_ms
        self._active: tuple[Path, int] | None = None  # (arquivo, quadro em que começa)
        self._aimed: tuple[Path, int, float] | None = None  # reserva: idem e o instante, em ms
        self._active_end = 0
        self._exact = True  # parado, o quadro atual tem imagem exata a caminho
        self._running = False
        self._rested: int | None = None  # quadro em que parou
        self._lead = LEAD_MS
        self._drift: deque[float] = deque(maxlen=DRIFT_SAMPLES)
        self._state: tuple[AceClipProject | None, int, bool] = (None, 0, False)
        self.enabled = True
        self.showing = False
        lane.set_error_handler(self._on_error)
        preparer.ready.connect(self._on_ready)

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        self.preparer.set_enabled(enabled)
        self.update(*self._state)

    def update(self, project: AceClipProject | None, frame: int, playing: bool) -> None:
        self._state = (project, frame, playing)
        if project is None:
            self._release()
            return
        # no fim (cursor depois do último quadro) vale o último, como no player
        frame = min(frame, max(0, project.timeline.duration - 1))
        self.preparer.update(project, frame, playing)
        if not self.enabled:
            self._hide()
        elif playing:
            self._follow(project, frame)
        else:
            self._rest(project, frame)

    # --- tocando ---
    def _follow(self, project: AceClipProject, frame: int) -> None:
        self._rested = None
        index = self.preparer.index_at(frame)
        path = self.preparer.path(index)
        if path is None:
            self._hide()
            self._aim_next(project, frame)
            return
        start = self.preparer.chunks[index].start
        now = self._milliseconds(project, frame - start) + self._offset()
        key = (path, start)
        if self._active == key:
            self._keep_going(project, frame, key, now)
            return
        far = self._aimed is not None and self._aimed[2] > now + 2 * self._lead  # pulo para trás
        if self._aimed is None or self._aimed[:2] != key or far:
            # começo do trecho sem reserva, ou entrada pelo meio
            self._aim(key, now + self._lead)
        elif now >= self._aimed[2] - TAKE_TOLERANCE_MS / 2 and self._take(key, now):
            return
        elif now > self._aimed[2] + TAKE_TOLERANCE_MS:
            self._aim_later(key, now)
        if not self._holding(project, frame):
            self._hide()

    def _holding(self, project: AceClipProject, frame: int) -> bool:
        late = frame - self._active_end
        return self.showing and 0 <= late <= HOLD_SECONDS * project.frame_rate.as_float()

    def _keep_going(self, project, frame: int, key: tuple[Path, int], now: float) -> None:
        if not self._running:
            self._lane.play()
            self._running = True
        self._show(True)
        if self._aimed is not None and self._aimed[:2] == key:  # corrigindo um atraso
            if now >= self._aimed[2] - TAKE_TOLERANCE_MS / 2 and self._take(key, now):
                return
            if now > self._aimed[2] + TAKE_TOLERANCE_MS:
                self._aim_later(key, now)
            return
        if self._lane.is_ready():
            self._drift.append(self._lane.position() - now)
        if len(self._drift) == DRIFT_SAMPLES:
            median = sorted(self._drift)[DRIFT_SAMPLES // 2]
            chunk = self.preparer.chunks[self.preparer.index_at(frame)]
            left = self._milliseconds(project, chunk.end - frame)
            if abs(median) > DRIFT_LIMIT_MS and left > 2 * self._lead:
                self._aim(key, now + self._lead)
                return
        self._aim_next(project, frame)

    def _take(self, key: tuple[Path, int], now: float) -> bool:
        aimed = self._aimed[2]
        if abs(aimed - now) > TAKE_TOLERANCE_MS or not self._lane.take(key[0], int(now)):
            return False
        self._lane.play()
        self._active, self._aimed, self._running = key, None, True
        self._lead = LEAD_MS
        self._active_end = next(c.end for c in self.preparer.chunks if c.start == key[1])
        self._drift.clear()
        self._show(True)
        return True

    def _aim(self, key: tuple[Path, int], milliseconds: float) -> None:
        """Deixa a reserva parada em ``milliseconds`` do trecho."""
        if not key[0].is_file():  # cache limpo com o app aberto
            self.preparer.forget(key[0])
            return
        self._aimed = (*key, milliseconds)
        self._drift.clear()
        self._lane.preload(key[0], int(milliseconds), None, 1.0)

    def _aim_later(self, key: tuple[Path, int], now: float) -> None:
        if now - self._aimed[2] < MISSED_MS:  # não abriu a tempo (mais que isso foi um pulo)
            self._lead = min(MAX_LEAD_MS, self._lead * 2)
        self._aim(key, now + self._lead)

    def _aim_next(self, project: AceClipProject, frame: int) -> None:
        index = self.preparer.next_index(frame)
        if index is None:
            return
        start = self.preparer.chunks[index].start
        if start - frame > PRELOAD_AHEAD_SECONDS * project.frame_rate.as_float():
            return
        path = self.preparer.path(index)
        if path is not None and (self._aimed is None or self._aimed[:2] != (path, start)):
            self._aim((path, start), SWAP_MS)

    # --- parado ---
    def _rest(self, project: AceClipProject, frame: int) -> None:
        if self._running:
            self._lane.pause()
            self._running = False
        index = self.preparer.index_at(frame)
        path = self.preparer.path(index)
        if self._active is not None and self._rested != frame:
            # num respiro entre efeitos não vem quadro exato: o original é mais nítido
            self._exact = build_still_plan(project, frame) is not None
        key = None if path is None else (path, self.preparer.chunks[index].start)
        if key is not None and self._rested == frame and self.showing and self._active == key:
            return
        self._rested = frame
        self._drift.clear()
        self._aimed = None
        self._lane.drop_preload()
        if key is None:
            self._hide()
            return
        target = self._milliseconds(project, frame - key[1])
        if self._active == key and self.showing and self._exact:
            self._lane.seek(int(target))
        else:
            self._hide()
            self._aim(key, target)  # ao dar play, os efeitos já entram no primeiro quadro

    # --- comum ---
    @staticmethod
    def _milliseconds(project: AceClipProject, frames: int) -> float:
        return float(frames_to_seconds(frames, project.frame_rate) * Fraction(1000))

    def _show(self, shown: bool) -> None:
        if shown != self.showing:
            self.showing = shown
            self.showing_changed.emit(shown)

    def _hide(self) -> None:
        self._show(False)
        if self._running:
            self._lane.pause()
        self._running = False
        self._active = None
        if not self.enabled:
            self._aimed = None
            self._lane.drop_preload()

    def _release(self) -> None:
        """Projeto fechado: solta os arquivos."""
        self.preparer.clear()
        if self._active is not None or self._aimed is not None or self._rested is not None:
            self._lane.unload()
        self._show(False)
        self._active = self._aimed = self._rested = None
        self._running = False

    def _on_ready(self) -> None:
        project, frame, playing = self._state
        if project is not None and not playing and not self.showing:
            self._rested = None
            self.update(project, frame, playing)

    def _on_error(self, detail: str) -> None:
        if self._active is None:
            return
        _logger.warning("O preview não tocou um trecho com efeitos: %s", detail)
        self.preparer.forget(self._active[0])
        self._hide()
