"""Esquema da versão 1 do formato ``.aceclip`` (validação estrutural com pydantic).

Regras de negócio (UUID, nome, resolução par...) continuam no domínio; aqui só se
garante a estrutura. Campos desconhecidos são recusados: qualquer campo novo exige
uma nova ``format_version`` e uma migração explícita.
"""

from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, StrictInt, StrictStr

FORMAT_NAME = "AceClip"
FORMAT_VERSION_1 = 1


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class FrameRateV1(_Strict):
    numerator: StrictInt
    denominator: StrictInt


class ResolutionV1(_Strict):
    width: StrictInt
    height: StrictInt


class ProjectDocumentV1(_Strict):
    format_name: Literal["AceClip"]
    format_version: Literal[1]
    project_id: StrictStr
    name: StrictStr
    created_at: AwareDatetime
    modified_at: AwareDatetime
    frame_rate: FrameRateV1
    resolution: ResolutionV1
