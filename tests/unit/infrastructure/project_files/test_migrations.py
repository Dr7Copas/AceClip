"""Testa o mecanismo de migração (com um registro simulado) e a migração real v1 → v2."""

import copy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.domain.captions import DEFAULT_CAPTION_STYLE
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

    assert (result.source_version, result.applied) == (1, (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11))
    assert result.document["format_version"] == 12
    assert result.document["media"] == []
    assert result.document["timeline"] == {"tracks": []}
    assert result.document["markers"] == []
    assert result.document["captions"] == []
    assert result.document["beat_corrections"] == []
    assert v1_document == original


def test_v4_to_v5_adds_no_captions_and_refuses_an_unknown_field(valid_document):
    del valid_document["captions"], valid_document["beat_corrections"]
    del valid_document["caption_style"], valid_document["overlays"]
    valid_document["format_version"] = 4
    result = migrate_to_current(valid_document)
    assert result.applied == (4, 5, 6, 7, 8, 9, 10, 11) and result.document["captions"] == []
    valid_document["captions"] = []
    with pytest.raises(ProjectFormatError, match="campo desconhecido na versão 4: captions"):
        migrate_to_current(valid_document)


def test_v5_to_v6_adds_no_corrections_and_refuses_an_unknown_field(valid_document):
    del valid_document["beat_corrections"], valid_document["caption_style"]
    del valid_document["overlays"]
    valid_document["format_version"] = 5
    result = migrate_to_current(valid_document)
    assert result.applied == (5, 6, 7, 8, 9, 10, 11) and result.document["beat_corrections"] == []
    valid_document["beat_corrections"] = []
    with pytest.raises(
        ProjectFormatError, match="campo desconhecido na versão 5: beat_corrections"
    ):
        migrate_to_current(valid_document)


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


def test_v2_to_v3_adds_neutral_values_without_touching_the_original():
    v2 = json.loads((FIXTURES / "v2_reference.aceclip").read_text(encoding="utf-8"))
    original = copy.deepcopy(v2)

    result = migrate_to_current(v2)

    assert result.applied == (2, 3, 4, 5, 6, 7, 8, 9, 10, 11)
    clip = result.document["timeline"]["tracks"][0]["clips"][0]
    assert clip["speed"] == {"numerator": 1, "denominator": 1}
    assert clip["volume"] == {"base": 100, "keyframes": []}
    assert clip["transition_out"] is None
    assert result.document["timeline"]["tracks"][0]["locked"] is False
    assert v2 == original


@pytest.mark.parametrize(
    "add",
    [
        lambda d: d.update(markers=[]),
        lambda d: d["timeline"]["tracks"][0].update(muted=True),
        lambda d: d["timeline"]["tracks"][0]["clips"][0].update(speed=2),
    ],
)
def test_v2_with_v3_fields_is_not_overwritten(add):
    v2 = json.loads((FIXTURES / "v2_reference.aceclip").read_text(encoding="utf-8"))
    add(v2)
    with pytest.raises(ProjectFormatError, match="campo desconhecido"):
        migrate_to_current(v2)


def test_v3_to_v4_adds_neutral_framing_without_touching_the_original():
    v3 = json.loads((FIXTURES / "v3_reference.aceclip").read_text(encoding="utf-8"))
    original = copy.deepcopy(v3)

    result = migrate_to_current(v3)

    assert (result.source_version, result.applied) == (3, (3, 4, 5, 6, 7, 8, 9, 10, 11))
    assert result.document["format_version"] == 12
    for track in result.document["timeline"]["tracks"]:
        for clip in track["clips"]:
            assert clip["zoom"] == {"base": 100, "keyframes": []}
            assert clip["focus_x"] == clip["focus_y"] == {"base": 500, "keyframes": []}
    assert v3 == original


def test_v3_with_v4_field_is_not_overwritten():
    v3 = json.loads((FIXTURES / "v3_reference.aceclip").read_text(encoding="utf-8"))
    v3["timeline"]["tracks"][0]["clips"][0]["zoom"] = {"base": 200, "keyframes": []}
    with pytest.raises(ProjectFormatError, match="campo desconhecido na versão 3: zoom"):
        migrate_to_current(v3)


def test_v6_to_v7_keeps_everything_and_only_bumps_the_version():
    v6 = json.loads((FIXTURES / "v6_reference.aceclip").read_text(encoding="utf-8"))
    original = copy.deepcopy(v6)
    result = migrate_to_current(v6, current_version=7)
    assert (result.source_version, result.applied) == (6, (6,))
    document = dict(result.document)
    assert {**document, "format_version": 6} == original and v6 == original


def test_v7_to_v8_adds_the_default_caption_style_and_refuses_an_unknown_field():
    v7 = json.loads((FIXTURES / "v7_reference.aceclip").read_text(encoding="utf-8"))
    result = migrate_to_current(v7)
    assert (result.source_version, result.applied) == (7, (7, 8, 9, 10, 11))
    loaded = JsonProjectRepository().open(FIXTURES / "v7_reference.aceclip").project
    assert loaded.caption_style == DEFAULT_CAPTION_STYLE
    v7["caption_style"] = {}
    with pytest.raises(ProjectFormatError, match="campo desconhecido na versão 7: caption_style"):
        migrate_to_current(v7)


def test_new_transition_kinds_are_refused_in_a_v6_file():
    v6 = json.loads((FIXTURES / "v6_reference.aceclip").read_text(encoding="utf-8"))
    clip = next(c for t in v6["timeline"]["tracks"] for c in t["clips"] if c["transition_out"])
    clip["transition_out"]["kind"] = "flash"
    from app.infrastructure.project_files.schema_v6 import ProjectDocumentV6

    with pytest.raises(ValidationError):
        ProjectDocumentV6.model_validate(v6)  # por isso a versão 7


def test_v8_to_v9_adds_no_overlays_and_keeps_the_caption_style():
    v8 = json.loads((FIXTURES / "v8_reference.aceclip").read_text(encoding="utf-8"))
    original = copy.deepcopy(v8)
    result = migrate_to_current(v8, current_version=9)
    assert (result.source_version, result.applied) == (8, (8,))
    document = dict(result.document)
    assert document.pop("overlays") == [] and document["caption_style"].pop("font_file") is None
    assert {**document, "format_version": 8} == original
    loaded = JsonProjectRepository().open(FIXTURES / "v8_reference.aceclip").project
    assert loaded.overlays == () and loaded.caption_style.font == "Impact"
    v8["overlays"] = []
    with pytest.raises(ProjectFormatError, match="campo desconhecido na versão 8"):
        migrate_to_current(v8)


def _without_v10_fields(document):
    """Tira só o que a v10 acrescenta, conferindo que é o valor neutro."""
    for source in document["media"]:
        if source["video"] is not None:
            assert source["video"].pop("still") is False
    for track in document["timeline"]["tracks"]:
        for clip in track["clips"]:
            assert clip.pop("effects") == [] and clip.pop("speed_ramp") == []
            assert clip.pop("stack") is None  # da v11
            assert clip.pop("blur_background") is False  # da v12
    assert all(caption.pop("emphasis") == [] for caption in document["captions"])
    style = document["caption_style"]
    assert style.pop("emphasis") == "#FF3D3D"
    assert [style.pop(name) for name in ("animation", "scale", "offset_y", "spacing")] == [
        "none", 100, 0, 0,
    ]  # fmt: skip
    assert (style.pop("animation_speed"), style.pop("animation_intensity")) == (100, 50)
    assert style.pop("glow") is None and style.pop("shadow") is None
    for overlay in document["overlays"]:
        assert overlay.pop("media_id") is None and overlay.pop("blend") == "normal"
        assert overlay.pop("source_in") == {"numerator": 0, "denominator": 1}
        assert overlay.pop("loop") is overlay.pop("fill") is False
    return document


def test_v9_to_v10_is_neutral_and_keeps_everything():
    v9 = json.loads((FIXTURES / "v9_reference.aceclip").read_text(encoding="utf-8"))
    original = copy.deepcopy(v9)
    result = migrate_to_current(v9)
    assert (result.source_version, result.applied) == (9, (9, 10, 11)) and v9 == original
    assert _without_v10_fields(result.document) == {**original, "format_version": 12}


@pytest.mark.parametrize(
    ("add", "name"),
    [
        (lambda d: d["media"][0]["video"].update(still=True), "still"),
        (lambda d: d["timeline"]["tracks"][0]["clips"][0].update(effects=[]), "effects"),
        (lambda d: d["caption_style"].update(glow=None), "glow"),
        (lambda d: d["overlays"][0].update(loop=True), "loop"),
    ],
)
def test_v9_with_v10_fields_is_not_overwritten(add, name):
    v9 = json.loads((FIXTURES / "v9_reference.aceclip").read_text(encoding="utf-8"))
    add(v9)
    with pytest.raises(ProjectFormatError, match=f"campo desconhecido na versão 9: {name}"):
        migrate_to_current(v9)


def test_v10_to_v11_adds_no_stack_and_refuses_the_field():
    v10 = json.loads((FIXTURES / "v10_reference.aceclip").read_text(encoding="utf-8"))
    original = copy.deepcopy(v10)
    result = migrate_to_current(v10)
    assert (result.source_version, result.applied) == (10, (10, 11)) and v10 == original
    clips = [c for t in result.document["timeline"]["tracks"] for c in t["clips"]]
    assert clips and all(clip.pop("stack") is None for clip in clips)
    assert all(clip.pop("blur_background") is False for clip in clips)
    assert result.document == {**original, "format_version": 12}
    v10["timeline"]["tracks"][0]["clips"][0]["stack"] = None
    with pytest.raises(ProjectFormatError, match="campo desconhecido na versão 10: stack"):
        migrate_to_current(v10)


def test_v11_to_v12_keeps_the_bars_and_refuses_the_field():
    v11 = json.loads((FIXTURES / "v11_reference.aceclip").read_text(encoding="utf-8"))
    original = copy.deepcopy(v11)
    result = migrate_to_current(v11)
    assert (result.source_version, result.applied) == (11, (11,)) and v11 == original
    clips = [c for t in result.document["timeline"]["tracks"] for c in t["clips"]]
    assert clips and all(clip.pop("blur_background") is False for clip in clips)
    assert result.document == {**original, "format_version": 12}
    v11["timeline"]["tracks"][0]["clips"][0]["blur_background"] = True
    with pytest.raises(ProjectFormatError, match="na versão 11: blur_background"):
        migrate_to_current(v11)
