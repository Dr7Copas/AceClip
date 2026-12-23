"""Biblioteca: efeitos sonoros e fontes (os do AceClip, os de terceiros que vêm com ele e os
do usuário), imagens e vídeos para pôr por cima. Nada é gerado, importado ou posto no projeto
sozinho: cada ação vem de um clique do usuário."""

import uuid
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import replace
from pathlib import Path

from app.application.ports.library_store import AssetPacks, AssetProber, LibraryStore
from app.domain.library import (
    AUDIO_EXTENSIONS,
    BUILTIN_SOUNDS,
    FONT_EXTENSIONS,
    VIDEO_EXTENSIONS,
    AssetDetails,
    FoundAsset,
    LibraryError,
    LibraryItem,
    LibraryKind,
    Origin,
)
from app.domain.media import MediaSource
from app.domain.overlays import IMAGE_EXTENSIONS
from app.domain.preferences import path_key
from app.domain.project import AceClipProject

NOT_ACCEPTED = {
    LibraryKind.SOUND: "não é um arquivo de som aceito",
    LibraryKind.IMAGE: "use PNG, JPG ou WebP",
    LibraryKind.VIDEO: "use MP4, MOV, WebM, MKV, AVI ou M4V",
    LibraryKind.FONT: "use uma fonte .ttf ou .otf",
}
EXTENSIONS = {
    LibraryKind.SOUND: AUDIO_EXTENSIONS,
    LibraryKind.IMAGE: IMAGE_EXTENSIONS,
    LibraryKind.VIDEO: VIDEO_EXTENSIONS,
    LibraryKind.FONT: FONT_EXTENSIONS,
}
NOT_AUDIO = NOT_ACCEPTED[LibraryKind.SOUND]
OWN_CATEGORY = "AceClip"
USER_CATEGORY = "Meus arquivos"
ALREADY = "já está na biblioteca"
GONE = "O arquivo não está mais em: {path}"


def media_at(project: AceClipProject, path: Path) -> MediaSource | None:
    """A mídia importada desse arquivo (com outra grafia de caminho inclusive)."""
    wanted = path_key(path)
    return next((s for s in project.media if path_key(s.path) == wanted), None)


class LibraryUseCases:
    def __init__(
        self,
        store: LibraryStore | None,
        unavailable_reason: str | None = None,
        *,
        font_family: Callable[[Path], str] | None = None,  # levanta LibraryError
        packs: AssetPacks | None = None,
        prober: AssetProber | None = None,
    ):
        self._store = store
        self._packs = packs
        self._reason = unavailable_reason or "Biblioteca indisponível."
        self._font_family = font_family
        self.prober = prober

    @property
    def available(self) -> bool:
        return self._store is not None

    @property
    def unavailable_reason(self) -> str | None:
        return None if self.available else self._reason

    def items(self, kind: LibraryKind | None = None) -> list[LibraryItem]:
        """Os efeitos do AceClip primeiro, depois os do usuário, na ordem em que entraram, e os
        pacotes que vêm com o AceClip; só os do tipo pedido, se houver."""
        if self._store is None:
            return []
        if kind is not None:
            return [item for item in self.items() if item.kind is kind]
        builtin = [
            LibraryItem(s.item_id, LibraryKind.SOUND, s.name, self._store.builtin_path(s),
                        Origin.ACECLIP, category=OWN_CATEGORY, sync_seconds=s.sync_seconds)
            for s in BUILTIN_SOUNDS
        ]  # fmt: skip
        packs = self._packs.items() if self._packs is not None else []
        mine = [
            i if i.category else replace(i, category=USER_CATEGORY)
            for i in self._store.user_items()
        ]
        return builtin + mine + packs

    def favorites(self) -> frozenset[str]:
        return frozenset() if self._store is None else self._store.favorites()

    def toggle_favorite(self, item_id: str) -> bool:
        """Marca ou desmarca; devolve se ficou marcado. Levanta ``LibraryError``."""
        store = self._require()
        current = store.favorites()
        store.save_favorites(current ^ {item_id})
        return item_id not in current

    def missing(self, item: LibraryItem) -> bool:
        """Um som do usuário que saiu do lugar (os do AceClip são gerados ao usar)."""
        return item.origin is Origin.USER and not item.path.is_file()

    def add(
        self, paths: list[Path], kind: LibraryKind = LibraryKind.SOUND
    ) -> tuple[list[LibraryItem], list[str]]:
        """Guarda os caminhos dos arquivos escolhidos. Devolve (adicionados, recusados com o
        motivo). Levanta ``LibraryError`` se não der para gravar."""
        store = self._require()
        current = store.user_items()
        known = {path_key(i.path) for i in current}
        added, refused = [], []
        for path in paths:
            if path.suffix.lower() not in EXTENSIONS[kind]:
                refused.append(f"{path.name}: {NOT_ACCEPTED[kind]}")
            elif not path.is_file():
                refused.append(f"{path.name}: arquivo não encontrado")
            elif path_key(path) in known:
                refused.append(f"{path.name}: {ALREADY}")
            else:
                try:
                    name = self.name_of(path, kind)
                except LibraryError as error:
                    refused.append(str(error))
                    continue
                item = LibraryItem(f"seu-{uuid.uuid4().hex[:12]}", kind, name, path, Origin.USER)
                added.append(item)
                known.add(path_key(path))
        if added:
            store.save_user_items(current + added)
        return added, refused

    def remove(self, item_id: str) -> bool:
        """Tira um item do usuário da lista; o arquivo dele não é apagado."""
        return self.remove_many({item_id}) == 1

    def remove_many(self, item_ids: Collection[str]) -> int:
        store = self._require()
        current = store.user_items()
        gone = {i.item_id for i in current if i.item_id in item_ids}
        if gone:
            store.save_user_items([i for i in current if i.item_id not in gone])
            favorites = store.favorites()
            if favorites & gone:
                store.save_favorites(favorites - gone)
        return len(gone)

    def add_found(
        self, files: Sequence[FoundAsset], details: AssetDetails
    ) -> tuple[list[LibraryItem], list[str]]:
        """Os arquivos escolhidos de uma pasta, numa gravação só. Sem categoria informada, vale
        o nome da subpasta de cada um. Devolve (adicionados, recusados com o motivo)."""
        store = self._require()
        current = store.user_items()
        known = {path_key(i.path) for i in current}
        added, refused = [], []
        for asset in files:
            if not asset.path.is_file():  # mudou depois da leitura
                refused.append(f"{asset.path.name}: arquivo não encontrado")
                continue
            if path_key(asset.path) in known:
                refused.append(f"{asset.path.name}: {ALREADY}")
                continue
            known.add(path_key(asset.path))
            values = replace(details, category=details.category or asset.folder)
            added.append(
                LibraryItem(f"seu-{uuid.uuid4().hex[:12]}", asset.kind, asset.name, asset.path,
                            Origin.USER, facts=asset.facts, **vars(values))
            )  # fmt: skip
        if added:
            store.save_user_items(current + added)
        return added, refused

    def edit(self, item_ids: Collection[str], changes: Mapping[str, object]) -> int:
        """Troca só os campos de ``AssetDetails`` que vierem, nos itens do usuário."""
        store = self._require()
        current = store.user_items()
        edited = [replace(i, **changes) if i.item_id in item_ids else i for i in current]
        if edited != current:
            store.save_user_items(edited)
        return sum(new != old for new, old in zip(edited, current, strict=True))

    def file_for(self, item: LibraryItem) -> Path:
        """O arquivo para ouvir ou usar no projeto (gera o efeito do AceClip na primeira vez).
        Levanta ``LibraryError`` com mensagem pronta."""
        store = self._require()
        if item.origin is Origin.ACECLIP:
            sound = next((s for s in BUILTIN_SOUNDS if s.item_id == item.item_id), None)
            if sound is None:
                raise LibraryError("Efeito desconhecido.")
            return store.ensure_builtin(sound)
        if item.origin is Origin.PACK:
            return store.pack_copy(item)
        if not item.path.is_file():
            raise LibraryError(GONE.format(path=item.path))
        return item.path

    def known_path(self, item: LibraryItem) -> Path | None:
        """Onde o projeto encontra esse item, sem criar nada no disco."""
        if self._store is None:
            return None
        return self._store.pack_path(item) if item.origin is Origin.PACK else item.path

    def name_of(self, path: Path, kind: LibraryKind) -> str:
        """Fonte: a família lida do arquivo (é o nome que o libass procura)."""
        if kind is not LibraryKind.FONT:
            return path.stem
        if self._font_family is None:
            raise LibraryError(f"{path.name}: não dá para ler fontes nesta instalação")
        return self._font_family(path)

    def _require(self) -> LibraryStore:
        if self._store is None:
            raise LibraryError(self._reason)
        return self._store
