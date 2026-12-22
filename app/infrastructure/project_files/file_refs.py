"""Arquivos do usuário citados no projeto (imagens, fontes, tabelas de cores): caminho
absoluto e, se der, relativo à pasta do projeto."""

import os
from pathlib import Path
from typing import Any

from app.infrastructure.project_files.schema_v9 import FileRefV9


def relative_path(path: Path, base_dir: Path | None) -> str | None:
    if base_dir is None:
        return None
    try:
        return Path(os.path.relpath(path, base_dir)).as_posix()
    except ValueError:  # outra unidade de disco
        return None


def file_ref(path: Path | None, base_dir: Path | None) -> dict[str, Any] | None:
    if path is None:
        return None
    return {"path": str(path), "relative_path": relative_path(path, base_dir)}


def resolve_file(document: FileRefV9 | None, base_dir: Path | None) -> Path | None:
    """O caminho gravado; se o arquivo sumiu (pasta movida junto), o relativo ao projeto."""
    if document is None:
        return None
    absolute = Path(document.path)
    if base_dir is None or document.relative_path is None or os.path.isfile(absolute):
        return absolute
    candidate = Path(os.path.normpath(base_dir / document.relative_path))
    return candidate if candidate.is_file() else absolute
