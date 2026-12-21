"""Esquema da versão 9 do formato ``.aceclip``: a v8 mais as sobreposições (imagem e texto)
e a fonte do usuário no estilo das legendas (Etapa 6.6). Campos obrigatórios."""

from typing import Literal

from pydantic import AwareDatetime, StrictBool, StrictInt, StrictStr

from app.infrastructure.project_files.schema_v1 import FrameRateV1, ResolutionV1, _Strict
from app.infrastructure.project_files.schema_v2 import MediaV2
from app.infrastructure.project_files.schema_v3 import MarkerV3
from app.infrastructure.project_files.schema_v5 import CaptionV5
from app.infrastructure.project_files.schema_v6 import BeatCorrectionV6
from app.infrastructure.project_files.schema_v7 import TimelineV7

FORMAT_VERSION_9 = 9


class FileRefV9(_Strict):
    """Arquivo do usuário referenciado onde está (absoluto e, se der, relativo ao projeto)."""

    path: StrictStr
    relative_path: StrictStr | None


class CaptionStyleV9(_Strict):
    font: StrictStr
    font_file: FileRefV9 | None
    size: Literal["small", "medium", "large"]
    position: Literal["bottom", "middle", "top"]
    text_color: StrictStr
    highlight: StrictStr | None
    background: Literal["outline", "box", "none"]
    uppercase: StrictBool


class OverlayV9(_Strict):
    overlay_id: StrictStr
    kind: Literal["image", "text"]
    start: StrictInt
    end: StrictInt
    position: Literal[
        "top_left", "top", "top_right", "left", "center", "right",
        "bottom_left", "bottom", "bottom_right",
    ]  # fmt: skip
    size: StrictInt
    opacity: StrictInt
    image: FileRefV9 | None
    text: StrictStr
    font: StrictStr
    font_file: FileRefV9 | None
    color: StrictStr


class ProjectDocumentV9(_Strict):
    format_name: Literal["AceClip"]
    format_version: Literal[9]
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
    caption_style: CaptionStyleV9
    overlays: list[OverlayV9]
