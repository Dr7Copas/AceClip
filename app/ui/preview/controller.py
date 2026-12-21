"""Liga o cursor da timeline ao player.

Quem manda no tempo é um relógio próprio, nunca a posição do player: assim não há
realimentação (player → cursor → player) e vazios entre clipes funcionam sozinhos. O player
é carregado quando o clipe muda e corrigido só se se afastar do relógio.
"""

import logging
import time
from collections.abc import Callable
from fractions import Fraction

from PySide6.QtCore import QObject, QTimer, Signal

from app.application.use_cases import PreviewSource, preview_sources_at
from app.domain.project import AceClipProject
from app.domain.timing import frames_to_seconds, seconds_to_frames
from app.ui.preview.audio_lane import AudioLane
from app.ui.preview.player import PreviewPlayer

TICK_MS = 30
DRIFT_LIMIT_MS = 250
CORRECTION_COOLDOWN_MS = 700
SEEK_DEBOUNCE_MS = 25

NOTHING = ""
MISSING = "Arquivo não encontrado"
FAILED = "O preview não consegue mostrar este arquivo"
AUDIO_ONLY = "Somente áudio"

_logger = logging.getLogger(__name__)


def _monotonic_ms() -> int:
    return time.monotonic_ns() // 1_000_000


class PreviewController(QObject):
    frame_changed = Signal(int)  # o relógio avançou o cursor
    playing_changed = Signal(bool)
    message_changed = Signal(object)  # None = mostrar o vídeo; texto = cobrir com aviso
    state_changed = Signal(object, int, bool)  # projeto, quadro, tocando

    def __init__(
        self,
        player: PreviewPlayer,
        is_missing: Callable[[str], bool] = lambda media_id: False,
        parent: QObject | None = None,
        now_ms: Callable[[], int] = _monotonic_ms,
        extra_player: PreviewPlayer | None = None,
    ) -> None:
        super().__init__(parent)
        self._player = player
        # áudio extra (ex.: música embaixo do vídeo), no mesmo relógio
        self._extra = AudioLane(extra_player, is_missing, now_ms) if extra_player else None
        self._clock_extra_ms = 0.0
        player.set_error_handler(self._on_player_error)
        self._failed_path = None
        self._is_missing = is_missing
        self._project: AceClipProject | None = None
        self.frame = 0
        self.playing = False
        self._source: PreviewSource | None = None
        self._level = 1.0
        self._loaded_path = None
        self._now_ms = now_ms
        self._start_ms = 0
        self._start_frame = 0
        self._corrected_ms = 0
        self._timer = QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self.tick)
        self._seek_timer = QTimer(self)  # várias mudanças seguidas viram um único seek
        self._seek_timer.setSingleShot(True)
        self._seek_timer.setInterval(SEEK_DEBOUNCE_MS)
        self._seek_timer.timeout.connect(self.refresh)

    # --- estado externo ---
    def set_project(self, project: AceClipProject | None) -> None:
        if project is None or not project.timeline.has_clips:
            self.clear()
            return
        self._project = project
        self.frame = min(self.frame, project.timeline.duration)
        self.schedule_refresh()

    def set_frame(self, frame: int) -> None:
        """Cursor movido pelo usuário."""
        if frame == self.frame:
            return
        self.frame = frame
        if self.playing:
            self._restart_clock()
            self.refresh()
        else:
            self.schedule_refresh()

    def clear(self) -> None:
        """Para tudo e solta o arquivo (projeto fechado, trocado ou sem clipes)."""
        self.pause()
        self._seek_timer.stop()
        if self._extra is not None:
            self._extra.clear()
        if self._loaded_path is not None:
            self._player.unload()
        self._loaded_path = None
        self._failed_path = None
        self._source = None
        self._project = None  # nada atrasado pode recarregar o arquivo de um projeto fechado
        self.frame = 0
        self.message_changed.emit(NOTHING)
        self.state_changed.emit(None, 0, False)

    # --- transporte ---
    def toggle(self) -> None:
        self.pause() if self.playing else self.play()

    def play(self) -> None:
        if self._project is None or self.playing or not self._project.timeline.has_clips:
            return
        if self.frame >= self._project.timeline.duration:
            self.frame = 0
            self.frame_changed.emit(0)
        self.playing = True
        self._restart_clock()
        self.refresh()
        self._timer.start()
        self.playing_changed.emit(True)

    def pause(self) -> None:
        if not self.playing:
            return
        self.playing = False
        self._timer.stop()
        self._player.pause()
        if self._extra is not None:
            self._extra.pause()
        self.playing_changed.emit(False)
        self.state_changed.emit(self._project, self.frame, False)  # ex.: pedir o quadro exato

    # --- relógio ---
    def tick(self) -> None:
        if not self.playing or self._project is None:
            return
        rate = self._project.frame_rate
        elapsed = self._now_ms() - self._start_ms
        frame = self._start_frame + seconds_to_frames(Fraction(elapsed, 1000), rate)
        end = self._project.timeline.duration
        # quanto o relógio passou do início do quadro: o áudio extra mira o instante exato
        self._clock_extra_ms = (
            elapsed - float(frames_to_seconds(frame - self._start_frame, rate)) * 1000
        )
        self.frame = min(frame, end)
        self.frame_changed.emit(self.frame)
        if frame >= end:
            self.pause()
            self.refresh()
            return
        self.refresh(correct_only=True)

    def _on_player_error(self, detail: str) -> None:
        _logger.warning("O player não abriu %s: %s", self._loaded_path, detail)
        self._failed_path = self._loaded_path
        self.message_changed.emit(FAILED)

    def schedule_refresh(self) -> None:
        self._seek_timer.start()

    def refresh(self, *, correct_only: bool = False) -> None:
        """Deixa o player mostrando o quadro atual. ``correct_only``: durante a reprodução,
        não reposiciona se o player está acompanhando."""
        self.state_changed.emit(self._project, self.frame, self.playing)
        if self._project is None:
            return
        # No último quadro (cursor no fim) mostra o anterior em vez de um vazio.
        frame = min(self.frame, max(0, self._project.timeline.duration - 1))
        source, extra = preview_sources_at(
            self._project, frame, two_players=self._extra is not None
        )
        extra_playing = self._extra is not None and self._extra.update(
            extra,
            frame,
            self._project.frame_rate,
            playing=self.playing,
            correct_only=correct_only,
            extra_ms=self._clock_extra_ms if correct_only else 0.0,
        )
        if source is not None and source.media.path == self._failed_path:
            self.message_changed.emit(FAILED)
            return
        if source is None or self._is_missing(source.media.media_id):
            self._source = source
            if self._loaded_path is not None:
                self._player.pause()  # sem trocar de arquivo: o vídeo pode voltar logo
            if source is not None:
                self.message_changed.emit(MISSING)
            else:
                self.message_changed.emit(AUDIO_ONLY if extra_playing else NOTHING)
            return

        target = int(source.seconds_at(frame, self._project.frame_rate) * 1000)
        previous, self._source = self._source, source
        new_file = source.media.path != self._loaded_path
        if new_file:
            self._player.load(source.media.path)
            self._loaded_path = source.media.path
        changed = new_file or previous is None or _segment(previous) != _segment(source)
        if changed:
            self._player.set_audio_track(source.audio_track)
            self._player.set_rate(float(source.speed))
        level = min(1.0, source.gain_at(frame, self._project.frame_rate))
        if changed or level != self._level:
            self._level = level
            self._player.set_volume(level)
        self.message_changed.emit(None if source.has_picture else AUDIO_ONLY)

        if not self.playing:
            self._player.seek(target)
            self._player.pause()
        elif (
            changed
            or not correct_only
            or (
                self._player.is_ready()
                # o limite é em tempo de tela: a posição do arquivo anda ``speed`` vezes mais
                and abs(self._player.position() - target)
                > DRIFT_LIMIT_MS * max(1.0, float(source.speed))
                and self._now_ms() - self._corrected_ms > CORRECTION_COOLDOWN_MS
            )
        ):
            self._seek_while_playing(target)

    def _seek_while_playing(self, target: int) -> None:
        self._player.seek(target)
        self._player.play()
        self._corrected_ms = self._now_ms()

    def _restart_clock(self) -> None:
        self._start_frame = self.frame
        self._start_ms = self._corrected_ms = self._now_ms()


def _segment(source: PreviewSource) -> tuple:
    return (
        source.media.path,
        source.clip_start,
        source.source_in,
        source.audio_track,
        source.speed,
    )
