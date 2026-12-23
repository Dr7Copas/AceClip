"""Esquema da versão 12 do formato ``.aceclip``: a v11 mais o fundo borrado do clipe
(obrigatório)."""

from typing import Literal

from pydantic import StrictBool

from app.infrastructure.project_files.schema_v1 import _Strict
from app.infrastructure.project_files.schema_v4 import TrackV4
from app.infrastructure.project_files.schema_v11 import ClipV11, ProjectDocumentV11

FORMAT_VERSION_12 = 12


class ClipV12(ClipV11):
    blur_background: StrictBool


class TrackV12(TrackV4):
    clips: list[ClipV12]


class TimelineV12(_Strict):
    tracks: list[TrackV12]


class ProjectDocumentV12(ProjectDocumentV11):
    format_version: Literal[12]
    timeline: TimelineV12
