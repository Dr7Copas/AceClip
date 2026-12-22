"""Escolher uma tabela de cores: o arquivo do usuário fica onde está; aqui só se confere."""

from pathlib import Path

from app.domain.errors import DomainValidationError
from app.domain.timeline.cube import check_cube
from app.domain.timeline.effects import LUT_EXTENSION

MAX_LUT_BYTES = 128 * 1024**2


def check_lut_file(path: Path) -> None:
    """``DomainValidationError`` com o motivo, pronto para o usuário."""
    if path.suffix.lower() != LUT_EXTENSION:
        raise DomainValidationError(f"{path.name}: use um arquivo .cube.")
    try:
        if path.stat().st_size > MAX_LUT_BYTES:
            raise DomainValidationError(f"{path.name}: arquivo grande demais.")
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as error:
        raise DomainValidationError(f"{path.name}: não foi possível ler o arquivo.") from error
    try:
        check_cube(text)
    except DomainValidationError as error:
        raise DomainValidationError(f"{path.name}: {error}") from error
