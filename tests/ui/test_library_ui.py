"""Aba Biblioteca: ouvir, pôr efeitos no cursor (um passo de desfazer), adicionar e tirar
os seus sons. Nada acontece sem clique."""

import pytest
from tests.conftest import FakeProber
from tests.ui.test_main_window import (
    WAIT_MS,
    create_project,
    new_requests,
    services,
    settings_choices,
    window,
)

from app.application.use_cases import LibraryUseCases
from app.core.bootstrap import library_folder
from app.domain.library import BUILTIN_SOUNDS
from app.domain.overlays import OverlayPosition
from app.domain.timeline import TrackKind
from app.infrastructure.library import JsonLibraryStore, ManifestPacks
from app.ui.library.controller import NO_PROJECT

pytestmark = pytest.mark.ui
__all__ = ["new_requests", "services", "settings_choices", "window"]  # fixtures reaproveitadas


class SoundProber(FakeProber):
    """Como o falso de sempre, mas ``.wav`` também é só áudio."""

    def probe(self, path, check_cancelled=None):
        from dataclasses import replace

        source = super().probe(path, check_cancelled)
        if path.suffix in (".wav", ".ogg"):
            return replace(source, info=replace(source.info, video=None, duration=1))
        return source


@pytest.fixture
def prober():
    return SoundProber()


class FakeAudition:
    def __init__(self, on_stopped, parent):
        self.played, self.on_stopped = [], on_stopped

    def play(self, path):
        self.played.append(path)

    def stop(self):
        self.on_stopped()


@pytest.fixture
def library(window, tmp_path):
    controller = window.library
    controller._library = LibraryUseCases(JsonLibraryStore(tmp_path / "biblioteca"))
    auditions = []

    def audition(on_stopped, parent):
        auditions.append(FakeAudition(on_stopped, parent))
        return auditions[-1]

    controller._make_audition = audition
    controller.refresh()
    controller.auditions = auditions
    return controller


def panel_of(window):
    return window.editor_screen.library_panel


def rows(window):
    lst = panel_of(window).list
    return [lst.item(i).text() for i in range(lst.count())]


def audio_clips(window):
    timeline = window.workspace.document.project.timeline
    return [c for c in timeline.clips() if c.kind is TrackKind.AUDIO]


def test_tab_lists_aceclip_effects_and_needs_a_project_to_place(window, library):
    panel = panel_of(window)
    assert len(rows(window)) == len(BUILTIN_SOUNDS) and all("AceClip" in r for r in rows(window))
    assert not panel.place_button.isEnabled() and panel.listen_button.isEnabled()
    assert not panel.remove_button.isEnabled()  # os do AceClip não saem
    assert not library.place(BUILTIN_SOUNDS[0].item_id)
    assert panel.status_label.text() == NO_PROJECT


def test_listen_plays_the_effect_alone(window, library):
    panel = panel_of(window)
    panel.listen_button.click()
    (audition,) = library.auditions
    assert audition.played[0].name.startswith(BUILTIN_SOUNDS[0].item_id)
    assert audition.played[0].is_file() and panel.listen_button.text() == "Parar"
    panel.listen_button.click()
    assert panel.listen_button.text() == "Ouvir"
    assert window.workspace.document is None  # ouvir não mexe em projeto nenhum


def test_placing_imports_once_and_puts_the_effect_at_the_playhead(
    window, library, new_requests, prompts, tmp_path, qtbot
):
    create_project(window, new_requests)
    project = window.workspace.document.project
    panel = panel_of(window)
    window.import_paths([tmp_path / "jogo.mp4"])
    qtbot.waitUntil(lambda: len(project.media) == 1, timeout=WAIT_MS)
    window.add_to_timeline(project.media[0].media_id)
    before = len(audio_clips(window))
    view = window.editor_screen.timeline_panel.view
    view.set_playhead(100)
    panel.list.setCurrentRow(1)
    panel.place_button.click()
    qtbot.waitUntil(lambda: len(audio_clips(window)) == before + 1, timeout=WAIT_MS)
    added = [c for c in audio_clips(window) if c.start == 100]
    assert len(added) == 1 and len(project.media) == 2
    assert "no cursor" in panel.status_label.text()
    view.set_playhead(300)
    panel.place_button.click()  # já importado: vai direto, sem importar de novo
    assert len(project.media) == 2 and len(audio_clips(window)) == before + 2
    assert window.workspace.undo() and len(audio_clips(window)) == before + 1  # um passo


def test_user_sounds_are_added_marked_missing_and_removed_without_deleting(
    window, library, prompts, tmp_path
):
    mine = tmp_path / "meu_efeito.wav"
    mine.write_bytes(b"RIFF")
    prompts.media_paths.append([mine, tmp_path / "foto.png"])
    panel = panel_of(window)
    panel.add_button.click()
    assert rows(window)[-1] == "meu_efeito  ·  seu", panel.status_label.text()
    assert "1 som(ns) adicionado(s)" in panel.status_label.text() and "foto.png" in (
        panel.status_label.text()
    )
    mine.rename(tmp_path / "movido.wav")
    library.refresh()
    assert rows(window)[-1].endswith("arquivo não encontrado")
    panel.list.setCurrentRow(panel.list.count() - 1)
    panel.listen_button.click()
    assert "não está mais" in panel.status_label.text() and panel.listen_button.text() == "Ouvir"
    assert panel.remove_button.isEnabled()
    panel.remove_button.click()
    assert len(rows(window)) == len(BUILTIN_SOUNDS) and (tmp_path / "movido.wav").is_file()


@pytest.fixture
def packed(library, tmp_path):
    packs = ManifestPacks(library_folder())
    library._library = LibraryUseCases(JsonLibraryStore(tmp_path / "biblioteca"), packs=packs)
    library.refresh()
    return library


def test_search_category_and_favorites_narrow_the_list(window, packed):
    panel = panel_of(window)
    everything = panel.list.count()
    assert everything > 500
    panel.search.setText("explosao")
    assert rows(window) == [f"Explosão {n}  ·  Combate" for n in (1, 2, 3)]
    assert "HandPress  ·  CC0-1.0  ·  crédito opcional" in panel.credit_label.text()
    assert not panel.remove_button.isEnabled()  # vem com o programa
    panel.favorite_button.click()
    assert rows(window)[0].startswith("★ ") and panel.favorite_button.text() == "★ Favorito"
    panel.search.clear()
    panel.favorites_check.setChecked(True)
    assert rows(window) == ["★ Explosão 1  ·  Combate"]
    panel.favorite_button.click()
    assert rows(window) == [] and not panel.favorite_button.isEnabled()
    assert panel.credit_label.text() == ""
    panel.favorites_check.setChecked(False)
    panel.category_combo.setCurrentIndex(panel.category_combo.findData("Combate"))
    assert 0 < panel.list.count() < 20
    panel.category_combo.setCurrentIndex(0)
    assert panel.list.count() == everything


def test_adding_a_file_clears_the_filters_so_it_shows(window, packed, prompts, tmp_path):
    mine = tmp_path / "meu_efeito.wav"
    mine.write_bytes(b"RIFF")
    panel = panel_of(window)
    panel.search.setText("explosao")
    prompts.media_paths.append([mine])
    panel.add_button.click()
    assert panel.search.text() == "" and "meu_efeito  ·  seu" in rows(window)
    assert panel.category_combo.findData("Meus arquivos") > 0


def test_bundled_fonts_show_a_sample_and_reach_captions_and_texts(window, packed):
    panel = panel_of(window)
    assert panel.sample_label.isHidden()
    panel.kind_combo.setCurrentIndex(panel.kind_combo.findData("fonte"))
    panel.search.setText("bangers")
    assert not panel.sample_label.isHidden()
    assert "'Bangers'" in panel.sample_label.styleSheet()
    fonts = dict(packed.fonts())
    assert {"Bebas Neue", "Bangers", "Poppins", "Creepster", "Press Start 2P"} <= set(fonts)
    assert all(path.is_file() for path in fonts.values())


def test_bundled_images_show_a_sample_and_start_centered_for_one_second(
    window, new_requests, packed, prompts, tmp_path
):
    create_project(window, new_requests)
    panel = panel_of(window)
    panel.kind_combo.setCurrentIndex(panel.kind_combo.findData("imagem"))
    assert panel.list.count() == 66
    panel.search.setText("relampago")  # palavra de busca, sem acento
    assert rows(window)[0] == "Raio elétrico 1  ·  Raios e magia"
    assert not panel.sample_label.isHidden()
    assert panel.sample_label.pixmap().height() == 120
    panel.resize(380, 720)
    panel.layout().activate()
    assert panel.sample_label.height() >= 120  # já ficou com altura zero, sem aparecer
    window.overlays._ask = lambda overlay, rate, fonts, parent: overlay
    panel.place_button.click()
    (overlay,) = window.workspace.document.project.overlays
    assert overlay.position is OverlayPosition.CENTER and overlay.size == 45
    rate = window.workspace.document.project.frame_rate.as_fraction()
    assert overlay.end - overlay.start == round(rate)
    assert tmp_path / "biblioteca" in overlay.image.parents  # cópia fora do programa
    window.workspace.undo()
    assert not window.workspace.document.project.overlays

    broken = tmp_path / "quebrada.png"
    broken.write_bytes(b"nada")
    prompts.media_paths.append([broken])
    panel.add_button.click()
    panel.search.setText("quebrada")
    assert len(rows(window)) == 1 and panel.sample_label.isHidden()
    panel.search.clear()
    panel.kind_combo.setCurrentIndex(panel.kind_combo.findData("fonte"))
    assert panel.sample_label.text() == "Ação, já! 123"  # volta a ser texto


def test_bundled_animations_show_a_sample_and_go_over_the_video(
    qtbot, window, new_requests, packed, tmp_path
):
    create_project(window, new_requests)
    panel = panel_of(window)
    panel.kind_combo.setCurrentIndex(panel.kind_combo.findData("video"))
    assert panel.list.count() == 11 and not panel.listen_button.isVisibleTo(panel)
    panel.search.setText("explosao")
    assert rows(window) == ["Explosão  ·  Impactos"]
    assert panel.sample_label.pixmap().height() == 120
    assert "crédito obrigatório" in panel.credit_label.text()
    window.overlays._ask_video = lambda overlay, rate, source, end, parent: overlay
    panel.place_button.click()
    project = window.workspace.document.project
    qtbot.waitUntil(lambda: len(project.overlays) == 1, timeout=5000)
    (overlay,), (source,) = project.overlays, project.media
    assert not overlay.fill and overlay.position is OverlayPosition.CENTER
    assert overlay.media_id == source.media_id
    assert tmp_path / "biblioteca" in source.path.parents  # cópia fora do programa


def test_bundled_fonts_have_every_portuguese_letter(qapp):
    from PySide6.QtGui import QRawFont

    letters = "áàâãéêíóôõúüçÁÀÂÃÉÊÍÓÔÕÚÜÇ!?.,:;-0123456789"
    for item in ManifestPacks(library_folder()).items():
        if item.kind.value == "fonte":
            raw = QRawFont(str(item.path), 20)
            assert raw.isValid(), item.name
            assert [c for c in letters if not raw.supportsCharacter(ord(c))] == [], item.name
