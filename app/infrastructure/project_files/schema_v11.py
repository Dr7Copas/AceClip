"""Esquema da versão 11 do formato ``.aceclip``: a v10 mais o enquadramento empilhado (dois
recortes da mesma gravação, um em cima do outro). Campos obrigatórios."""

from typing import Literal

from pydantic import StrictInt

from app.infrastructure.project_files.schema_v1 import _Strict
from app.infrastructure.project_files.schema_v4 import TrackV4
from app.infrastructure.project_files.schema_v10 import ClipV10, ProjectDocumentV10

FORMAT_VERSION_11 = 11


class CropV11(_Strict):
    x: StrictInt
    y: StrictInt
    width: StrictInt
    height: StrictInt


class StackV11(_Strict):
    top: CropV11
    bottom: CropV11
    split: StrictInt


class ClipV11(ClipV10):
    stack: StackV11 | None


class TrackV11(TrackV4):
    clips: list[ClipV11]


class TimelineV11(_Strict):
    tracks: list[TrackV11]


class ProjectDocumentV11(ProjectDocumentV10):
    format_version: Literal[11]
    timeline: TimelineV11
