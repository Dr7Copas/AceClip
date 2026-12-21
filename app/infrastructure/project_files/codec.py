"""Conversão entre ``AceClipProject`` e o documento JSON do formato ``.aceclip``."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.domain.captions import (
    Caption,
    CaptionBackground,
    CaptionPosition,
    CaptionSize,
    CaptionStyle,
    CaptionWord,
)
from app.domain.errors import DomainValidationError
from app.domain.music import BeatCorrection
from app.domain.project import AceClipProject, FrameRate, Marker, Resolution
from app.infrastructure.project_files.codec_media import (
    document_to_media,
    document_to_timeline,
    media_to_document,
    timeline_to_document,
)
from app.infrastructure.project_files.errors import (
    ProjectFormatError,
    UnsupportedProjectVersionError,
)
from app.infrastructure.project_files.schema_v1 import FORMAT_NAME
from app.infrastructure.project_files.schema_v8 import (
    FORMAT_VERSION_8,
    CaptionStyleV8,
    ProjectDocumentV8,
)

CURRENT_FORMAT_VERSION = FORMAT_VERSION_8
MAX_ERRORS_IN_MESSAGE = 5


def project_to_document(project: AceClipProject, base_dir: Path | None = None) -> dict[str, Any]:
    """Documento da versão atual, pronto para ``json.dump``. Datas são gravadas em UTC.

    ``base_dir`` (pasta onde o projeto será salvo) permite gravar caminhos relativos.
    """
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
        "media": [media_to_document(source, base_dir) for source in project.media],
        "timeline": timeline_to_document(project.timeline),
        "markers": [
            {
                "marker_id": marker.marker_id,
                "frame": marker.frame,
                "label": marker.label,
                "color": marker.color,
            }
            for marker in project.markers
        ],
        "captions": [
            {
                "caption_id": caption.caption_id,
                "media_id": caption.media_id,
                "start_ms": caption.start_ms,
                "end_ms": caption.end_ms,
                "text": caption.text,
                "words": [
                    {"start_ms": w.start_ms, "end_ms": w.end_ms, "text": w.text}
                    for w in caption.words
                ],
            }
            for caption in project.captions
        ],
        "beat_corrections": [
            {
                "media_id": c.media_id,
                "offset_ms": c.offset_ms,
                "bpm_milli": c.bpm_milli,
                "anchor_ms": c.anchor_ms,
            }
            for c in project.beat_corrections
        ],
        "caption_style": caption_style_to_document(project.caption_style),
    }


def caption_style_to_document(style: CaptionStyle) -> dict[str, Any]:
    return {
        "font": style.font,
        "size": style.size.value,
        "position": style.position.value,
        "text_color": style.text_color,
        "highlight": style.highlight,
        "background": style.background.value,
        "uppercase": style.uppercase,
    }


def _to_caption_style(document: CaptionStyleV8) -> CaptionStyle:
    return CaptionStyle(
        document.font, CaptionSize(document.size), CaptionPosition(document.position),
        document.text_color, document.highlight, CaptionBackground(document.background),
        document.uppercase,
    )  # fmt: skip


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

    ``path`` é o arquivo do projeto (para mensagens e caminhos relativos de mídia).

    Documentos de versões antigas devem passar pelas migrações antes (Etapa 1.3).
    """
    version = read_format_version(data, path)
    if version != CURRENT_FORMAT_VERSION:
        raise UnsupportedProjectVersionError(
            f"Formato versão {version} precisa ser migrado antes de abrir.", path, version
        )

    try:
        document = ProjectDocumentV8.model_validate(data)
    except ValidationError as error:
        raise ProjectFormatError(_describe_validation_error(error), path) from error

    base_dir = path.parent if path is not None else None
    try:
        return AceClipProject(
            project_id=document.project_id,
            name=document.name,
            created_at=document.created_at,
            modified_at=document.modified_at,
            frame_rate=FrameRate(document.frame_rate.numerator, document.frame_rate.denominator),
            resolution=Resolution(document.resolution.width, document.resolution.height),
            media=tuple(document_to_media(item, base_dir) for item in document.media),
            timeline=document_to_timeline(document.timeline),
            markers=tuple(Marker(m.marker_id, m.frame, m.label, m.color) for m in document.markers),
            captions=tuple(
                Caption(
                    c.caption_id, c.media_id, c.start_ms, c.end_ms, c.text,
                    tuple(CaptionWord(w.start_ms, w.end_ms, w.text) for w in c.words),
                )
                for c in document.captions
            ),
            beat_corrections=tuple(
                BeatCorrection(c.media_id, c.offset_ms, c.bpm_milli, c.anchor_ms)
                for c in document.beat_corrections
            ),
            caption_style=_to_caption_style(document.caption_style),
        )  # fmt: skip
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
        "bool_type": "precisa ser verdadeiro ou falso",
        "list_type": "precisa ser uma lista",
        "datetime_from_date_parsing": "data/hora inválida",
        "datetime_parsing": "data/hora inválida",
        "datetime_type": "data/hora inválida",
        "model_type": "precisa ser um objeto",
    }.get(error_type, fallback)
