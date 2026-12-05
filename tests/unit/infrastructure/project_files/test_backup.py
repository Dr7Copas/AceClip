import pytest

from app.infrastructure.project_files import (
    JsonProjectRepository,
    ProjectNotFoundError,
    ProjectWriteError,
)
from app.infrastructure.project_files.repository import MAX_BACKUP_ATTEMPTS


@pytest.fixture
def saved(tmp_path, reference_project):
    repo = JsonProjectRepository()
    path = tmp_path / "meu.aceclip"
    repo.save(reference_project, path)
    return repo, path


def test_backup_copies_bytes_with_version_in_name(saved):
    repo, path = saved
    backup = repo.backup(path, 1)

    assert backup.name == "meu.v1-backup.aceclip"
    assert backup.read_bytes() == path.read_bytes()


def test_backup_never_overwrites_previous_backup(saved):
    repo, path = saved
    first = repo.backup(path, 1)
    first.write_bytes(b"backup antigo")

    second = repo.backup(path, 1)

    assert second.name == "meu.v1-backup-2.aceclip"
    assert first.read_bytes() == b"backup antigo"


def test_backup_gives_up_after_limit(saved):
    repo, path = saved
    for _ in range(MAX_BACKUP_ATTEMPTS):
        repo.backup(path, 1)
    with pytest.raises(ProjectWriteError, match="Backups demais"):
        repo.backup(path, 1)


def test_backup_of_missing_file(tmp_path):
    with pytest.raises(ProjectNotFoundError):
        JsonProjectRepository().backup(tmp_path / "x.aceclip", 1)
