"""Biblioteca no disco: ``<dados>/library/index.json`` com os caminhos dos sons do usuário
(os arquivos dele ficam onde estão) e ``<dados>/library/aceclip/`` com os efeitos gerados
pelo AceClip, criados só quando usados."""

import contextlib
import json
import logging
import os
import shutil
import struct
import uuid
import wave
from pathlib import Path

from app.domain.library import (
    SAMPLE_RATE,
    AssetFacts,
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
        self._not_read: set[str] = set()  # partes que a última leitura não conseguiu ler

    def user_items(self) -> list[LibraryItem]:
        items = []
        for entry in self._read("items").get("items", []):
            with contextlib.suppress(KeyError, TypeError, ValueError):
                items.append(
                    LibraryItem(
                        str(entry["id"]),
                        LibraryKind(entry["kind"]),
                        str(entry["name"]),
                        Path(entry["path"]),
                        Origin.USER,
                        **_optional(entry),
                    )
                )
        return items

    def _read(self, part: str) -> dict:
        """Um índice estragado vale como vazio, e a gravação o guarda ao lado. Um que está preso
        por outro programa também aparece vazio, mas aí nada pode ser gravado por cima."""
        self._not_read.discard(part)
        try:
            data = json.loads(self._index.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except OSError as error:
            self._not_read.add(part)
            _logger.warning("Índice da biblioteca não pôde ser lido agora: %s", error)
            return {}
        except ValueError as error:
            _logger.warning("Índice da biblioteca ilegível, ignorado: %s", error)
            return {}
        return data if isinstance(data, dict) else {}

    def favorites(self) -> frozenset[str]:
        found = self._read("favorites").get("favorites", [])
        return frozenset(map(str, found)) if isinstance(found, list) else frozenset()

    def save_favorites(self, favorites: frozenset[str]) -> None:
        self._write(self.user_items(), favorites)

    def save_user_items(self, items: list[LibraryItem]) -> None:
        self._write(items, self.favorites())

    def _write(self, items: list[LibraryItem], favorites: frozenset[str]) -> None:
        if self._not_read:  # o que não foi lido seria perdido
            raise LibraryError(
                "Outro programa está usando o arquivo da biblioteca. Nada mudou; tente de novo."
            )
        data = {
            "version": INDEX_VERSION,
            "favorites": sorted(favorites),
            "items": [
                {
                    "id": i.item_id,
                    "kind": str(i.kind),
                    "name": i.name,
                    "path": str(i.path),
                    **_filled(i),
                }
                for i in items
                if i.origin is Origin.USER
            ],
        }
        try:
            self._folder.mkdir(parents=True, exist_ok=True)
            self._keep_unreadable()
            temporary = self._index.with_name(f".index.{uuid.uuid4().hex}.tmp")
            temporary.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(temporary, self._index)
        except OSError as error:
            raise LibraryError(f"Não foi possível gravar a biblioteca: {error}") from error

    def _keep_unreadable(self) -> None:
        """Um índice estragado não é apagado pela próxima gravação: fica ao lado."""
        with contextlib.suppress(FileNotFoundError):
            data = self._index.read_bytes()  # sem permissão ou preso: não grava por cima
            try:
                valid = isinstance(json.loads(data), dict)
            except ValueError:
                valid = False
            if not valid:
                kept = self._index.with_name(f"index.ilegivel-{uuid.uuid4().hex[:8]}.json")
                os.replace(self._index, kept)
                _logger.warning("Índice ilegível da biblioteca guardado em %s", kept)

    def pack_path(self, item: LibraryItem) -> Path:
        # o nome do arquivo leva o identificador: dois pacotes podem ter "click.ogg"
        return self._folder / "pacotes" / f"{item.item_id}{item.path.suffix}"

    def pack_copy(self, item: LibraryItem) -> Path:
        target = self.pack_path(item)
        try:
            size = item.path.stat().st_size
            if target.is_file() and target.stat().st_size == size:
                return target
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_name(f".{target.stem}.{uuid.uuid4().hex}.tmp")
            shutil.copyfile(item.path, temporary)
            os.replace(temporary, target)
        except OSError as error:
            raise LibraryError(f"Não foi possível preparar “{item.name}”: {error}") from error
        return target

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


TEXTS = ("category", "author", "license", "source_url")


def _optional(entry: dict) -> dict:
    """Campos que os índices antigos não têm. Um inválido vale como ausente: não pode tirar o
    item da lista."""
    found: dict = {}
    for name in TEXTS:
        if isinstance(entry.get(name), str):
            found[name] = entry[name]
    found["attribution_required"] = entry.get("attribution_required") is True
    with contextlib.suppress(TypeError, ValueError, OverflowError):
        duration = float(entry.get("duration", 0))
        width, height = int(entry.get("width", 0)), int(entry.get("height", 0))
        if 0 <= duration < float("inf") and width >= 0 and height >= 0:
            found["facts"] = AssetFacts(duration, width, height, entry.get("has_alpha") is True)
    return found


def _filled(item: LibraryItem) -> dict:
    """Só o que está preenchido, para o índice não crescer à toa."""
    facts = item.facts
    values = {name: getattr(item, name) for name in TEXTS}
    values |= {
        "attribution_required": item.attribution_required,
        "duration": facts.duration,
        "width": facts.width,
        "height": facts.height,
        "has_alpha": facts.has_alpha,
    }
    return {name: value for name, value in values.items() if value}
