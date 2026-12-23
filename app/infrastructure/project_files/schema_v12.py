"""Esquema da versão 12 do formato ``.aceclip``: a v11 mais o fundo borrado do clipe
(obrigatório) e os tipos de transição da Etapa 9.25."""

from typing import Literal

from pydantic import StrictBool

from app.infrastructure.project_files.schema_v1 import _Strict
from app.infrastructure.project_files.schema_v4 import TrackV4
from app.infrastructure.project_files.schema_v10 import TransitionV10
from app.infrastructure.project_files.schema_v11 import ClipV11, ProjectDocumentV11

FORMAT_VERSION_12 = 12


class TransitionV12(TransitionV10):
    kind: Literal[
        "fade", "wipe", "slide", "fade_black", "flash", "zoom", "pixelate", "circle", "blur",
        "whip", "spin", "glitch", "rgb_split", "light", "distort",
        "gray", "dissolve", "circle_close", "clock", "diagonal", "doors_open", "doors_close",
        "squeeze", "window", "smooth", "cover", "reveal", "wind", "blinds", "punch", "shake",
        "flip", "tv_off", "split", "film_burn", "diamond", "heart", "star", "checker", "dots",
        "spiral", "liquid", "ink",
    ]  # fmt: skip


class ClipV12(ClipV11):
    transition_out: TransitionV12 | None
    blur_background: StrictBool


class TrackV12(TrackV4):
    clips: list[ClipV12]


class TimelineV12(_Strict):
    tracks: list[TrackV12]


class ProjectDocumentV12(ProjectDocumentV11):
    format_version: Literal[12]
    timeline: TimelineV12
