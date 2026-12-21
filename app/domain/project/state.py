"""Cópia imutável do que o usuário pode editar num projeto.

Serve para desfazer e para saber se há alterações em relação ao último salvamento:
voltar ao conteúdo salvo conta como salvo, mesmo que o relógio tenha avançado.
"""

from dataclasses import dataclass

from app.domain.captions import DEFAULT_CAPTION_STYLE, Caption, CaptionStyle
from app.domain.frame_rate import FrameRate
from app.domain.media import MediaSource
from app.domain.music import BeatCorrection
from app.domain.overlays import Overlay
from app.domain.project.marker import Marker
from app.domain.project.resolution import Resolution
from app.domain.timeline import Timeline


@dataclass(frozen=True)
class ProjectState:
    name: str
    frame_rate: FrameRate
    resolution: Resolution
    media: tuple[MediaSource, ...]
    timeline: Timeline
    markers: tuple[Marker, ...] = ()
    captions: tuple[Caption, ...] = ()
    beat_corrections: tuple[BeatCorrection, ...] = ()
    caption_style: CaptionStyle = DEFAULT_CAPTION_STYLE
    overlays: tuple[Overlay, ...] = ()
