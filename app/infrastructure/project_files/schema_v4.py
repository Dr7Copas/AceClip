"""Esquema da versão 4 do formato ``.aceclip``: a v3 mais o enquadramento dos clipes
(zoom e ponto de foco, animáveis). Todos os campos são obrigatórios."""

from typing import Literal

from pydantic import AwareDatetime, StrictBool, StrictInt, StrictStr

from app.infrastructure.project_files.schema_v1 import FrameRateV1, ResolutionV1, _Strict
from app.infrastructure.project_files.schema_v2 import FractionV2, MediaV2
from app.infrastructure.project_files.schema_v3 import AnimatedValueV3, MarkerV3, TransitionV3

FORMAT_VERSION_4 = 4


class ClipV4(_Strict):
    clip_id: StrictStr
    media_id: StrictStr
    stream_index: StrictInt
    start: StrictInt
    duration: StrictInt
    source_in: FractionV2
    link_id: StrictStr | None
    speed: FractionV2
    volume: AnimatedValueV3
    brightness: AnimatedValueV3
    contrast: AnimatedValueV3
    saturation: AnimatedValueV3
    zoom: AnimatedValueV3
    focus_x: AnimatedValueV3
    focus_y: AnimatedValueV3
    fade_in: StrictInt
    fade_out: StrictInt
    transition_out: TransitionV3 | None


class TrackV4(_Strict):
    track_id: StrictStr
    kind: Literal["video", "audio"]
    muted: StrictBool
    hidden: StrictBool
    locked: StrictBool
    clips: list[ClipV4]


class TimelineV4(_Strict):
    tracks: list[TrackV4]


class ProjectDocumentV4(_Strict):
    format_name: Literal["AceClip"]
    format_version: Literal[4]
    project_id: StrictStr
    name: StrictStr
    created_at: AwareDatetime
    modified_at: AwareDatetime
    frame_rate: FrameRateV1
    resolution: ResolutionV1
    media: list[MediaV2]
    timeline: TimelineV4
    markers: list[MarkerV3]
