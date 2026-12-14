"""Esquema da versão 2 do formato ``.aceclip``: acrescenta mídia e timeline à v1.

Valores exatos (duração, ``source_in``) são frações ``{numerator, denominator}`` de
inteiros; o formato nunca usa números decimais.
"""

from typing import Literal

from pydantic import AwareDatetime, Field, StrictBool, StrictInt, StrictStr

from app.infrastructure.project_files.schema_v1 import FrameRateV1, ResolutionV1, _Strict

FORMAT_VERSION_2 = 2


class FractionV2(_Strict):
    numerator: StrictInt = Field(ge=0)
    denominator: StrictInt = Field(gt=0)


class VideoStreamV2(_Strict):
    index: StrictInt
    codec_name: StrictStr
    width: StrictInt
    height: StrictInt
    frame_rate: FrameRateV1 | None
    variable_frame_rate: StrictBool
    rotation: StrictInt


class AudioStreamV2(_Strict):
    index: StrictInt
    codec_name: StrictStr
    sample_rate: StrictInt
    channels: StrictInt
    title: StrictStr


class MediaV2(_Strict):
    media_id: StrictStr
    path: StrictStr  # absoluto
    relative_path: StrictStr | None  # a partir da pasta do projeto; None em outra unidade
    size_bytes: StrictInt
    modified_ns: StrictInt
    duration: FractionV2
    video: VideoStreamV2 | None
    audio: list[AudioStreamV2]


class ClipV2(_Strict):
    clip_id: StrictStr
    media_id: StrictStr
    stream_index: StrictInt
    start: StrictInt
    duration: StrictInt
    source_in: FractionV2
    link_id: StrictStr | None


class TrackV2(_Strict):
    track_id: StrictStr
    kind: Literal["video", "audio"]
    clips: list[ClipV2]


class TimelineV2(_Strict):
    tracks: list[TrackV2]


class ProjectDocumentV2(_Strict):
    format_name: Literal["AceClip"]
    format_version: Literal[2]
    project_id: StrictStr
    name: StrictStr
    created_at: AwareDatetime
    modified_at: AwareDatetime
    frame_rate: FrameRateV1
    resolution: ResolutionV1
    media: list[MediaV2]
    timeline: TimelineV2
