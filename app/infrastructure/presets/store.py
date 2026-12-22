"""Presets do usuário: ``<dados>/presets/<identificador>.acepreset``, um arquivo para cada."""

import logging
import re
from pathlib import Path

from app.domain.presets import Preset, PresetError, new_preset_id
from app.infrastructure.filesystem.atomic_write import atomic_write_bytes
from app.infrastructure.presets.codec import INVALID, decode, encode

EXTENSION = ".acepreset"
MAX_BYTES = 256 * 1024
_ID = re.compile(r"[0-9a-f]{32}")

_logger = logging.getLogger(__name__)


class JsonPresetStore:
    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def load(self) -> list[Preset]:
        found = []
        for path in sorted(self._folder.glob(f"*{EXTENSION}")):
            if _ID.fullmatch(path.stem) is None:
                continue
            try:
                found.append(decode(_read(path), path.stem, trusted=True))
            except PresetError as error:
                _logger.warning("Preset ignorado (%s): %s", path.name, error)
        return found

    def save(self, preset: Preset) -> None:
        path = self._path(preset.preset_id)
        try:
            self._folder.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            raise PresetError(f"Não foi possível gravar o preset: {error.strerror}") from error
        _write(path, encode(preset, portable=False))

    def delete(self, preset_id: str) -> None:
        try:
            self._path(preset_id).unlink(missing_ok=True)
        except OSError as error:
            raise PresetError(f"Não foi possível apagar o preset: {error.strerror}") from error

    def export(self, preset: Preset, target: Path) -> None:
        _write(target, encode(preset, portable=True))

    def read(self, path: Path) -> Preset:
        return decode(_read(path), new_preset_id(), trusted=False)

    def _path(self, preset_id: str) -> Path:
        if _ID.fullmatch(preset_id) is None:
            raise PresetError(f"Identificador de preset inválido: {preset_id!r}")
        return self._folder / f"{preset_id}{EXTENSION}"


def _read(path: Path) -> bytes:
    try:
        with path.open("rb") as file:
            data = file.read(MAX_BYTES + 1)
    except OSError as error:
        raise PresetError(f"Não foi possível ler o preset: {error.strerror or error}") from error
    if len(data) > MAX_BYTES:
        raise PresetError(INVALID)
    return data


def _write(path: Path, data: bytes) -> None:
    try:
        atomic_write_bytes(path, data)
    except OSError as error:
        raise PresetError(f"Não foi possível gravar o preset: {error.strerror or error}") from error
