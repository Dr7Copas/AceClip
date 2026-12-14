"""Testa o mecanismo de migração (com um registro simulado) e a migração real v1 → v2."""

import copy
import json
from pathlib import Path

import pytest

from app.infrastructure.project_files import (
    CURRENT_FORMAT_VERSION,
    MIGRATIONS,
    JsonProjectRepository,
    MigrationResult,
    ProjectFormatError,
    UnsupportedProjectVersionError,
    check_migration_chain,
    migrate_to_current,
)

FIXTURES = Path(__file__).resolve().parents[3] / "fixtures" / "projects"


def _v1_to_v2(document):
    document["title"] = document.pop("name")
    document["format_version"] = 2
    return document


def _v2_to_v3(document):
    document["tags"] = []
    document["format_version"] = 3
    return document


FAKE_CHAIN = {1: _v1_to_v2, 2: _v2_to_v3}


def test_real_v1_to_v2_adds_empty_media_and_timeline(v1_document):
    original = copy.deepcopy(v1_document)

    result = migrate_to_current(v1_document)

    assert (result.source_version, result.applied) == (1, (1,))
    assert result.document["format_version"] == 2
    assert result.document["media"] == []
    assert result.document["timeline"] == {"tracks": []}
    assert v1_document == original


@pytest.mark.parametrize("field", ["media", "timeline"])
def test_v1_with_unexpected_v2_field_is_not_overwritten(v1_document, field):
    v1_document[field] = []
    with pytest.raises(ProjectFormatError, match="campo desconhecido"):
        migrate_to_current(v1_document)


def test_current_version_needs_no_migration(valid_document):
    result = migrate_to_current(valid_document)

    assert result.source_version == CURRENT_FORMAT_VERSION
    assert not result.migrated
    assert result.document is valid_document


def test_chain_is_applied_in_order(v1_document):
    original = copy.deepcopy(v1_document)

    result = migrate_to_current(v1_document, migrations=FAKE_CHAIN, current_version=3)

    assert result.applied == (1, 2)
    assert result.source_version == 1
    assert result.migrated
    assert result.document["format_version"] == 3
    assert result.document["title"] == "Projeto"
    assert result.document["tags"] == []
    assert v1_document == original, "o documento original não pode ser alterado"


def test_partial_chain_starts_at_document_version(v1_document):
    v2 = _v1_to_v2(v1_document)
    result = migrate_to_current(v2, migrations=FAKE_CHAIN, current_version=3)
    assert result.applied == (2,)


def test_missing_step_is_reported(v1_document):
    with pytest.raises(UnsupportedProjectVersionError, match="versão 2 não podem mais"):
        migrate_to_current(v1_document, migrations={1: _v1_to_v2}, current_version=3)


def test_future_version_is_still_rejected(valid_document):
    valid_document["format_version"] = 4
    with pytest.raises(UnsupportedProjectVersionError, match="Atualize o AceClip"):
        migrate_to_current(valid_document, migrations=FAKE_CHAIN, current_version=3)


def test_migration_failure_on_bad_data_becomes_format_error(v1_document):
    del v1_document["name"]  # _v1_to_v2 depende desse campo
    with pytest.raises(ProjectFormatError, match="versão 1 para 2"):
        migrate_to_current(v1_document, migrations=FAKE_CHAIN, current_version=3)


def test_migration_that_forgets_version_is_a_bug(v1_document):
    def broken(document):
        document["title"] = "x"
        return document

    with pytest.raises(RuntimeError, match="format_version"):
        migrate_to_current(v1_document, migrations={1: broken}, current_version=2)


def test_check_chain_accepts_contiguous_and_rejects_gaps():
    check_migration_chain(FAKE_CHAIN, current_version=3)
    check_migration_chain({}, current_version=1)
    with pytest.raises(ValueError, match="incompleta"):
        check_migration_chain({1: _v1_to_v2}, current_version=3)
    with pytest.raises(ValueError, match="incompleta"):
        check_migration_chain({1: _v1_to_v2, 3: _v2_to_v3}, current_version=3)


def test_real_migration_chain_is_complete():
    check_migration_chain(MIGRATIONS, CURRENT_FORMAT_VERSION)


@pytest.mark.parametrize(
    "fixture", sorted(FIXTURES.glob("v*_reference.aceclip")), ids=lambda p: p.name
)
def test_every_reference_version_still_opens(fixture):
    """Cada arquivo de referência de versões antigas precisa continuar abrindo."""
    loaded = JsonProjectRepository().open(fixture)
    assert loaded.project.name


def test_reference_fixture_exists_for_current_version():
    assert (FIXTURES / f"v{CURRENT_FORMAT_VERSION}_reference.aceclip").is_file()


def test_repository_reports_migration(tmp_path, valid_document):
    """Liga o repositório a um migrador simulado: arquivo 'antigo' com campo renomeado."""
    old = copy.deepcopy(valid_document)
    old["titulo_antigo"] = old.pop("name")
    path = tmp_path / "antigo.aceclip"
    path.write_text(json.dumps(old), encoding="utf-8")

    def fake_migrate(data, _path):
        document = copy.deepcopy(data)
        document["name"] = document.pop("titulo_antigo")
        return MigrationResult(document, source_version=0, applied=(0,))

    loaded = JsonProjectRepository(migrate=fake_migrate).open(path)

    assert loaded.migrated
    assert loaded.source_version == 0
    assert loaded.project.name == "Projeto"
    assert json.loads(path.read_text(encoding="utf-8")) == old, "abrir não altera o arquivo"


def test_repository_open_current_version(tmp_path, reference_project):
    repo = JsonProjectRepository()
    path = tmp_path / "p.aceclip"
    repo.save(reference_project, path)

    loaded = repo.open(path)

    assert loaded.project == reference_project
    assert (loaded.source_version, loaded.migrated) == (CURRENT_FORMAT_VERSION, False)
