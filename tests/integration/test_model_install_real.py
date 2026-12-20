"""Instala o modelo real a partir da cópia de desenvolvimento (se existir), conferindo o
SHA-256 do catálogo, por link físico numa pasta temporária: nada é baixado nem copiado."""

from pathlib import Path

import pytest

from app.domain.models import WHISPER_TURBO
from app.infrastructure.models import FileModelStore

pytestmark = pytest.mark.integration

DEV_COPY = Path(__file__).resolve().parents[2] / "models" / "whisper" / WHISPER_TURBO.file_name


def test_real_model_matches_the_catalog_and_installs_without_copying(tmp_path):
    if not DEV_COPY.is_file():
        pytest.skip("modelo do Whisper não está na pasta models/whisper")
    store = FileModelStore(tmp_path / "dados" / "models")

    path = store.install_file(WHISPER_TURBO, DEV_COPY, lambda f: None, lambda: None)

    assert path == tmp_path / "dados" / "models" / "whisper" / WHISPER_TURBO.file_name
    assert path.stat().st_ino == DEV_COPY.stat().st_ino  # mesmo arquivo: 0 MB a mais
    assert store.installed_path(WHISPER_TURBO) == path
    store.remove(WHISPER_TURBO)
    assert DEV_COPY.is_file() and not path.exists()  # remover não toca na cópia original
