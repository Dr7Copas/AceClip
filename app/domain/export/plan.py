"""Plano de render: o que a exportação precisa fazer, já resolvido da timeline.

Só dados imutáveis: depois de montado, editar o projeto não afeta a exportação em curso.
"""

from dataclasses import dataclass
from fractions import Fraction

from app.domain.frame_rate import FrameRate
from app.domain.media import MediaSource


class RenderError(Exception):
    """Não foi possível exportar (mensagem pronta para o usuário)."""


@dataclass(frozen=True)
class VideoSegment:
    """``frames`` quadros de um trecho de arquivo, ou tela preta se ``media`` for None."""

    frames: int
    media: MediaSource | None = None
    source_start: Fraction = Fraction(0)


@dataclass(frozen=True)
class AudioPiece:
    media: MediaSource
    stream_index: int
    source_start: Fraction
    timeline_start: Fraction  # segundos
    duration: Fraction


@dataclass(frozen=True)
class RenderPlan:
    frame_rate: FrameRate
    width: int
    height: int
    total_frames: int
    video: tuple[VideoSegment, ...]
    audio: tuple[AudioPiece, ...]

    def media_sources(self) -> tuple[MediaSource, ...]:
        """Arquivos usados, sem repetição."""
        used = [segment.media for segment in self.video if segment.media is not None]
        used += [piece.media for piece in self.audio]
        return tuple({source.media_id: source for source in used}.values())
