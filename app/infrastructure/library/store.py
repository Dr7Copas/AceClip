"""Biblioteca no disco: ``<dados>/library/index.json`` com os caminhos dos sons do usuário
(os arquivos dele ficam onde estão) e ``<dados>/library/aceclip/`` com os efeitos gerados
pelo AceClip, criados só quando usados."""

import contextlib
import json
import logging
import os
import struct
import uuid
import wave
from pathlib import Path

from app.domain.library import (
    SAMPLE_RATE,
    BuiltinSound,
    LibraryError,
    LibraryItem,
    LibraryKind,
    Origin,
)

GENERATOR_VERSION = 1  # muda o nome dos arquivos quando a síntese mudar
INDEX_VERSION = 1

_logger = logging.getLogger(__name__)


class JsonLibraryStore:
    def __init__(self, folder: Path) -> None:
        self._folder = folder
        self._index = folder / "index.json"

    def user_items(self) -> list[LibraryItem]:
        try:
            data = json.loads(self._index.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        except (OSError, ValueError) as error:
            _logger.warning("Índice da biblioteca ilegível, ignorado: %s", error)
            return []
        items = []
        for entry in data.get("items", []) if isinstance(data, dict) else []:
            with contextlib.suppress(KeyError, TypeError, ValueError):
                items.append(
                    LibraryItem(
                        str(entry["id"]),
                        LibraryKind(entry["kind"]),
                        str(entry["name"]),
                        Path(entry["path"]),
                        Origin.USER,
                    )
                )
        return items

    def save_user_items(self, items: list[LibraryItem]) -> None:
        data = {
            "version": INDEX_VERSION,
            "items": [
                {"id": i.item_id, "kind": str(i.kind), "name": i.name, "path": str(i.path)}
                for i in items
                if i.origin is Origin.USER
            ],
        }
        try:
            self._folder.mkdir(parents=True, exist_ok=True)
            temporary = self._index.with_name(f".index.{uuid.uuid4().hex}.tmp")
            temporary.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(temporary, self._index)
        except OSError as error:
            raise LibraryError(f"Não foi possível gravar a biblioteca: {error}") from error

    def builtin_path(self, sound: BuiltinSound) -> Path:
        return self._folder / "aceclip" / f"{sound.item_id}-v{GENERATOR_VERSION}.wav"

    def ensure_builtin(self, sound: BuiltinSound) -> Path:
        target = self.builtin_path(sound)
        if target.is_file():
            return target
        samples = sound.synth()
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_name(f".{target.stem}.{uuid.uuid4().hex}.tmp")
            with wave.open(str(temporary), "wb") as out:
                out.setnchannels(2)
                out.setsampwidth(2)
                out.setframerate(SAMPLE_RATE)
                out.writeframes(
                    b"".join(struct.pack("<hh", v, v) for v in (round(s * 32767) for s in samples))
                )
            os.replace(temporary, target)
        except OSError as error:
            raise LibraryError(f"Não foi possível criar o efeito: {error}") from error
        return target
