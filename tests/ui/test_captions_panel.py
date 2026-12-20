"""Aba Legendas: gerar da fala, conferir, editar, ajustar tempos, remover e desfazer."""

from fractions import Fraction

from tests.ui.test_highlights_panel import WAIT_MS, FakeFinder, make_window

from app.application.commands.timeline import AddMediaToTimeline, DeleteClip, MoveClip
from app.application.ports import CloseDecision
from app.domain.speech import Transcript, TranscriptSegment, TranscriptWord

__all__ = ["make_window"]


class SpeakingFinder(FakeFinder):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.transcribed = []

    def transcribe(self, source, on_progress=None, check_cancelled=None):
        self.transcribed.append(source.path.name)
        on_progress(0.5)
        words = (TranscriptWord(1.0, 1.4, "Boa!"), TranscriptWord(3.0, 3.4, "Nossa,"),
                 TranscriptWord(3.4, 4.0, "pessoal!"))  # fmt: skip
        segments = (TranscriptSegment(1.0, 1.4, "Boa!", words[:1]),
                    TranscriptSegment(3.0, 4.0, "Nossa, pessoal!", words[1:]))  # fmt: skip
        return Transcript("pt", segments)


def panel_of(window):
    return window.editor_screen.captions_panel


def texts(panel):
    return [panel.list.item(i).text() for i in range(panel.list.count())]


def generate(qtbot, window):
    panel_of(window).generate_button.click()
    qtbot.waitUntil(lambda: not window.captions.busy, timeout=WAIT_MS)


def test_generate_edit_retime_remove_and_undo(qtbot, make_window, prompts):
    finder = SpeakingFinder()
    window = make_window(finder)
    tabs = window.editor_screen.left_tabs
    assert tabs.tabText(2) == "Legendas"
    panel = panel_of(window)
    generate(qtbot, window)  # nada na timeline ainda
    assert "Coloque na timeline" in panel.status_label.text() and finder.transcribed == []

    project = window.workspace.document.project
    live = project.media[0].media_id
    window.workspace.run_timeline(AddMediaToTimeline(live, start=50))  # 2 s depois do início
    generate(qtbot, window)

    assert finder.transcribed == ["live.mp4"]
    assert texts(panel) == ["0:03,00 – 0:03,40\nBoa!", "0:05,00 – 0:06,00\nNossa, pessoal!"]
    assert "2 legendas geradas" in panel.status_label.text()
    assert window.workspace.history.undo_label == "gerar legendas"

    panel.list.setCurrentRow(1)
    panel.seek_button.click()
    view = window.editor_screen.timeline_panel.view
    assert view.playhead == 50 + 75  # 3 s a 25 fps
    preview = window.editor_screen.preview_panel  # faixa do preview mostra a legenda
    qtbot.waitUntil(lambda: preview.caption_label.text() == "Nossa, pessoal!", timeout=WAIT_MS)
    assert not preview.caption_label.isHidden()

    panel.text_edit.setPlainText("Nossa,\nque jogada!")
    panel.end_spin.setValue(6.5)
    panel.apply_button.click()
    caption = window.workspace.document.project.captions[1]
    assert caption.text == "Nossa,\nque jogada!" and caption.words == ()
    assert caption.end_ms == 4500  # 6,5 s na timeline = 4,5 s na gravação
    assert panel.current().caption.caption_id == caption.caption_id  # seleção mantida

    # mover o clipe leva as legendas junto
    clip = next(
        c for c in window.workspace.document.project.timeline.clips() if c.kind.value == "video"
    )
    window.workspace.run_timeline(MoveClip(clip.clip_id, 100))
    assert texts(panel)[0].startswith("0:05,00 – ")

    panel.list.setCurrentRow(0)
    panel.remove_button.click()
    assert texts(panel) == ["0:07,00 – 0:08,48\nNossa,\nque jogada!"]
    window.workspace.undo()  # remover
    window.workspace.undo()  # mover
    assert len(texts(panel)) == 2

    # apagar os clipes: as legendas ficam no projeto, avisadas, e podem ser removidas
    for clip in list(window.workspace.document.project.timeline.clips()):
        if clip.kind.value == "video":
            window.workspace.run_timeline(DeleteClip(clip.clip_id))
    assert panel.list.count() == 0 and not panel.outside_button.isHidden()
    assert panel.outside_label.text().startswith("2 legenda(s)")
    panel.outside_button.click()
    assert window.workspace.document.project.captions == () and panel.outside_button.isHidden()
    window.workspace.undo()  # remover legendas
    window.workspace.undo()  # apagar clipe
    assert panel.list.count() == 2

    # gerar de novo pergunta antes de substituir
    prompts.confirm_answers.append(False)
    generate(qtbot, window)
    assert len(finder.transcribed) == 1


def test_without_model_offers_to_install(make_window):
    window = make_window(SpeakingFinder(available=False, needs_model=True))
    panel = panel_of(window)
    assert not panel.generate_button.isEnabled()
    assert panel.models_button.isHidden()  # sem gestor de modelos neste teste


def test_new_project_clears_the_list(qtbot, make_window, prompts):
    finder = SpeakingFinder()
    window = make_window(finder)
    live = window.workspace.document.project.media[0].media_id
    window.workspace.run_timeline(AddMediaToTimeline(live, source_in=Fraction(0)))
    generate(qtbot, window)
    assert panel_of(window).list.count() == 2
    prompts.default_unsaved_answer = CloseDecision.DISCARD
    window.workspace.close_project()
    assert panel_of(window).list.count() == 0
