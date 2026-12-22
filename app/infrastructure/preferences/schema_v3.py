"""Esquema v3 de ``settings.json`` (Etapa 9.4): acrescenta ``shortcuts`` (só as teclas que o
usuário trocou)."""

from typing import Literal

from pydantic import StrictInt, StrictStr

from app.infrastructure.preferences.schema_v1 import NewProjectV1, _Strict
from app.infrastructure.preferences.schema_v2 import ExportV2


class SettingsDocumentV3(_Strict):
    format_name: Literal["AceClip.settings"]
    format_version: Literal[3]
    new_project: NewProjectV1
    recent_projects_limit: StrictInt
    export: ExportV2
    shortcuts: dict[StrictStr, list[StrictStr]]
