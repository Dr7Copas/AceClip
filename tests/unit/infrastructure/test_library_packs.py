"""Recursos de terceiros que vêm com o AceClip: o manifesto é a prova de cada licença, e só o
que está aprovado e no lugar aparece na biblioteca."""

import hashlib
import json

import pytest

from app.application.use_cases import LibraryUseCases
from app.core.bootstrap import library_folder
from app.domain.library import LibraryError, LibraryKind, Origin, filter_items
from app.infrastructure.fonts import font_family
from app.infrastructure.library import JsonLibraryStore, ManifestPacks

FIELDS = {
    "id", "name", "category", "format", "source_url", "author", "license", "license_url",
    "commercial_use", "redistribution_allowed", "modification_allowed", "attribution_required",
    "attribution_text", "integration_status", "file_hash",
}  # fmt: skip
LICENSES = {"CC0-1.0", "CC-BY-4.0", "OFL-1.1", "Apache-2.0"}


@pytest.fixture(scope="module")
def assets():
    text = (library_folder() / "asset_manifest.json").read_text(encoding="utf-8")
    return json.loads(text)["assets"]


def test_every_bundled_file_is_registered_approved_and_unchanged(assets):
    folder = library_folder()
    for asset in assets:
        assert set(asset) >= FIELDS, asset["id"]
        assert asset["license"] in LICENSES
        credit = asset["license"] == "CC-BY-4.0"
        assert asset["attribution_required"] is credit
        status = "APPROVED_WITH_ATTRIBUTION" if credit else "APPROVED"
        assert asset["integration_status"] == status
        assert asset["commercial_use"] and asset["redistribution_allowed"]
        assert asset["source_url"].startswith("https://") and asset["author"]
        digest = hashlib.sha256((folder / asset["file"]).read_bytes()).hexdigest()
        assert asset["file_hash"] == f"sha256:{digest}", asset["id"]
    for unique in ("id", "file", "file_hash", "name"):
        values = [asset[unique] for asset in assets]
        assert len(set(values)) == len(values), unique
    on_disk = {
        p.relative_to(folder).as_posix()
        for name in ("sounds", "images", "fonts", "videos")
        for p in (folder / name).rglob("*")
        if p.is_file()
    }
    samples = {asset["sample"] for asset in assets if "sample" in asset}
    assert on_disk == {asset["file"] for asset in assets} | samples  # nada sem registro
    videos = [asset for asset in assets if asset["kind"] == "video"]
    assert len(videos) == len(samples) == 11


def test_fonts_are_named_by_family_and_bring_their_licence(assets):
    fonts = [asset for asset in assets if asset["kind"] == "fonte"]
    assert len(fonts) == 7
    for asset in fonts:
        path = library_folder() / asset["file"]
        assert font_family(path) == asset["name"]
        assert (library_folder() / "licenses" / f"{path.stem}-LICENSE.txt").is_file()


def write_manifest(folder, *assets):
    folder.mkdir(exist_ok=True)
    (folder / "asset_manifest.json").write_text(json.dumps({"assets": assets}), encoding="utf-8")


def asset(folder, name, **changes):
    (folder / f"{name}.ogg").write_bytes(name.encode())
    return {
        "id": name, "kind": "som", "name": name, "file": f"{name}.ogg", "category": "Teste",
        "author": "Alguém", "license": "CC0-1.0", "source_url": "https://exemplo.test",
        "attribution_required": False, "integration_status": "APPROVED",
    } | changes  # fmt: skip


def test_only_approved_and_present_items_enter(tmp_path):
    folder = tmp_path / "pacotes"
    folder.mkdir()
    write_manifest(
        folder,
        asset(folder, "bom"),
        asset(folder, "credito", integration_status="APPROVED_WITH_ATTRIBUTION"),
        asset(folder, "so_usuario", integration_status="USER_IMPORT_ONLY"),
        asset(folder, "recusado", integration_status="REJECTED"),
        asset(folder, "sumiu", file="nao_existe.ogg"),
        asset(folder, "tipo", kind="holograma"),
        {"id": "incompleto"},
        "nem é um registro",
    )
    assert [i.item_id for i in ManifestPacks(folder).items()] == ["bom", "credito"]


@pytest.mark.parametrize("text", [None, "{quebrado", "[]", "{}"])
def test_without_a_readable_manifest_the_rest_still_works(tmp_path, text):
    if text is not None:
        (tmp_path / "asset_manifest.json").write_text(text, encoding="utf-8")
    packs = ManifestPacks(tmp_path)
    assert packs.items() == []
    library = LibraryUseCases(JsonLibraryStore(tmp_path / "lib"), packs=packs)
    assert library.items()


def test_using_an_item_copies_it_out_of_the_program_folder(tmp_path):
    folder = tmp_path / "pacotes"
    folder.mkdir()
    write_manifest(folder, asset(folder, "bom"))
    library = LibraryUseCases(JsonLibraryStore(tmp_path / "lib"), packs=ManifestPacks(folder))
    item = library.items()[-1]
    assert item.origin is Origin.PACK and not item.removable and not (tmp_path / "lib").exists()
    copy = library.file_for(item)
    assert copy.read_bytes() == b"bom" and tmp_path / "lib" in copy.parents
    stamp = copy.stat().st_mtime_ns
    assert library.file_for(item) == copy and copy.stat().st_mtime_ns == stamp
    assert [p.name for p in copy.parent.iterdir()] == [copy.name]  # sem temporários
    copy.unlink()
    (folder / "bom.ogg").unlink()
    with pytest.raises(LibraryError, match="bom"):
        library.file_for(item)


def test_favorites_survive_reopening_and_leave_with_the_item(tmp_path):
    mine = tmp_path / "meu.wav"
    mine.write_bytes(b"RIFF")
    library = LibraryUseCases(JsonLibraryStore(tmp_path / "lib"))
    (item,), _ = library.add([mine])
    assert library.toggle_favorite(item.item_id) and library.toggle_favorite("aceclip-impacto")
    reopened = LibraryUseCases(JsonLibraryStore(tmp_path / "lib"))
    assert reopened.favorites() == {item.item_id, "aceclip-impacto"}
    assert reopened.items()[-1].path == mine  # os itens continuam lá
    reopened.remove(item.item_id)
    assert reopened.favorites() == {"aceclip-impacto"}
    assert not reopened.toggle_favorite("aceclip-impacto") and not reopened.favorites()


def test_search_ignores_accents_and_combines_with_category_and_favorites():
    items = ManifestPacks(library_folder()).items()
    found = [i for i in filter_items(items, "explosao") if i.kind is LibraryKind.SOUND]
    assert len(found) == 3 and {i.category for i in found} == {"Combate"}
    assert filter_items(items, "EXPLOSÃO 2") == [found[1]]
    assert filter_items(items, "explosao", "Interface") == []
    assert filter_items(items, "", None, frozenset({found[0].item_id})) == [found[0]]
    assert {i.author for i in filter_items(items, "wyzowl whoosh")} == {"Wyzowl"}
    assert {i.kind for i in items} == set(LibraryKind)
