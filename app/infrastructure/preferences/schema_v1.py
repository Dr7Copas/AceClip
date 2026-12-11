"""Esquemas v1 de ``settings.json`` e ``recent_projects.json`` (validação estrutural).

Campos desconhecidos são recusados: preferência nova exige nova ``format_version``.
"""

from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, StrictInt, StrictStr


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class FrameRateV1(_Strict):
    numerator: StrictInt
    denominator: StrictInt


class ResolutionV1(_Strict):
    width: StrictInt
    height: StrictInt


class NewProjectV1(_Strict):
    frame_rate: FrameRateV1
    resolution: ResolutionV1


class SettingsDocumentV1(_Strict):
    format_name: Literal["AceClip.settings"]
    format_version: Literal[1]
    new_project: NewProjectV1
    recent_projects_limit: StrictInt


class RecentProjectV1(_Strict):
    path: StrictStr
    name: StrictStr
    last_used_at: AwareDatetime


class RecentProjectsDocumentV1(_Strict):
    format_name: Literal["AceClip.recent_projects"]
    format_version: Literal[1]
    projects: list[RecentProjectV1]
