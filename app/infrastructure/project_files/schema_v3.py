"""Esquema da versão 3 do formato ``.aceclip``: velocidade, ajustes, keyframes, transições,
opções de trilha e marcadores. Todos os campos são obrigatórios."""

from typing import Literal

from pydantic import AwareDatetime, StrictBool, StrictInt, StrictStr

from app.infrastructure.project_files.schema_v1 import FrameRateV1, ResolutionV1, _Strict
from app.infrastructure.project_files.schema_v2 import FractionV2, MediaV2

FORMAT_VERSION_3 = 3


class KeyframeV3(_Strict):
    time: FractionV2
    value: StrictInt
    interpolation: Literal["linear", "hold"]


class AnimatedValueV3(_Strict):
    base: StrictInt
    keyframes: list[KeyframeV3]


class TransitionV3(_Strict):
    kind: Literal["fade", "wipe", "slide"]
    duration: StrictInt
    direction: Literal["left", "right", "up", "down"]


class ClipV3(_Strict):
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
    fade_in: StrictInt
    fade_out: StrictInt
    transition_out: TransitionV3 | None


class TrackV3(_Strict):
    track_id: StrictStr
    kind: Literal["video", "audio"]
    muted: StrictBool
    hidden: StrictBool
    locked: StrictBool
    clips: list[ClipV3]


class TimelineV3(_Strict):
    tracks: list[TrackV3]


class MarkerV3(_Strict):
    marker_id: StrictStr
    frame: StrictInt
    label: StrictStr
    color: StrictStr


class ProjectDocumentV3(_Strict):
    format_name: Literal["AceClip"]
    format_version: Literal[3]
    project_id: StrictStr
    name: StrictStr
    created_at: AwareDatetime
    modified_at: AwareDatetime
    frame_rate: FrameRateV1
    resolution: ResolutionV1
    media: list[MediaV2]
    timeline: TimelineV3
    markers: list[MarkerV3]
