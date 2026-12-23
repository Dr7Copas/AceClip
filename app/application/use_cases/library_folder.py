"""Lê uma pasta para a Biblioteca (em background): tipos, dados, repetidos e o que ficou de
fora. Só lê; quem guarda é ``LibraryUseCases.add_found``, depois de o usuário confirmar."""

import hashlib
import logging
import os
import stat
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field, replace
from pathlib import Path

from app.application.use_cases.library import EXTENSIONS, LibraryUseCases
from app.domain.library import (
    AssetFacts,
    FolderContents,
    FoundAsset,
    LibraryError,
    LibraryKind,
    Origin,
    preferred_font_order,
)
from app.domain.media import MediaProbeError, MediaSource
from app.domain.preferences import path_key

MAX_FILES = 3000
READERS = 4  # leituras ao mesmo tempo: cada uma é um processo curto
CHUNK = 1024 * 1024
SKIPPED_FOLDERS = frozenset({"__macosx", "$recycle.bin", "system volume information"})
SKIPPED_FILES = frozenset({"desktop.ini", "thumbs.db"})
LICENSE_WORDS = ("license", "licence", "licenca", "licença", "copying", "ofl", "credits",
                 "creditos", "créditos", "readme", "leia-me", "leiame")  # fmt: skip
LICENSE_SUFFIXES = frozenset({"", ".txt", ".md", ".pdf", ".html", ".htm", ".rtf"})
MAX_LICENSE_FILES = 5

WRONG_CONTENT = {
    LibraryKind.SOUND: "não tem som",
    LibraryKind.IMAGE: "não é uma imagem",
    LibraryKind.VIDEO: "não tem imagem em movimento",
}
Progress = Callable[[int, int, str], None]  # (lidos, total, nome)
Check = Callable[[], None]  # levanta a exceção de cancelamento

_logger = logging.getLogger(__name__)


@dataclass
class _Walk:
    files: list[tuple[Path, LibraryKind]] = field(default_factory=list)
    already: int = 0
    unsupported: int = 0
    unreadable: int = 0
    truncated: bool = False
    licenses: list[str] = field(default_factory=list)


def read_folder(
    root: Path,
    library: LibraryUseCases,
    report: Progress = lambda done, total, name: None,
    check_cancelled: Check = lambda: None,
) -> FolderContents:
    """Levanta ``LibraryError`` se a pasta não puder ser lida."""
    if not root.is_dir():
        raise LibraryError(f"Pasta não encontrada: {root}")
    items = [i for i in library.items() if i.origin is not Origin.ACECLIP]
    walk = _walk(root, {path_key(i.path) for i in items}, check_cancelled)
    read, failures = _read_all(root, walk.files, library, report, check_cancelled)
    existing = [(i.path, i.name) for i in items]
    families = {i.name for i in items if i.kind is LibraryKind.FONT}
    marked = _mark_same_family(_mark_copies(read, existing, check_cancelled), families)
    return FolderContents(
        root, tuple(marked), tuple(failures), walk.already, walk.unsupported,
        walk.unreadable, walk.truncated, tuple(walk.licenses),
    )  # fmt: skip


def _walk(root: Path, known: set[str], check: Check) -> _Walk:
    found = _Walk()
    pending = [root]
    while pending and not found.truncated:
        check()
        folder = pending.pop()
        try:
            with os.scandir(folder) as entries:
                listed = sorted(entries, key=lambda entry: entry.name.casefold())
        except OSError as error:
            _logger.warning("Subpasta não lida: %s (%s)", folder, error)
            if folder == root:
                raise LibraryError(f"Não foi possível ler a pasta: {error.strerror}") from error
            found.unreadable += 1
            continue
        below = []
        for entry in listed:
            if _hidden(entry):
                continue
            if entry.is_dir(follow_symlinks=False):
                if entry.name.casefold() not in SKIPPED_FOLDERS:
                    below.append(Path(entry.path))
            elif not _take(found, Path(entry.path), known):
                break
        pending.extend(reversed(below))  # na ordem em que aparecem na pasta
    return found


def _hidden(entry: os.DirEntry) -> bool:
    """Também atalhos de pasta: um que aponta para cima nunca terminaria."""
    if entry.name.startswith(".") or entry.name.casefold() in SKIPPED_FILES:
        return True
    try:
        attributes = entry.stat(follow_symlinks=False).st_file_attributes
    except (OSError, AttributeError):
        attributes = 0
    return (
        entry.is_symlink() or entry.is_junction() or bool(attributes & stat.FILE_ATTRIBUTE_HIDDEN)
    )


def _take(found: _Walk, path: Path, known: set[str]) -> bool:
    """``False`` ao passar do limite, que só conta os novos: lendo a pasta de novo depois de
    adicionar, vêm os seguintes."""
    suffix = path.suffix.lower()
    kind = next((k for k, extensions in EXTENSIONS.items() if suffix in extensions), None)
    if kind is not None and path_key(path) in known:
        found.already += 1
    elif kind is not None:
        if len(found.files) >= MAX_FILES:
            found.truncated = True
            return False
        found.files.append((path, kind))
    elif suffix in LICENSE_SUFFIXES and any(w in path.stem.casefold() for w in LICENSE_WORDS):
        if len(found.licenses) < MAX_LICENSE_FILES and path.name not in found.licenses:
            found.licenses.append(path.name)
    else:
        found.unsupported += 1
    return True


def _read_all(
    root: Path, files, library: LibraryUseCases, report: Progress, check: Check
) -> tuple[list[FoundAsset], list[str]]:
    """Um arquivo com problema não impede os outros."""
    results: dict[int, FoundAsset] = {}
    failures: dict[int, str] = {}
    with ThreadPoolExecutor(READERS, thread_name_prefix="biblioteca") as pool:
        jobs = {
            pool.submit(_read_one, root, path, kind, library, check): number
            for number, (path, kind) in enumerate(files)
        }
        try:
            for done, job in enumerate(as_completed(jobs), 1):
                check()
                number = jobs[job]
                name = files[number][0].name
                try:
                    results[number] = job.result()
                except LibraryError as error:
                    text = str(error)
                    failures[number] = text if text.startswith(name) else f"{name}: {text}"
                except MediaProbeError as error:
                    failures[number] = f"{name}: {error.message}"
                except Exception:
                    check()  # cancelado no meio da leitura
                    _logger.exception("Falha inesperada ao ler %s", files[number][0])
                    failures[number] = f"{name}: erro inesperado (veja o log)"
                report(done, len(files), name)
        except BaseException:
            pool.shutdown(wait=False, cancel_futures=True)
            raise
    return [results[n] for n in sorted(results)], [failures[n] for n in sorted(failures)]


def _read_one(
    root: Path, path: Path, kind: LibraryKind, library: LibraryUseCases, check: Check
) -> FoundAsset:
    check()
    found = FoundAsset(path, kind, library.name_of(path, kind), path.parent.name or str(root))
    if kind is LibraryKind.FONT or library.prober is None:
        return found
    source, has_alpha = library.prober.probe_asset(path, check)
    return replace(found, facts=_facts(source, kind, has_alpha))


def _facts(source: MediaSource, kind: LibraryKind, has_alpha: bool) -> AssetFacts:
    """A extensão escolhe o tipo; o conteúdo confirma."""
    info = source.info
    right = {
        LibraryKind.SOUND: info.has_audio,
        LibraryKind.IMAGE: info.is_photo,
        LibraryKind.VIDEO: info.has_video and not info.is_photo,
    }[kind]
    if not right:
        raise LibraryError(WRONG_CONTENT[kind])
    if kind is LibraryKind.SOUND:
        return AssetFacts(float(info.duration))
    width, height = info.video.display_size
    duration = 0.0 if info.is_photo else float(info.duration)
    return AssetFacts(duration, width, height, has_alpha)


def _mark_copies(
    read: list[FoundAsset], existing: list[tuple[Path, str]], check: Check
) -> Iterator[FoundAsset]:
    """Conteúdo idêntico ao de um da Biblioteca, ou ao de um anterior da mesma pasta. Só
    arquivos do mesmo tamanho são lidos por inteiro."""
    sizes: dict[int, list[tuple[Path, str]]] = {}
    for path, name in existing:
        size = _size(path)
        if size:
            sizes.setdefault(size, []).append((path, f"igual a “{name}”, da Biblioteca"))
    digests: dict[Path, bytes | None] = {}

    def digest(path: Path) -> bytes | None:
        if path not in digests:
            digests[path] = _digest(path, check)
        return digests[path]

    for asset in read:
        check()
        size = _size(asset.path)
        same_size = sizes.setdefault(size, [])
        mine = digest(asset.path) if same_size else None
        note = next((n for p, n in same_size if mine is not None and digest(p) == mine), "")
        if not note:
            same_size.append((asset.path, f"igual a {asset.path.name}, desta pasta"))
        yield replace(asset, note=note)


def _mark_same_family(assets: Iterator[FoundAsset], families: set[str]) -> list[FoundAsset]:
    """As legendas procuram a fonte pela família: dois pesos dela seriam o mesmo nome."""
    listed = list(assets)
    chosen: dict[str, FoundAsset] = {}
    for font in sorted(
        (a for a in listed if a.kind is LibraryKind.FONT and a.suggested), key=preferred_font_order
    ):
        chosen.setdefault(font.name, font)
    marked = []
    for asset in listed:
        if asset.kind is LibraryKind.FONT and asset.suggested:
            if asset.name in families:
                asset = replace(asset, note="a Biblioteca já tem essa família")
            elif chosen[asset.name] is not asset:
                other = chosen[asset.name].path.name
                asset = replace(asset, note=f"mesma família de {other}")
        marked.append(asset)
    return marked


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _digest(path: Path, check: Check) -> bytes | None:
    result = hashlib.sha256()
    try:
        with path.open("rb") as file:
            while data := file.read(CHUNK):
                check()
                result.update(data)
    except OSError:
        return None
    return result.digest()
