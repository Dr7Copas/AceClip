"""Esquema da versão 6 do formato ``.aceclip``: a v5 mais as correções de batidas das músicas
(deslocamento e andamento fixo escolhidos pelo usuário). Campos obrigatórios."""

from typing import Literal

from pydantic import AwareDatetime, StrictInt, StrictStr

from app.infrastructure.project_files.schema_v1 import FrameRateV1, ResolutionV1, _Strict
from app.infrastructure.project_files.schema_v2 import MediaV2
from app.infrastructure.project_files.schema_v3 import MarkerV3
from app.infrastructure.project_files.schema_v4 import TimelineV4
from app.infrastructure.project_files.schema_v5 import CaptionV5

FORMAT_VERSION_6 = 6


class BeatCorrectionV6(_Strict):
    media_id: StrictStr
    offset_ms: StrictInt
    bpm_milli: StrictInt | None
    anchor_ms: StrictInt


class ProjectDocumentV6(_Strict):
    format_name: Literal["AceClip"]
    format_version: Literal[6]
    project_id: StrictStr
    name: StrictStr
    created_at: AwareDatetime
    modified_at: AwareDatetime
    frame_rate: FrameRateV1
    resolution: ResolutionV1
    media: list[MediaV2]
    timeline: TimelineV4
    markers: list[MarkerV3]
    captions: list[CaptionV5]
    beat_corrections: list[BeatCorrectionV6]
