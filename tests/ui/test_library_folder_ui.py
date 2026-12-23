"""Botão "Pasta…" da Biblioteca: ler em background, conferir, guardar, corrigir e tirar vários."""

import threading

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QScrollArea
from tests.ui.test_library_ui import SoundProber, library, panel_of, prober, rows
from tests.ui.test_main_window import new_requests, services, settings_choices, window

from app.application.use_cases import LibraryUseCases
from app.domain.library import BUILTIN_SOUNDS, FolderContents, FoundAsset, LibraryKind
from app.infrastructure.library import JsonLibraryStore
from app.ui.library.describe import font_style
from app.ui.library.details_form import DetailsDialog
from app.ui.library.folder_dialog import FolderDialog

pytestmark = pytest.mark.ui
__all__ = ["library", "new_requests", "prober", "services", "settings_choices", "window"]
WAIT = 5000
OURS = len(BUILTIN_SOUNDS)


class AssetProber(SoundProber):
    def probe_asset(self, path, check_cancelled=None):
        return self.probe(path, check_cancelled), "alfa" in path.name


@pytest.fixture
def ready(window, library, tmp_path):
    use = LibraryUseCases(JsonLibraryStore(tmp_path / "biblioteca"), prober=AssetProber())
    library._library = window.folder_import._library = use
    library.refresh()
    return window


@pytest.fixture
def pack(tmp_path):
    root = tmp_path / "Pacote"
    for name in ("Tiros/a.wav", "Tiros/b.wav", "Tiros/igual.wav", "Arte/fogo_alfa.png",
                 "ruim.wav", "nota.docx", "LICENSE.txt"):  # fmt: skip
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"mesmo" if name in ("Tiros/b.wav", "Tiros/igual.wav") else name.encode())
    return root


def open_folder(qtbot, window, prompts, root):
    prompts.folders.append(root)
    panel_of(window).folder_button.click()
    dialog = window.folder_import.dialog
    qtbot.waitUntil(lambda: dialog.progress.isHidden(), timeout=WAIT)
    return dialog


def test_reads_shows_and_adds_only_the_checked(qtbot, ready, prompts, pack):
    dialog = open_folder(qtbot, ready, prompts, pack)
    assert dialog.add_button.text() == "Adicionar 2 sons, 1 imagem"  # o repetido fica sem marca
    notes = dialog.notes.text()
    for text in ("1 sem marca", "ruim.wav", "1 de tipos", "LICENSE.txt"):
        assert text in notes
    assert len(rows(ready)) == OURS  # nada entrou ainda
    dialog.source.author.setText("Fulana")
    dialog.source.license.setCurrentText("CC BY 4.0")
    dialog.source.attribution.setChecked(True)
    dialog.add_button.click()
    panel = panel_of(ready)
    assert ready.folder_import.dialog is None
    assert rows(ready)[OURS:] == ["a  ·  Tiros", "b  ·  Tiros"]
    assert panel.status_label.text() == "Na Biblioteca: 2 sons, 1 imagem."
    assert panel.category_combo.findData("Tiros") > 0
    panel.kind_combo.setCurrentIndex(panel.kind_combo.findData("imagem"))
    assert rows(ready) == ["fogo_alfa  ·  Arte"]
    text = panel.details_label.text()
    assert "4000×3000  ·  com canal de transparência" in text and "fogo_alfa.png" in text
    assert panel.credit_label.text() == "Fulana  ·  CC BY 4.0  ·  crédito obrigatório"
    (scroll,) = panel.findChildren(QScrollArea, options=Qt.FindChildOption.FindDirectChildrenOnly)
    assert not scroll.isAncestorOf(panel.credit_label)  # sempre à vista
    panel.search.setText("transparente")
    assert len(rows(ready)) == 1

    dialog = open_folder(qtbot, ready, prompts, pack)
    assert "3 já na Biblioteca" in dialog.notes.text() and not dialog.add_button.isEnabled()
    dialog.reject()


def test_one_category_for_all_and_unchecking_a_group(qtbot, ready, prompts, pack):
    dialog = open_folder(qtbot, ready, prompts, pack)
    dialog.tree.topLevelItem(1).setCheckState(0, Qt.CheckState.Unchecked)
    assert dialog.add_button.text() == "Adicionar 2 sons"
    dialog.category_mode.setCurrentIndex(1)
    dialog.category.setText("Meus tiros")
    dialog.add_button.click()
    assert rows(ready)[OURS:] == ["a  ·  Meus tiros", "b  ·  Meus tiros"]


def test_closing_while_reading_cancels_and_keeps_nothing(qtbot, ready, prompts, pack):
    gate = ready.folder_import._library.prober.gate = threading.Event()
    prompts.folders += [pack, None]
    panel_of(ready).folder_button.click()
    dialog = ready.folder_import.dialog
    assert not dialog.add_button.isEnabled()
    dialog.reject()
    qtbot.waitUntil(lambda: ready._runner.pending_count == 0, timeout=WAIT)
    gate.set()
    assert len(rows(ready)) == OURS and ready.folder_import.dialog is None
    panel_of(ready).folder_button.click()  # desistir de escolher
    assert ready.folder_import.dialog is None


def test_listen_in_the_window_stops_when_it_changes(qtbot, ready, library, prompts, pack):
    dialog = open_folder(qtbot, ready, prompts, pack)
    sounds = dialog.tree.topLevelItem(0)
    dialog.tree.setCurrentItem(sounds.child(0))
    dialog.listen_button.click()
    (audition,) = library.auditions
    assert audition.played[0].name == "a.wav" and dialog.listen_button.text() == "Parar"
    dialog.tree.setCurrentItem(sounds.child(1))
    assert dialog.listen_button.text() == "Ouvir"
    dialog.tree.setCurrentItem(dialog.tree.topLevelItem(1).child(0))
    assert not dialog.listen_button.isVisibleTo(dialog)
    dialog.reject()


def test_edit_and_remove_many(qtbot, ready, library, prompts, pack):
    open_folder(qtbot, ready, prompts, pack).add_button.click()
    panel = panel_of(ready)
    asked = []
    library.ask_details = lambda items, _parent: asked.append(items) or {"license": "CC0 1.0"}
    panel.list.selectAll()
    panel.edit_button.click()
    assert [i.name for i in asked[0]] == ["a", "b"]  # os do AceClip ficam de fora
    assert "2 itens" in panel.status_label.text()
    panel.list.selectAll()
    prompts.confirm_answers = [False, True]
    panel.remove_button.click()
    assert len(rows(ready)) == OURS + 2
    panel.remove_button.click()
    assert len(rows(ready)) == OURS and (pack / "Tiros" / "a.wav").is_file()


def test_the_details_window_only_returns_what_changed(qtbot, ready, prompts, pack):
    open_folder(qtbot, ready, prompts, pack).add_button.click()
    use = ready.folder_import._library
    sounds = use.items(LibraryKind.SOUND)[-2:]
    use.edit({sounds[0].item_id}, {"author": "Fulana", "attribution_required": True})
    sounds = use.items(LibraryKind.SOUND)[-2:]
    dialog = DetailsDialog(sounds)
    qtbot.addWidget(dialog)
    assert dialog.changes() == {} and dialog.category.text() == "Tiros"
    assert "Vários valores" in dialog.source.author.placeholderText()
    dialog.source.author.setText("Outra")
    dialog.source.attribution.setCheckState(Qt.CheckState.Unchecked)
    assert dialog.changes() == {"author": "Outra", "attribution_required": False}


def test_font_files_show_their_names_and_the_family_is_never_a_rule(qtbot, tmp_path):
    fonts = [
        FoundAsset(tmp_path / f"Roboto-{w}.ttf", LibraryKind.FONT, "Roboto", "F", note=note)
        for w, note in (("Regular", ""), ("Bold", "mesma família de Roboto-Regular.ttf"))
    ]
    dialog = FolderDialog("F")
    qtbot.addWidget(dialog)
    dialog.show_contents(FolderContents(tmp_path, tuple(fonts)))
    group = dialog.tree.topLevelItem(0)
    assert [group.child(i).text(0) for i in (0, 1)] == ["Roboto-Regular.ttf", "Roboto-Bold.ttf"]
    assert group.child(1).text(2) == "família Roboto"
    assert font_style("Press Start 2P", 22) == "font-family: 'Press Start 2P'; font-size: 22px;"
    assert font_style("x'; background: url(//servidor/a.png); '", 22) == ""
