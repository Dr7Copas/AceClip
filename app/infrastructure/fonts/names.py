"""Nome da família de um arquivo de fonte (.ttf/.otf), lido da tabela ``name``: é o nome
que o libass procura nas fontes da pasta ``fontsdir``."""

import struct
from pathlib import Path

from app.domain.library import LibraryError

FAMILY = 1  # nameID 1: família
TYPOGRAPHIC_FAMILY = 16  # quando existe, é a família sem o peso ("Roboto", não "Roboto Bold")
MAX_FONT_BYTES = 64 * 1024 * 1024


class FontFileError(LibraryError):
    """Arquivo que não é uma fonte TrueType/OpenType legível (mensagem para o usuário)."""


def font_family(path: Path) -> str:
    try:
        if path.stat().st_size > MAX_FONT_BYTES:
            raise FontFileError(f"{path.name}: arquivo grande demais para uma fonte")
        data = path.read_bytes()
    except OSError as error:
        raise FontFileError(f"{path.name}: não foi possível ler o arquivo") from error
    try:
        return _family(data)
    except (struct.error, ValueError, UnicodeDecodeError) as error:
        raise FontFileError(f"{path.name}: não é uma fonte TrueType ou OpenType") from error


def _family(data: bytes) -> str:
    tag = data[:4]
    if tag not in (b"\x00\x01\x00\x00", b"OTTO", b"true"):
        raise ValueError("assinatura desconhecida")
    (count,) = struct.unpack_from(">H", data, 4)
    for index in range(count):
        name, _checksum, offset, _length = struct.unpack_from(">4sIII", data, 12 + 16 * index)
        if name == b"name":
            return _from_name_table(data, offset)
    raise ValueError("sem tabela name")


def _from_name_table(data: bytes, table: int) -> str:
    _format, count, strings = struct.unpack_from(">HHH", data, table)
    found: dict[tuple[int, int], str] = {}
    for index in range(count):
        platform, _encoding, language, name_id, length, offset = struct.unpack_from(
            ">HHHHHH", data, table + 6 + 12 * index
        )
        if name_id not in (FAMILY, TYPOGRAPHIC_FAMILY):
            continue
        raw = data[table + strings + offset : table + strings + offset + length]
        if platform == 3:  # Windows, UTF-16BE; inglês (EUA) primeiro
            text = raw.decode("utf-16-be")
            priority = 0 if language == 0x409 else 1
        elif platform == 1:  # Mac, Roman
            text, priority = raw.decode("latin-1"), 2
        else:
            continue
        key = (name_id, priority)
        if text.strip() and key not in found:
            found[key] = text.strip()
    for name_id in (FAMILY,):  # o libass procura pela família (nameID 1)
        for priority in (0, 1, 2):
            if (name_id, priority) in found:
                return found[(name_id, priority)]
    raise ValueError("sem nome de família")
