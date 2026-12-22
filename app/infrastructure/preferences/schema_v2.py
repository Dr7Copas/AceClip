"""Esquema v2 de ``settings.json`` (Etapa 7.2): acrescenta ``export.use_gpu``.

``recent_projects.json`` continua v1.
"""

from typing import Literal

from pydantic import StrictBool, StrictInt

from app.infrastructure.preferences.schema_v1 import NewProjectV1, _Strict


class ExportV2(_Strict):
    use_gpu: StrictBool


class SettingsDocumentV2(_Strict):
    format_name: Literal["AceClip.settings"]
    format_version: Literal[2]
    new_project: NewProjectV1
    recent_projects_limit: StrictInt
    export: ExportV2
