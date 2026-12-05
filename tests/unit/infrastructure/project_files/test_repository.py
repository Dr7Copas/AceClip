import json
import os

import pytest

from app.infrastructure.project_files import (
    MAX_PROJECT_FILE_BYTES,
    JsonProjectRepository,
    ProjectFormatError,
    ProjectNotFoundError,
    ProjectReadError,
    ProjectStorageError,
    ProjectWriteError,
)


@pytest.fixture
def repo():
    return JsonProjectRepository()


def test_save_and_load_round_trip(repo, tmp_path, reference_project):
    path = tmp_path / "meu.aceclip"
    repo.save(reference_project, path)
    loaded = repo.load(path)

    assert loaded == reference_project
    assert (loaded.name, loaded.frame_rate, loaded.resolution, loaded.modified_at) == (
        reference_project.name,
        reference_project.frame_rate,
        reference_project.resolution,
        reference_project.modified_at,
    )


def test_saved_file_matches_reference_format(repo, tmp_path, reference_project, reference_v1_path):
    """Protege o formato v1: mudar a saída exige nova versão e migração (Etapa 1.3)."""
    path = tmp_path / "ref.aceclip"
    repo.save(reference_project, path)
    assert path.read_bytes() == reference_v1_path.read_bytes().replace(b"\r\n", b"\n")


def test_reference_file_loads(repo, reference_project, reference_v1_path):
    loaded = repo.load(reference_v1_path)
    assert loaded.name == reference_project.name
    assert loaded.frame_rate == reference_project.frame_rate


def test_file_is_utf8_without_bom_and_readable(repo, tmp_path, reference_project):
    path = tmp_path / "p.aceclip"
    repo.save(reference_project, path)
    raw = path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    assert "Edição — Highlights".encode() in raw  # sem escapes ç
    assert raw.endswith(b"\n")


def test_overwrite_replaces_content_and_leaves_no_temp(repo, tmp_path, reference_project):
    path = tmp_path / "p.aceclip"
    repo.save(reference_project, path)
    reference_project.rename("Segunda versão")
    repo.save(reference_project, path)

    assert repo.load(path).name == "Segunda versão"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["p.aceclip"]


def test_failed_save_keeps_previous_file(repo, tmp_path, reference_project, monkeypatch):
    path = tmp_path / "p.aceclip"
    repo.save(reference_project, path)
    original = path.read_bytes()
    reference_project.rename("Não deve ser gravado")

    def broken_replace(_src, _dst):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "replace", broken_replace)
    with pytest.raises(ProjectWriteError, match="No space left"):
        repo.save(reference_project, path)

    assert path.read_bytes() == original
    assert sorted(p.name for p in tmp_path.iterdir()) == ["p.aceclip"]


def test_save_into_missing_folder_fails(repo, tmp_path, reference_project):
    with pytest.raises(ProjectWriteError, match="pasta não existe"):
        repo.save(reference_project, tmp_path / "nao_existe" / "p.aceclip")


def test_save_over_directory_fails(repo, tmp_path, reference_project):
    (tmp_path / "p.aceclip").mkdir()
    with pytest.raises(ProjectWriteError, match="pasta com esse nome"):
        repo.save(reference_project, tmp_path / "p.aceclip")


@pytest.mark.parametrize("name", ["p.json", "p", "p.aceclip.bak"])
def test_wrong_extension_is_rejected(repo, tmp_path, reference_project, name):
    with pytest.raises(ProjectStorageError, match=r".aceclip"):
        repo.save(reference_project, tmp_path / name)
    with pytest.raises(ProjectStorageError, match=r".aceclip"):
        repo.load(tmp_path / name)


def test_extension_is_case_insensitive(repo, tmp_path, reference_project):
    path = tmp_path / "P.ACECLIP"
    repo.save(reference_project, path)
    assert repo.load(path) == reference_project


def test_load_missing_file(repo, tmp_path):
    with pytest.raises(ProjectNotFoundError):
        repo.load(tmp_path / "x.aceclip")


def test_load_directory_is_not_found(repo, tmp_path):
    (tmp_path / "x.aceclip").mkdir()
    with pytest.raises(ProjectNotFoundError):
        repo.load(tmp_path / "x.aceclip")


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b'{"format_name": "AceClip",', "corrompido"),
        (b"", "corrompido"),
        (b"\xff\xfe\x00", "UTF-8"),
        (b"[1, 2]", "objeto JSON"),
    ],
)
def test_load_broken_files(repo, tmp_path, content, message):
    path = tmp_path / "x.aceclip"
    path.write_bytes(content)
    with pytest.raises(ProjectFormatError, match=message):
        repo.load(path)


def test_load_accepts_bom(repo, tmp_path, valid_document):
    path = tmp_path / "bom.aceclip"
    path.write_bytes(b"\xef\xbb\xbf" + json.dumps(valid_document).encode())
    assert repo.load(path).name == "Projeto"


def test_load_rejects_huge_file(repo, tmp_path):
    path = tmp_path / "grande.aceclip"
    with path.open("wb") as handle:
        handle.truncate(MAX_PROJECT_FILE_BYTES + 1)
    with pytest.raises(ProjectReadError, match="grande demais"):
        repo.load(path)


def test_errors_carry_the_path(repo, tmp_path):
    path = tmp_path / "x.aceclip"
    path.write_text("{}", encoding="utf-8")
    with pytest.raises(ProjectFormatError) as error:
        repo.load(path)
    assert error.value.path == path
