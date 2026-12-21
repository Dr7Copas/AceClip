"""Esquema da versão 8 do formato ``.aceclip``: a v7 mais o estilo das legendas do projeto
(Etapa 6.5). Campos obrigatórios."""

from typing import Literal

from pydantic import AwareDatetime, StrictBool, StrictStr

from app.infrastructure.project_files.schema_v1 import FrameRateV1, ResolutionV1, _Strict
from app.infrastructure.project_files.schema_v2 import MediaV2
from app.infrastructure.project_files.schema_v3 import MarkerV3
from app.infrastructure.project_files.schema_v5 import CaptionV5
from app.infrastructure.project_files.schema_v6 import BeatCorrectionV6
from app.infrastructure.project_files.schema_v7 import TimelineV7

FORMAT_VERSION_8 = 8


class CaptionStyleV8(_Strict):
    font: StrictStr
    size: Literal["small", "medium", "large"]
    position: Literal["bottom", "middle", "top"]
    text_color: StrictStr
    highlight: StrictStr | None
    background: Literal["outline", "box", "none"]
    uppercase: StrictBool


class ProjectDocumentV8(_Strict):
    format_name: Literal["AceClip"]
    format_version: Literal[8]
    project_id: StrictStr
    name: StrictStr
    created_at: AwareDatetime
    modified_at: AwareDatetime
    frame_rate: FrameRateV1
    resolution: ResolutionV1
    media: list[MediaV2]
    timeline: TimelineV7
    markers: list[MarkerV3]
    captions: list[CaptionV5]
    beat_corrections: list[BeatCorrectionV6]
    caption_style: CaptionStyleV8
