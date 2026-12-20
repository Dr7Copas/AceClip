"""Faixa de legenda do preview tocando e sua ligação na janela principal."""

from PySide6.QtGui import QImage
from tests.unit.application.test_caption_render_plan import project_with_caption

from app.application.use_cases import caption_cues
from app.domain.captions import Caption
from app.ui.preview.captions import LiveCaptions
from app.ui.preview.panel import PreviewPanel


def test_live_strip_follows_the_frame_and_edits(qtbot):
    project = project_with_caption()
    live = LiveCaptions()
    texts, available = [], []
    live.text_changed.connect(texts.append)
    live.available_changed.connect(available.append)
    for frame in (10, 60, 70, 89, 90):
        live.update(project, frame, True)
    assert texts == ["Boa demais", ""] and available == [True]
    caption = project.captions[0]
    project.update_caption(Caption(caption.caption_id, caption.media_id, 3000, 4000, "Outra"))
    live.update(project, 70, True)
    assert texts[-1] == "Outra"
    live.update(None, 0, False)
    assert texts[-1] == "" and available == [True, False]
    assert caption_cues(project)[0].text == "Outra"


def test_strip_is_reserved_only_with_captions_and_hides_under_the_exact_frame(qtbot, tmp_path):
    panel = PreviewPanel()
    qtbot.addWidget(panel)
    assert panel.caption_label.isHidden()
    panel.set_captions_available(True)
    assert not panel.caption_label.isHidden()
    panel.show_caption("Boa demais")
    assert panel.caption_label.text() == "Boa demais"
    image = QImage(16, 9, QImage.Format.Format_RGB32)
    image.fill(0)
    image.save(str(tmp_path / "q.png"))
    panel.show_still(tmp_path / "q.png")  # quadro exato na tela: a legenda já está na imagem
    assert panel.caption_label.text() == ""
    panel.clear_still()
    assert panel.caption_label.text() == "Boa demais"
    panel.set_captions_available(False)
    assert panel.caption_label.isHidden()
