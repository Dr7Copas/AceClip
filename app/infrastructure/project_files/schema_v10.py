"""Esquema da versão 10 do formato ``.aceclip``: a v9 mais efeitos por clipe, transições
novas, legendas animadas, vídeos por cima e fotos (Bloco B da expansão 1.1). Campos
obrigatórios."""

from typing import Literal

from pydantic import AwareDatetime, StrictBool, StrictInt, StrictStr

from app.infrastructure.project_files.schema_v1 import FrameRateV1, ResolutionV1, _Strict
from app.infrastructure.project_files.schema_v2 import FractionV2, MediaV2, VideoStreamV2
from app.infrastructure.project_files.schema_v3 import AnimatedValueV3, MarkerV3
from app.infrastructure.project_files.schema_v4 import ClipV4, TrackV4
from app.infrastructure.project_files.schema_v5 import CaptionV5
from app.infrastructure.project_files.schema_v6 import BeatCorrectionV6
from app.infrastructure.project_files.schema_v9 import CaptionStyleV9, FileRefV9, OverlayV9

FORMAT_VERSION_10 = 10


class VideoStreamV10(VideoStreamV2):
    still: StrictBool


class MediaV10(MediaV2):
    video: VideoStreamV10 | None


class TransitionV10(_Strict):
    kind: Literal[
        "fade", "wipe", "slide", "fade_black", "flash", "zoom", "pixelate", "circle", "blur",
        "whip", "spin", "glitch", "rgb_split", "light", "distort",
    ]  # fmt: skip
    duration: StrictInt
    direction: Literal["left", "right", "up", "down"]


class ClipEffectV10(_Strict):
    kind: Literal["shake", "glitch", "vhs", "blur", "vignette", "lut"]
    amount: AnimatedValueV3
    speed: StrictInt
    file: FileRefV9 | None


class SpeedPointV10(_Strict):
    time: FractionV2
    percent: StrictInt


class ClipV10(ClipV4):
    transition_out: TransitionV10 | None
    effects: list[ClipEffectV10]
    speed_ramp: list[SpeedPointV10]


class TrackV10(TrackV4):
    clips: list[ClipV10]


class TimelineV10(_Strict):
    tracks: list[TrackV10]


class CaptionV10(CaptionV5):
    emphasis: list[StrictInt]


class CaptionStyleV10(CaptionStyleV9):
    animation: Literal[
        "none", "word_by_word", "bounce", "beat", "shake", "zoom", "typewriter"
    ]  # fmt: skip
    animation_speed: StrictInt
    animation_intensity: StrictInt
    scale: StrictInt
    offset_y: StrictInt
    spacing: StrictInt
    glow: StrictStr | None
    shadow: StrictInt | None
    emphasis: StrictStr


class OverlayV10(OverlayV9):
    kind: Literal["image", "text", "video"]
    media_id: StrictStr | None
    source_in: FractionV2
    loop: StrictBool
    blend: Literal["normal", "screen"]
    fill: StrictBool


class ProjectDocumentV10(_Strict):
    format_name: Literal["AceClip"]
    format_version: Literal[10]
    project_id: StrictStr
    name: StrictStr
    created_at: AwareDatetime
    modified_at: AwareDatetime
    frame_rate: FrameRateV1
    resolution: ResolutionV1
    media: list[MediaV10]
    timeline: TimelineV10
    markers: list[MarkerV3]
    captions: list[CaptionV10]
    beat_corrections: list[BeatCorrectionV6]
    caption_style: CaptionStyleV10
    overlays: list[OverlayV10]
