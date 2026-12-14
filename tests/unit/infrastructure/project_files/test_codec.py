from datetime import UTC, datetime, timedelta, timezone

import pytest

from app.domain.project import AceClipProject
from app.infrastructure.project_files import (
    CURRENT_FORMAT_VERSION,
    ProjectFormatError,
    ProjectWriteError,
    UnsupportedProjectVersionError,
    document_to_project,
    project_to_document,
    read_format_version,
)


def _attrs(project):
    return (
        project.project_id,
        project.name,
        project.created_at,
        project.modified_at,
        project.frame_rate,
        project.resolution,
    )


def test_round_trip_preserves_every_field(reference_project):
    restored = document_to_project(project_to_document(reference_project))
    assert _attrs(restored) == _attrs(reference_project)


def test_document_header_and_utc_dates():
    brasilia = timezone(timedelta(hours=-3))
    local = datetime(2026, 12, 5, 9, 0, tzinfo=brasilia)
    project = AceClipProject.create("X", clock=lambda: local)

    document = project_to_document(project)

    assert document["format_name"] == "AceClip"
    assert document["format_version"] == CURRENT_FORMAT_VERSION == 1
    assert document["created_at"] == "2026-12-05T12:00:00Z"
    assert document_to_project(document).created_at == datetime(2026, 12, 5, 12, tzinfo=UTC)


@pytest.mark.parametrize("data", [[], "texto", 3, None])
def test_non_object_is_rejected(data):
    with pytest.raises(ProjectFormatError, match="objeto JSON"):
        read_format_version(data)


def test_wrong_format_name(valid_document):
    valid_document["format_name"] = "OutroEditor"
    with pytest.raises(ProjectFormatError, match="não é um projeto AceClip"):
        document_to_project(valid_document)


def test_future_version_asks_for_update(valid_document):
    valid_document["format_version"] = 99
    with pytest.raises(UnsupportedProjectVersionError, match="Atualize o AceClip") as error:
        document_to_project(valid_document)
    assert error.value.version == 99


@pytest.mark.parametrize("version", [0, -1, "1", 1.0, True, None])
def test_invalid_versions(valid_document, version):
    valid_document["format_version"] = version
    with pytest.raises(UnsupportedProjectVersionError):
        document_to_project(valid_document)


def test_missing_field_is_named(valid_document):
    del valid_document["name"]
    with pytest.raises(ProjectFormatError, match="name: campo obrigatório ausente"):
        document_to_project(valid_document)


def test_unknown_field_is_rejected(valid_document):
    valid_document["tracks"] = []
    with pytest.raises(ProjectFormatError, match="tracks: campo desconhecido"):
        document_to_project(valid_document)


def test_nested_field_location_is_reported(valid_document):
    valid_document["resolution"]["width"] = "1920"
    with pytest.raises(ProjectFormatError, match=r"resolution\.width: precisa ser número inteiro"):
        document_to_project(valid_document)


def test_naive_datetime_is_rejected(valid_document):
    valid_document["created_at"] = "2026-12-05T12:00:00"
    with pytest.raises(ProjectFormatError, match="created_at: data/hora precisa ter fuso"):
        document_to_project(valid_document)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("resolution", {"width": 1921, "height": 1080}, "par"),
        ("frame_rate", {"numerator": 0, "denominator": 1}, "positiva"),
        ("project_id", "nao-e-uuid", "UUID"),
        ("name", "   ", "vazio"),
    ],
)
def test_domain_rules_become_format_errors(valid_document, field, value, message):
    valid_document[field] = value
    with pytest.raises(ProjectFormatError, match=message):
        document_to_project(valid_document)


def test_many_errors_are_summarized(valid_document):
    for key in ("name", "project_id", "created_at", "modified_at", "frame_rate", "resolution"):
        del valid_document[key]
    with pytest.raises(ProjectFormatError, match=r"\(\+1 outros\)"):
        document_to_project(valid_document)


def test_v1_refuses_to_drop_media_silently():
    from datetime import UTC, datetime
    from pathlib import Path

    from app.domain.media import (
        MediaFingerprint,
        MediaInfo,
        MediaSource,
        VideoStreamInfo,
        new_media_id,
    )

    project = AceClipProject.create("P", clock=lambda: datetime(2026, 12, 14, tzinfo=UTC))
    info = MediaInfo(1, VideoStreamInfo(0, "h264", 320, 240))
    project.add_media(MediaSource(new_media_id(), Path(r"C:\a.mp4"), MediaFingerprint(1, 1), info))

    with pytest.raises(ProjectWriteError, match="mídia"):
        project_to_document(project)
