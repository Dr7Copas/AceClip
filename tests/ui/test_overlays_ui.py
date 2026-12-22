"""Aba Sobreposições e Biblioteca de imagens e fontes (Etapa 6.6): cada imagem ou texto
entra, muda ou sai por um clique, com "Aplicar", num passo de desfazer."""

import shutil
from dataclasses import replace
from fractions import Fraction

import pytest
from PySide6.QtWidgets import QLabel
from tests.ui.test_main_window import (
    create_project,
    new_requests,
    services,
    settings_choices,
    window,
)
from tests.unit.domain.test_timeline import media

from app.application.use_cases import LibraryUseCases
from app.core.bootstrap import fonts_folder
from app.domain.overlays import (
    Overlay,
    OverlayBlend,
    OverlayKind,
    OverlayPosition,
    new_overlay_id,
)
from app.infrastructure.fonts import font_family
from app.infrastructure.library import JsonLibraryStore
from app.ui.overlays.dialog import OverlayDialog
from app.ui.overlays.video_dialog import VideoOverlayDialog

pytestmark = pytest.mark.ui
__all__ = ["new_requests", "services", "settings_choices", "window"]
RATE = Fraction(25)


def png(tmp_path, name="logo.png"):
    from PySide6.QtGui import QColor, QImage

    image = QImage(8, 8, QImage.Format.Format_ARGB32)
    image.fill(QColor(255, 0, 0, 128))
    path = tmp_path / name
    assert image.save(str(path))
    return path


def rows(panel):
    return [panel.list.item(i).text() for i in range(panel.list.count())]


def test_text_dialog_builds_the_overlay_and_refuses_bad_times(qtbot):
    text = Overlay(new_overlay_id(), OverlayKind.TEXT, 25, 75, text="Oi", color="#123456")
    fonts = [("Anton", None), ("Impact", None)]
    dialog = OverlayDialog(text, RATE, fonts)
    qtbot.addWidget(dialog)
    assert dialog.color_combo.currentText() == "Outra (#123456)"
    assert dialog.start_spin.value() == 1.0 and dialog.end_spin.value() == 3.0
    dialog.text_edit.setText("Inscreva-se!")
    dialog.font_combo.setCurrentIndex(1)
    dialog.position_combo.setCurrentIndex(dialog.position_combo.findText("Embaixo, à direita"))
    dialog.end_spin.setValue(4.5)
    built = dialog.overlay()
    assert (built.text, built.font, built.end) == ("Inscreva-se!", "Impact", 112)
    assert built.position is OverlayPosition.BOTTOM_RIGHT and built.color == "#123456"
    dialog.end_spin.setValue(0.5)  # termina antes de começar
    dialog.apply_button.click()
    assert dialog.result() == 0 and "quadro" in dialog.error_label.text()


def test_image_text_edit_remove_with_undo(window, new_requests, prompts, tmp_path):
    create_project(window, new_requests)
    controller, panel = window.overlays, window.editor_screen.overlays_panel
    asked = []

    def ask(overlay, rate, fonts, parent):
        asked.append((overlay, fonts))
        return replace(overlay, opacity=70)

    controller._ask = ask
    prompts.media_paths.append([png(tmp_path)])
    panel.image_button.click()
    project = window.workspace.document.project
    (logo,) = project.overlays
    assert logo.kind is OverlayKind.IMAGE and logo.opacity == 70 and logo.start == 0
    assert prompts.media_titles[-1] == "Imagem por cima do vídeo"
    assert window.workspace.history.undo_label == "pôr imagem por cima"
    panel.text_button.click()
    assert [o.kind for o in project.overlays] == [OverlayKind.IMAGE, OverlayKind.TEXT]
    assert rows(panel)[0].startswith("Texto · Seu texto")  # a de cima fica por cima
    assert ("Anton", None) in asked[-1][1]
    panel.list.setCurrentRow(1)
    controller._ask = lambda overlay, rate, fonts, parent: replace(overlay, size=30)
    panel.edit_button.click()
    assert project.overlays[0].size == 30
    assert window.workspace.history.undo_label == "editar sobreposição"
    panel.list.setCurrentRow(0)
    panel.remove_button.click()
    assert len(project.overlays) == 1
    window.workspace.undo()
    assert len(project.overlays) == 2
    controller._ask = lambda *args: None  # cancelar não muda nada
    panel.text_button.click()
    assert len(project.overlays) == 2


def test_library_images_and_fonts_reach_overlays_and_captions(
    window, new_requests, prompts, tmp_path
):
    create_project(window, new_requests)
    library = window.library
    library._library = LibraryUseCases(
        JsonLibraryStore(tmp_path / "biblioteca"), font_family=font_family
    )
    panel = window.editor_screen.library_panel
    panel.kind_combo.setCurrentIndex(panel.kind_combo.findData("fonte"))
    assert panel.list.count() == 0 and not panel.listen_button.isVisibleTo(panel)
    font = tmp_path / "minha.ttf"
    shutil.copyfile(fonts_folder() / "Anton-Regular.ttf", font)
    prompts.media_paths.append([font, tmp_path / "nao_e_fonte.png"])
    panel.add_button.click()
    assert library.fonts() == [("Anton", font)] and "Recusados" in panel.status_label.text()
    assert window.captions.user_fonts() == [("Anton", font)]

    panel.kind_combo.setCurrentIndex(panel.kind_combo.findData("imagem"))
    assert panel.place_button.text() == "Pôr por cima do vídeo"
    prompts.media_paths.append([png(tmp_path, "marca.png")])
    panel.add_button.click()
    window.overlays._ask = lambda overlay, rate, fonts, parent: overlay
    panel.list.setCurrentRow(0)
    panel.place_button.click()
    (overlay,) = window.workspace.document.project.overlays
    assert overlay.image == tmp_path / "marca.png"


def test_user_font_in_the_text_dialog_is_listed_once(qtbot, tmp_path):
    font = tmp_path / "minha.ttf"
    text = Overlay(new_overlay_id(), OverlayKind.TEXT, 0, 25, text="Oi", font="Minha",
                   font_path=font)  # fmt: skip
    dialog = OverlayDialog(text, RATE, [("Anton", None), ("Minha", font)])
    qtbot.addWidget(dialog)
    assert (
        dialog.font_combo.currentText() == "Minha (biblioteca)" and dialog.font_combo.count() == 2
    )
    assert dialog.overlay() == text


def test_a_video_goes_over_the_project_through_the_import(
    qtbot, window, new_requests, prompts, tmp_path
):
    create_project(window, new_requests)
    controller, panel = window.overlays, window.editor_screen.overlays_panel
    asked = []

    def ask(overlay, rate, source, end, parent):
        asked.append((overlay, source, end))
        return replace(overlay, blend=OverlayBlend.SCREEN)

    controller._ask_video = ask
    fire = tmp_path / "fogo.mp4"
    fire.write_bytes(b"x")
    prompts.media_paths.append([fire])
    panel.video_button.click()
    project = window.workspace.document.project
    qtbot.waitUntil(lambda: len(project.overlays) == 1, timeout=5000)
    (overlay,), (source,) = project.overlays, project.media
    assert overlay.media_id == source.media_id and overlay.fill
    assert overlay.end == round(source.info.duration * RATE)
    assert rows(panel)[0].startswith("Vídeo · fogo.mp4")
    assert window.workspace.history.undo_label == "pôr vídeo por cima"
    prompts.media_paths.append([fire])  # de novo: a mídia já está no projeto
    panel.video_button.click()
    assert len(project.overlays) == 2 and len(project.media) == 1
    panel.list.setCurrentRow(0)
    panel.edit_button.click()
    assert asked[-1][0].blend is OverlayBlend.SCREEN and asked[-1][1] == source


def test_video_dialog_repeats_until_the_end_and_checks_the_file(qtbot):
    source = media(4)
    overlay = Overlay(new_overlay_id(), OverlayKind.VIDEO, 25, 125, media_id=source.media_id,
                      fill=True)  # fmt: skip
    dialog = VideoOverlayDialog(overlay, RATE, source, 500)
    qtbot.addWidget(dialog)
    labels = [label.text() for label in dialog.findChildren(QLabel)]
    assert "Altura" in labels and "Tamanho da letra" not in labels
    assert dialog.name_label.text() == "jogo.mp4" and not dialog.size_spin.isEnabled()
    assert dialog.overlay() == overlay
    dialog.loop_check.setChecked(True)
    dialog.fill_check.setChecked(False)
    dialog.blend_combo.setCurrentIndex(1)
    dialog.source_spin.setValue(1.5)
    built = dialog.overlay()
    assert (built.end, built.loop, built.fill) == (500, True, False)
    assert (built.blend, built.source_in) == (OverlayBlend.SCREEN, Fraction(3, 2))
    assert dialog.size_spin.isEnabled()
    dialog.source_spin.setValue(4)  # o arquivo tem 4 s
    dialog.apply_button.click()
    assert dialog.result() == 0 and "passa do fim" in dialog.error_label.text()
