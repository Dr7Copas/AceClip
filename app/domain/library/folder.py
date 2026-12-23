"""O que uma pasta tem para a Biblioteca (Etapa 9.16): cada arquivo, os dados dele e se já
existe um igual. Nada aqui entra na Biblioteca sem o usuário confirmar."""

from dataclasses import dataclass
from pathlib import Path

from app.domain.library.items import NO_FACTS, AssetFacts, LibraryKind


@dataclass(frozen=True)
class FoundAsset:
    path: Path
    kind: LibraryKind
    name: str
    folder: str  # nome da subpasta onde está (ou da pasta escolhida)
    facts: AssetFacts = NO_FACTS
    note: str = ""  # por que não vem marcado (igual a outro, mesma fonte)

    @property
    def suggested(self) -> bool:
        return not self.note


@dataclass(frozen=True)
class FolderContents:
    root: Path
    found: tuple[FoundAsset, ...] = ()
    failures: tuple[str, ...] = ()  # "nome: motivo"
    already: int = 0  # arquivos que já estão na Biblioteca (o mesmo caminho)
    unsupported: int = 0  # de tipos que a Biblioteca não usa
    unreadable: int = 0  # subpastas sem permissão
    truncated: bool = False  # passou do limite de arquivos: só os primeiros foram lidos
    license_files: tuple[str, ...] = ()  # nomes de arquivos que parecem falar da licença


def preferred_font_order(asset: FoundAsset) -> tuple[bool, str]:
    """Numa família com vários pesos, o Regular primeiro."""
    stem = asset.path.stem.casefold()
    return ("regular" not in stem, stem)
