"""Conferência de uma tabela de cores ``.cube`` (formato público da Adobe/IRIDAS): só o que o
AceClip usa, uma tabela 3D completa. Trabalha no texto; quem lê o arquivo é outra camada."""

import math

from app.domain.errors import DomainValidationError

MAX_CUBE_SIZE = 129  # as comuns têm 17, 33 ou 65; 129 já são 2 milhões de linhas
_MARKS = ("TITLE", "DOMAIN_MIN", "DOMAIN_MAX", "LUT_3D_INPUT_RANGE")


def check_cube(text: str) -> int:
    """Devolve o tamanho da tabela; ``DomainValidationError`` se não servir."""
    size = rows = 0
    for number, line in enumerate(text.lstrip("\ufeff").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        word, *rest = line.split()
        if word == "LUT_1D_SIZE":
            raise DomainValidationError(
                "Esta tabela é 1D (só curvas); o AceClip usa tabelas .cube 3D."
            )
        if word == "LUT_3D_SIZE":
            size = int(rest[0]) if len(rest) == 1 and rest[0].isdecimal() else 0
            if not 2 <= size <= MAX_CUBE_SIZE:
                raise DomainValidationError(
                    f"Tabela de cores com tamanho inválido (de 2 a {MAX_CUBE_SIZE})."
                )
        elif word not in _MARKS:
            try:
                values = [float(value) for value in (word, *rest)]
            except ValueError:
                values = []
            if len(values) != 3 or not all(math.isfinite(value) for value in values):
                raise DomainValidationError(f"Tabela de cores inválida na linha {number}.")
            rows += 1
    if not size:
        raise DomainValidationError("O arquivo não é uma tabela de cores .cube 3D.")
    if rows != size**3:
        raise DomainValidationError(
            f"Tabela de cores incompleta: {rows} de {size**3} cores no arquivo."
        )
    return size
