"""Legenda do quadro atual para o preview tocando (aproximada: o quadro pausado é o exato,
gravado pelo mesmo caminho da exportação)."""

from bisect import bisect_right

from PySide6.QtCore import QObject, Signal

from app.application.use_cases import caption_cues
from app.domain.export.plan import CaptionCue
from app.domain.project import AceClipProject


class LiveCaptions(QObject):
    text_changed = Signal(str)  # vazio = nenhuma legenda
    available_changed = Signal(bool)  # o projeto tem legendas na timeline

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._key: tuple | None = None
        self._cues: tuple[CaptionCue, ...] = ()
        self._starts: list[int] = []
        self._longest = 0
        self.text = ""
        self.available = False

    def update(self, project: AceClipProject | None, frame: int, _playing: bool = False) -> None:
        text = "" if project is None else self._text_at(project, frame)
        available = project is not None and bool(self._cues)
        if available != self.available:
            self.available = available
            self.available_changed.emit(available)
        if text != self.text:
            self.text = text
            self.text_changed.emit(text)

    def _text_at(self, project: AceClipProject, frame: int) -> str:
        # timeline e legendas são trocadas (nunca alteradas) a cada edição
        key = (id(project), project.timeline, project.captions, project.frame_rate)
        if key != self._key:
            self._key = key
            self._cues = caption_cues(project)
            self._starts = [cue.start for cue in self._cues]
            self._longest = max((cue.end - cue.start for cue in self._cues), default=0)
        last = bisect_right(self._starts, frame)
        first = bisect_right(self._starts, frame - self._longest)
        showing = [c.text for c in self._cues[first:last] if c.start <= frame < c.end]
        return "\n".join(showing)
