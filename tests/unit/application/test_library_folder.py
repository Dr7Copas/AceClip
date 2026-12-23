"""Ler uma pasta para a Biblioteca (9.16): tipos, repetidos, o que fica de fora, e nada
guardado sem confirmação."""

import subprocess
from dataclasses import replace

import pytest
from tests.conftest import FakeProber

from app.application.use_cases import LibraryUseCases, library_folder
from app.application.use_cases.library_folder import read_folder
from app.domain.library import AssetDetails, AssetFacts, LibraryError, LibraryKind
from app.infrastructure.library import JsonLibraryStore


class Prober(FakeProber):
    def probe_asset(self, path, check_cancelled=None):
        source = self.probe(path, check_cancelled)
        if path.suffix == ".wav":
            source = replace(source, info=replace(source.info, video=None, duration=2))
        return source, "alfa" in path.name


def family(path):
    if "ruim" in path.name:
        raise LibraryError(f"{path.name}: não é uma fonte TrueType ou OpenType")
    return path.stem.split("-")[0]


@pytest.fixture
def library(tmp_path):
    store = JsonLibraryStore(tmp_path / "dados")
    return LibraryUseCases(store, font_family=family, prober=Prober())


@pytest.fixture
def root(tmp_path):
    folder = tmp_path / "Pacote"
    folder.mkdir()
    return folder


def write(root, name, data=None):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(name.encode() if data is None else data)
    return path


def names(contents, suggested=None):
    return [a.path.name for a in contents.found if suggested in (None, a.suggested)]


def test_types_facts_and_what_stays_out(library, root):
    for name in ("Sons/tiro.wav", "Sons/ruim.wav", "Arte/fogo_alfa.png", "anim.mp4", "leia.docx",
                 "LICENSE.txt", ".oculto.wav", "__MACOSX/x.wav", "Sons/desktop.ini",
                 "Sons/mudo.mp3", "Arte/foto.mp4.jpg"):  # fmt: skip
        write(root, name)
    found = read_folder(root, library)
    facts = {a.path.name: (a.kind, a.folder, a.facts) for a in found.found}
    assert facts["tiro.wav"] == (LibraryKind.SOUND, "Sons", AssetFacts(2.0))
    assert facts["fogo_alfa.png"] == (LibraryKind.IMAGE, "Arte", AssetFacts(0, 4000, 3000, True))
    assert facts["anim.mp4"][:2] == (LibraryKind.VIDEO, "Pacote") and facts["anim.mp4"][2].width
    assert "ruim.wav" not in facts and found.failures == ("ruim.wav: Arquivo corrompido.",)
    assert found.unsupported == 1 and found.license_files == ("LICENSE.txt",)
    assert not any("oculto" in n or n == "x.wav" for n in facts)
    assert library.items(LibraryKind.IMAGE) == []  # só leu


def test_the_content_confirms_the_type(library, root, monkeypatch):
    write(root, "so_som.mp4")
    write(root, "video.png")
    probe = library.prober.probe

    def swapped(path, check=None):
        return probe(path.with_suffix(".mp3" if path.suffix == ".mp4" else ".mp4"), check)

    monkeypatch.setattr(library.prober, "probe", swapped)
    found = read_folder(root, library)
    assert found.found == ()
    assert found.failures == (
        "so_som.mp4: não tem imagem em movimento", "video.png: não é uma imagem",
    )  # fmt: skip


def test_copies_are_marked_not_hidden(library, root, tmp_path):
    mine = write(tmp_path, "fora/antigo.wav", b"abc")
    library.add([mine])
    write(root, "a.wav", b"abc")  # igual ao da Biblioteca
    write(root, "b.wav", b"xyz")
    write(root, "sub/b.wav", b"xyz")  # igual ao de cima
    write(root, "sub/c.wav", b"xy1")  # só o tamanho é igual
    found = read_folder(root, library)
    notes = [(a.path.parent.name, a.path.name, a.note) for a in found.found]
    assert notes == [
        ("Pacote", "a.wav", "igual a “antigo”, da Biblioteca"),
        ("Pacote", "b.wav", ""),
        ("sub", "b.wav", "igual a b.wav, desta pasta"),
        ("sub", "c.wav", ""),
    ]
    library.add_found([a for a in found.found if a.suggested], AssetDetails())
    again = read_folder(root, library)
    assert again.already == 2 and names(again, suggested=True) == []


def test_one_weight_per_font_family(library, root):
    for name in ("Roboto-Bold.ttf", "Roboto-Regular.ttf", "Roboto-Thin.ttf", "Outra-Bold.otf",
                 "ruim.ttf"):  # fmt: skip
        write(root, name)
    found = read_folder(root, library)
    assert names(found, suggested=True) == ["Outra-Bold.otf", "Roboto-Regular.ttf"]
    assert {a.note for a in found.found} == {"", "mesma família de Roboto-Regular.ttf"}
    assert found.failures == ("ruim.ttf: não é uma fonte TrueType ou OpenType",)
    library.add_found([a for a in found.found if a.suggested], AssetDetails())
    assert {a.note for a in read_folder(root, library).found} == {
        "a Biblioteca já tem essa família"
    }


def test_a_junction_that_points_up_ends(library, root):
    write(root, "sub/a.wav")
    link = root / "sub" / "volta"
    made = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(root)], capture_output=True)
    if made.returncode:
        pytest.skip("sem permissão para criar a junção")
    try:
        assert names(read_folder(root, library)) == ["a.wav"]
    finally:
        link.rmdir()  # só a junção


def test_the_limit_is_told(library, root, monkeypatch):
    monkeypatch.setattr(library_folder, "MAX_FILES", 2)
    for name in ("a.wav", "b.wav", "c.wav", "sub/d.wav"):
        write(root, name)
    found = read_folder(root, library)
    assert found.truncated and names(found) == ["a.wav", "b.wav"]
    library.add_found(found.found, AssetDetails())
    rest = read_folder(root, library)  # o limite só conta os novos
    assert names(rest) == ["c.wav", "d.wav"] and rest.already == 2 and not rest.truncated


def test_empty_missing_and_without_ffmpeg(library, root, tmp_path):
    assert read_folder(root, library).found == ()
    with pytest.raises(LibraryError, match="não encontrada"):
        read_folder(root / "sumiu", library)
    write(root, "a.wav")
    plain = LibraryUseCases(JsonLibraryStore(tmp_path / "outra"))
    (asset,) = read_folder(root, plain).found
    assert asset.facts == AssetFacts()


def test_cancelling_stops_and_keeps_nothing(library, root):
    class Stop(Exception):
        pass

    for number in range(30):
        write(root, f"{number}.wav")
    done = []

    def check():
        if len(done) >= 3:
            raise Stop

    with pytest.raises(Stop):
        read_folder(root, library, lambda *step: done.append(step), check)
    assert len(done) == 3 and library.items(LibraryKind.IMAGE) == []
    assert not (tmp := library._store._folder).exists() or not list(tmp.iterdir())


def test_adding_writes_once_and_reports_what_changed_meanwhile(library, root, monkeypatch):
    for name in ("Tiros/a.wav", "b.wav", "c.wav"):
        write(root, name)
    found = read_folder(root, library)
    (root / "c.wav").unlink()
    saves = []
    save = library._store.save_user_items
    monkeypatch.setattr(
        library._store, "save_user_items", lambda items: (saves.append(len(items)), save(items))
    )
    details = AssetDetails(author="Fulana", license="CC BY 4.0", attribution_required=True)
    added, refused = library.add_found(found.found, details)
    assert saves == [2] and refused == ["c.wav: arquivo não encontrado"]
    assert sorted(i.category for i in added) == ["Pacote", "Tiros"]
    assert all(i.author == "Fulana" and i.attribution_required for i in added)
    fixed, _ = library.add_found(found.found[:1], details)
    assert fixed == []  # já entrou


def test_editing_changes_only_the_given_fields_and_many_leave_at_once(library, root):
    paths = [write(root, f"{n}.wav") for n in range(4)]
    found = read_folder(root, library).found
    added, _ = library.add_found(found, AssetDetails(category="Tiros", author="A"))
    ids = [i.item_id for i in added]
    library.toggle_favorite(ids[0])
    assert library.edit(ids[:2], {"license": "CC0"}) == 2
    mine = [i for i in library.items() if i.item_id in ids]
    assert [(i.category, i.author, i.license) for i in mine] == [
        ("Tiros", "A", "CC0"), ("Tiros", "A", "CC0"), ("Tiros", "A", ""), ("Tiros", "A", ""),
    ]  # fmt: skip
    assert library.edit(ids[:2], {"license": "CC0"}) == 0
    assert library.remove_many(ids[:3]) == 3
    assert library.favorites() == frozenset() and all(p.is_file() for p in paths)
