import wave
from pathlib import Path

import pytest

from app.application.use_cases import LibraryUseCases
from app.domain.library import BUILTIN_SOUNDS, LibraryError, Origin
from app.infrastructure.library import JsonLibraryStore


def sound(folder, name="meu.wav"):
    path = folder / name
    path.write_bytes(b"RIFF")
    return path


def test_builtin_effect_is_created_once_and_identical_everywhere(tmp_path):
    whoosh = BUILTIN_SOUNDS[0]
    first = JsonLibraryStore(tmp_path / "a").ensure_builtin(whoosh)
    second = JsonLibraryStore(tmp_path / "b").ensure_builtin(whoosh)
    assert first.read_bytes() == second.read_bytes()
    with wave.open(str(first)) as data:
        assert (data.getnchannels(), data.getframerate()) == (2, 48_000)
        assert data.getnframes() == len(whoosh.synth())
    stamp = first.stat().st_mtime_ns
    assert JsonLibraryStore(tmp_path / "a").ensure_builtin(whoosh) == first
    assert first.stat().st_mtime_ns == stamp
    assert [p.name for p in first.parent.iterdir()] == [first.name]  # sem temporários


def test_nothing_is_written_until_used(tmp_path):
    library = LibraryUseCases(JsonLibraryStore(tmp_path / "lib"))
    items = library.items()
    assert [i.origin for i in items] == [Origin.ACECLIP] * len(BUILTIN_SOUNDS)
    assert not (tmp_path / "lib").exists()
    library.file_for(items[1])
    assert len(list((tmp_path / "lib" / "aceclip").iterdir())) == 1


def test_user_sounds_are_referenced_not_copied_and_survive_reopening(tmp_path):
    mine = sound(tmp_path)
    library = LibraryUseCases(JsonLibraryStore(tmp_path / "lib"))
    added, refused = library.add(
        [mine, tmp_path / "foto.png", tmp_path / "sumiu.wav", mine.with_name("MEU.WAV")]
    )
    assert [i.path for i in added] == [mine] and len(refused) == 3
    reopened = LibraryUseCases(JsonLibraryStore(tmp_path / "lib"))
    item = reopened.items()[-1]
    assert item.origin is Origin.USER and item.path == mine and reopened.file_for(item) == mine
    assert not list((tmp_path / "lib").rglob("*.wav"))  # nada copiado
    mine.unlink()
    assert reopened.missing(item)
    with pytest.raises(LibraryError, match="não está mais"):
        reopened.file_for(item)


def test_removing_keeps_the_file(tmp_path):
    mine = sound(tmp_path)
    library = LibraryUseCases(JsonLibraryStore(tmp_path / "lib"))
    (item,), _ = library.add([mine])
    assert library.remove(item.item_id) and not library.remove(item.item_id)
    assert mine.is_file() and all(i.origin is Origin.ACECLIP for i in library.items())


def test_unreadable_index_is_ignored(tmp_path):
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib" / "index.json").write_text("{quebrado", encoding="utf-8")
    assert JsonLibraryStore(tmp_path / "lib").user_items() == []


def test_unavailable_library_explains_why():
    library = LibraryUseCases(None, "sem pasta")
    assert library.items() == [] and library.unavailable_reason == "sem pasta"
    with pytest.raises(LibraryError, match="sem pasta"):
        library.add([])


def test_user_images_and_fonts(tmp_path):
    from app.domain.library import LibraryKind
    from app.infrastructure.fonts import font_family

    picture = tmp_path / "logo.png"
    picture.write_bytes(b"png")
    not_font = tmp_path / "falsa.ttf"
    not_font.write_bytes(b"nada disso")
    font = tmp_path / "minha.ttf"
    font.write_bytes(
        (Path(__file__).parents[3] / "resources/subtitles/fonts/Anton-Regular.ttf").read_bytes()
    )
    library = LibraryUseCases(JsonLibraryStore(tmp_path / "lib"), font_family=font_family)
    added, refused = library.add([picture, font], LibraryKind.IMAGE)
    assert [i.name for i in added] == ["logo"] and refused == ["minha.ttf: use PNG, JPG ou WebP"]
    added, refused = library.add([font, not_font], LibraryKind.FONT)
    assert [i.name for i in added] == ["Anton"]  # a família lida do arquivo
    assert refused == ["falsa.ttf: não é uma fonte TrueType ou OpenType"]
    reopened = LibraryUseCases(JsonLibraryStore(tmp_path / "lib"))
    assert [i.name for i in reopened.items(LibraryKind.FONT)] == ["Anton"]
    assert [i.name for i in reopened.items(LibraryKind.IMAGE)] == ["logo"]
    assert all(i.kind is LibraryKind.SOUND for i in reopened.items(LibraryKind.SOUND))
    other = tmp_path / "outra.otf"
    other.write_bytes(font.read_bytes())
    added, refused = reopened.add([other], LibraryKind.FONT)  # sem leitor de fontes
    assert added == [] and "não dá para ler fontes" in refused[0]


def test_details_survive_favorites_removal_and_reopening(tmp_path):
    from app.domain.library import AssetDetails, AssetFacts, FoundAsset, LibraryKind

    folder = tmp_path / "lib"
    library = LibraryUseCases(JsonLibraryStore(folder))
    facts = AssetFacts(1.5, 640, 360, True)
    found = [
        FoundAsset(sound(tmp_path, f"{n}.webm"), LibraryKind.VIDEO, n, "Fogo", facts) for n in "ab"
    ]
    details = AssetDetails("", "Autora", "CC BY 4.0", "https://exemplo.org", True)
    first, second = library.add_found(found, details)[0]
    library.toggle_favorite(first.item_id)
    library.remove(second.item_id)
    library.add([sound(tmp_path)])
    (kept,) = LibraryUseCases(JsonLibraryStore(folder)).items(LibraryKind.VIDEO)
    assert kept == first and kept.category == "Fogo" and kept.facts == facts
    assert kept.matches("transparente autora") and not kept.matches("opaco")


def test_old_index_and_bad_optional_fields_keep_the_item(tmp_path):
    import json

    old = {"id": "seu-1", "kind": "som", "name": "Antigo", "path": str(tmp_path / "a.wav")}
    bad = {**old, "id": "seu-2", "duration": "x", "width": None, "license": 3, "category": "Tiros"}
    folder = tmp_path / "lib"
    folder.mkdir()
    index = folder / "index.json"
    index.write_text(json.dumps({"version": 1, "items": [old, bad]}), encoding="utf-8")
    items = JsonLibraryStore(folder).user_items()
    assert [(i.item_id, i.category, i.license) for i in items] == [
        ("seu-1", "", ""), ("seu-2", "Tiros", ""),
    ]  # fmt: skip


def test_a_broken_index_is_set_aside_not_erased(tmp_path):
    folder = tmp_path / "lib"
    folder.mkdir()
    (folder / "index.json").write_text("{quebrado", encoding="utf-8")
    LibraryUseCases(JsonLibraryStore(folder)).add([sound(tmp_path)])
    (kept,) = folder.glob("index.ilegivel-*.json")
    assert kept.read_text(encoding="utf-8") == "{quebrado"
    assert len(JsonLibraryStore(folder).user_items()) == 1


def test_an_index_in_use_is_never_overwritten(tmp_path, monkeypatch):
    folder = tmp_path / "lib"
    LibraryUseCases(JsonLibraryStore(folder)).add([sound(tmp_path)])
    before = (folder / "index.json").read_bytes()
    library = LibraryUseCases(JsonLibraryStore(folder))
    read = Path.read_text
    failures = [PermissionError("preso")]

    def busy_once(self, *args, **kwargs):
        if self.name == "index.json" and failures:
            raise failures.pop()
        return read(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", busy_once)
    other = sound(tmp_path, "outro.wav")
    with pytest.raises(LibraryError, match="tente de novo"):
        library.add([other])
    assert (folder / "index.json").read_bytes() == before
    failures.append(PermissionError("preso"))
    with pytest.raises(LibraryError, match="tente de novo"):
        library.toggle_favorite("aceclip-x")
    assert (folder / "index.json").read_bytes() == before
    library.add([other])  # já livre
    assert len(JsonLibraryStore(folder).user_items()) == 2
