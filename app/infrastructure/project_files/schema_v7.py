"""Esquema da versão 7 do formato ``.aceclip``: a v6 com mais tipos de transição (Etapa 6.4:
escurecer, clarão, zoom, pixelizar, círculo e desfoque). Campos obrigatórios."""

from typing import Literal

from pydantic import AwareDatetime, StrictInt, StrictStr

from app.infrastructure.project_files.schema_v1 import FrameRateV1, ResolutionV1, _Strict
from app.infrastructure.project_files.schema_v2 import MediaV2
from app.infrastructure.project_files.schema_v3 import MarkerV3
from app.infrastructure.project_files.schema_v4 import ClipV4, TrackV4
from app.infrastructure.project_files.schema_v5 import CaptionV5
from app.infrastructure.project_files.schema_v6 import BeatCorrectionV6

FORMAT_VERSION_7 = 7


class TransitionV7(_Strict):
    kind: Literal[
        "fade", "wipe", "slide", "fade_black", "flash", "zoom", "pixelate", "circle", "blur"
    ]
    duration: StrictInt
    direction: Literal["left", "right", "up", "down"]


class ClipV7(ClipV4):
    transition_out: TransitionV7 | None


class TrackV7(TrackV4):
    clips: list[ClipV7]


class TimelineV7(_Strict):
    tracks: list[TrackV7]


class ProjectDocumentV7(_Strict):
    format_name: Literal["AceClip"]
    format_version: Literal[7]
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
