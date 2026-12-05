import pytest

from app.infrastructure.filesystem.atomic_write import REPLACE_ATTEMPTS, atomic_write_bytes


def test_writes_new_file(tmp_path):
    target = tmp_path / "a.txt"
    atomic_write_bytes(target, b"conteudo")
    assert target.read_bytes() == b"conteudo"
    assert [p.name for p in tmp_path.iterdir()] == ["a.txt"]


def test_retries_when_file_is_temporarily_locked(tmp_path):
    target = tmp_path / "a.txt"
    target.write_bytes(b"antigo")
    attempts = []

    def flaky_replace(src, dst):
        attempts.append(1)
        if len(attempts) < 3:
            raise PermissionError(13, "Acesso negado")
        import os

        os.replace(src, dst)

    atomic_write_bytes(target, b"novo", replace=flaky_replace, sleep=lambda _s: None)

    assert target.read_bytes() == b"novo"
    assert len(attempts) == 3


def test_gives_up_after_max_attempts_and_cleans_up(tmp_path):
    target = tmp_path / "a.txt"
    target.write_bytes(b"antigo")
    attempts = []

    def locked(_src, _dst):
        attempts.append(1)
        raise PermissionError(13, "Acesso negado")

    with pytest.raises(PermissionError):
        atomic_write_bytes(target, b"novo", replace=locked, sleep=lambda _s: None)

    assert len(attempts) == REPLACE_ATTEMPTS
    assert target.read_bytes() == b"antigo"
    assert [p.name for p in tmp_path.iterdir()] == ["a.txt"]


def test_missing_directory_raises(tmp_path):
    with pytest.raises(OSError):
        atomic_write_bytes(tmp_path / "nao" / "a.txt", b"x")
