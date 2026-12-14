"""Conversão entre ``AceClipProject`` e o documento JSON do formato ``.aceclip``."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.domain.errors import DomainValidationError
from app.domain.project import AceClipProject, FrameRate, Resolution
from app.infrastructure.project_files.errors import (
    ProjectFormatError,
    ProjectWriteError,
    UnsupportedProjectVersionError,
)
from app.infrastructure.project_files.schema_v1 import (
    FORMAT_NAME,
    FORMAT_VERSION_1,
    ProjectDocumentV1,
)

CURRENT_FORMAT_VERSION = FORMAT_VERSION_1
MAX_ERRORS_IN_MESSAGE = 5


def project_to_document(project: AceClipProject) -> dict[str, Any]:
    """Documento da versão atual, pronto para ``json.dump``. Datas são gravadas em UTC."""
    if project.media or project.timeline.has_clips:
        # A v1 não tem campos para isso: recusar em vez de perder dados em silêncio.
        raise ProjectWriteError(
            "Esta versão ainda não salva mídia e timeline (formato v2, próxima etapa)."
        )
    return {
        "format_name": FORMAT_NAME,
        "format_version": CURRENT_FORMAT_VERSION,
        "project_id": project.project_id,
        "name": project.name,
        "created_at": _to_utc_iso(project.created_at),
        "modified_at": _to_utc_iso(project.modified_at),
        "frame_rate": {
            "numerator": project.frame_rate.numerator,
            "denominator": project.frame_rate.denominator,
        },
        "resolution": {
            "width": project.resolution.width,
            "height": project.resolution.height,
        },
    }


def read_format_version(
    data: object, path: Path | None = None, *, current_version: int = CURRENT_FORMAT_VERSION
) -> int:
    """Confere identidade e versão antes da validação completa (necessário para migrar)."""
    if not isinstance(data, dict):
        raise ProjectFormatError("O arquivo não contém um projeto AceClip (objeto JSON).", path)
    if data.get("format_name") != FORMAT_NAME:
        raise ProjectFormatError("O arquivo não é um projeto AceClip.", path)

    version = data.get("format_version")
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise UnsupportedProjectVersionError(
            f"Versão de formato inválida: {version!r}.", path, version
        )
    if version > current_version:
        raise UnsupportedProjectVersionError(
            f"Este projeto usa o formato versão {version}, mais novo que o suportado "
            f"({current_version}). Atualize o AceClip para abri-lo.",
            path,
            version,
        )
    return version


def document_to_project(data: object, path: Path | None = None) -> AceClipProject:
    """Valida um documento **na versão atual** e reconstrói o projeto.

    Documentos de versões antigas devem passar pelas migrações antes (Etapa 1.3).
    """
    version = read_format_version(data, path)
    if version != CURRENT_FORMAT_VERSION:
        raise UnsupportedProjectVersionError(
            f"Formato versão {version} precisa ser migrado antes de abrir.", path, version
        )

    try:
        document = ProjectDocumentV1.model_validate(data)
    except ValidationError as error:
        raise ProjectFormatError(_describe_validation_error(error), path) from error

    try:
        return AceClipProject(
            project_id=document.project_id,
            name=document.name,
            created_at=document.created_at,
            modified_at=document.modified_at,
            frame_rate=FrameRate(document.frame_rate.numerator, document.frame_rate.denominator),
            resolution=Resolution(document.resolution.width, document.resolution.height),
        )
    except DomainValidationError as error:
        raise ProjectFormatError(f"Projeto inválido: {error}", path) from error


def _to_utc_iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _describe_validation_error(error: ValidationError) -> str:
    problems = []
    for item in error.errors()[:MAX_ERRORS_IN_MESSAGE]:
        location = ".".join(str(part) for part in item["loc"]) or "(raiz)"
        problems.append(f"{location}: {_friendly(item['type'], item['msg'])}")
    remaining = error.error_count() - len(problems)
    suffix = f" (+{remaining} outros)" if remaining > 0 else ""
    return "Projeto com estrutura inválida — " + "; ".join(problems) + suffix


def _friendly(error_type: str, fallback: str) -> str:
    return {
        "missing": "campo obrigatório ausente",
        "extra_forbidden": "campo desconhecido",
        "timezone_aware": "data/hora precisa ter fuso horário",
        "int_type": "precisa ser número inteiro",
        "string_type": "precisa ser texto",
        "datetime_from_date_parsing": "data/hora inválida",
        "datetime_parsing": "data/hora inválida",
        "datetime_type": "data/hora inválida",
        "model_type": "precisa ser um objeto",
    }.get(error_type, fallback)
