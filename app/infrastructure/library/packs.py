"""Recursos de terceiros que vêm com o AceClip: ``resources/library/asset_manifest.json``.

Só entram na biblioteca os registros aprovados para redistribuição (``APPROVED`` ou
``APPROVED_WITH_ATTRIBUTION``) cujo arquivo existe."""

import json
import logging
from pathlib import Path

from app.domain.library import LibraryItem, LibraryKind, Origin

MANIFEST = "asset_manifest.json"
APPROVED = frozenset({"APPROVED", "APPROVED_WITH_ATTRIBUTION"})

_logger = logging.getLogger(__name__)


class ManifestPacks:
    def __init__(self, folder: Path) -> None:
        self._folder = folder
        self._items: list[LibraryItem] | None = None

    def items(self) -> list[LibraryItem]:
        if self._items is None:  # não muda com o programa aberto
            self._items = self._load()
        return list(self._items)

    def _load(self) -> list[LibraryItem]:
        try:
            assets = json.loads((self._folder / MANIFEST).read_text(encoding="utf-8"))["assets"]
        except (OSError, ValueError, KeyError, TypeError) as error:
            _logger.warning("Manifesto de recursos indisponível: %s", error)
            return []
        items = []
        for asset in assets:
            try:
                item = self._item(asset)
            except (KeyError, TypeError, ValueError) as error:
                _logger.warning("Recurso ignorado no manifesto: %r", error)
                continue
            if asset.get("integration_status") in APPROVED and item.path.is_file():
                items.append(item)
        return items

    def _item(self, asset: dict) -> LibraryItem:
        return LibraryItem(
            str(asset["id"]),
            LibraryKind(asset["kind"]),
            str(asset["name"]),
            self._folder / asset["file"],
            Origin.PACK,
            category=str(asset["category"]),
            author=str(asset["author"]),
            license=str(asset["license"]),
            source_url=str(asset["source_url"]),
            attribution_required=bool(asset["attribution_required"]),
            keywords=(str(asset.get("original_name", "")), *map(str, asset.get("keywords", ()))),
            sample=self._folder / asset["sample"] if asset.get("sample") else None,
            sync_seconds=max(0.0, float(asset.get("sync_seconds") or 0)),
        )
