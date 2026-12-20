"""Esquema da versão 5 do formato ``.aceclip``: a v4 mais as legendas (presas ao tempo da
gravação, em milissegundos, com as palavras quando vieram da fala). Campos obrigatórios."""

from typing import Literal

from pydantic import AwareDatetime, StrictInt, StrictStr

from app.infrastructure.project_files.schema_v1 import FrameRateV1, ResolutionV1, _Strict
from app.infrastructure.project_files.schema_v2 import MediaV2
from app.infrastructure.project_files.schema_v3 import MarkerV3
from app.infrastructure.project_files.schema_v4 import TimelineV4

FORMAT_VERSION_5 = 5


class CaptionWordV5(_Strict):
    start_ms: StrictInt
    end_ms: StrictInt
    text: StrictStr


class CaptionV5(_Strict):
    caption_id: StrictStr
    media_id: StrictStr
    start_ms: StrictInt
    end_ms: StrictInt
    text: StrictStr
    words: list[CaptionWordV5]


class ProjectDocumentV5(_Strict):
    format_name: Literal["AceClip"]
    format_version: Literal[5]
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
