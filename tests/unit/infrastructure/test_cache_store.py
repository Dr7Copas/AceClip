"""Cache (Etapa 7.3): o limite só apaga o que refaz rápido, os mais antigos primeiro; limpar
"só rápido" não toca transcrições e leituras; pastas, arquivos em andamento e o que está fora
do cache nunca saem."""

import os
import time

from app.infrastructure.filesystem.cache_store import FileCacheStore


def put(root, relative, size, age=0.0):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    moment = time.time() - age
    os.utime(path, (moment, moment))
    return path


def test_usage_splits_quick_and_slow(tmp_path):
    put(tmp_path, "thumbnails/a.jpg", 100)
    put(tmp_path, "preview_frames/b.png", 50)
    put(tmp_path, "transcripts/c.json", 7)
    put(tmp_path, "music/d.json", 3)
    put(tmp_path, "thumbnails/.e.0123.tmp.jpg", 1000)  # em andamento: não conta
    usage = FileCacheStore(tmp_path).usage()
    assert (usage.quick, usage.slow) == (150, 10)


def test_trim_removes_oldest_quick_files_until_under_the_limit(tmp_path):
    oldest = put(tmp_path, "waveforms/velha.peaks", 400, age=300)
    middle = put(tmp_path, "thumbnails/meio.jpg", 400, age=200)
    newest = put(tmp_path, "preview_frames/nova.png", 400, age=100)
    slow = put(tmp_path, "transcripts/falas.json", 5000, age=999)
    temp = put(tmp_path, "thumbnails/.x.abc.tmp.jpg", 400, age=999)
    freed = FileCacheStore(tmp_path, limit=900).trim()
    assert freed == 400 and not oldest.exists()
    assert middle.exists() and newest.exists() and slow.exists() and temp.exists()
    assert (tmp_path / "waveforms").is_dir()  # a pasta fica
    assert FileCacheStore(tmp_path, limit=900).trim() == 0


def test_clear_quick_keeps_slow_and_everything_empties_both(tmp_path):
    quick = put(tmp_path, "thumbnails/a.jpg", 10)
    slow = put(tmp_path, "analysis/b.json", 20)
    other = put(tmp_path.parent / f"{tmp_path.name}-dados", "models/modelo.bin", 30)
    store = FileCacheStore(tmp_path)
    assert store.clear(everything=False) == 10 and not quick.exists() and slow.exists()
    assert store.clear(everything=True) == 20 and not slow.exists()
    assert other.exists() and (tmp_path / "analysis").is_dir()


def test_a_file_that_cannot_be_deleted_is_skipped(tmp_path, monkeypatch):
    from pathlib import Path

    locked = put(tmp_path, "thumbnails/aberta.jpg", 10)
    free = put(tmp_path, "thumbnails/livre.jpg", 20)
    original = Path.unlink

    def unlink(self, *args, **kwargs):
        if self.name == locked.name:
            raise PermissionError("em uso")
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", unlink)
    assert FileCacheStore(tmp_path).clear(everything=False) == 20
    assert locked.exists() and not free.exists()


def test_missing_cache_folder_is_fine(tmp_path):
    store = FileCacheStore(tmp_path / "nao-existe")
    assert store.usage().quick == 0 and store.trim() == 0 and store.clear(True) == 0
