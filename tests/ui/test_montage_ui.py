"""Montar nas batidas pela lista de mídia: pergunta, monta, desfaz num passo e explica erros."""

import pytest
from tests.ui import test_music_analysis_ui as base
from tests.ui.test_music_analysis_ui import WAIT_MS, FakeAnalyzer

from app.application.use_cases import MusicAnalysis
from app.domain.music import MusicMap
from app.domain.timeline import TrackKind
from app.ui.music.montage import NO_CLIPS
from app.ui.music.montage_dialog import MontageDialog

pytestmark = pytest.mark.ui
make_window = base.make_window
SONG = MusicMap(20_000, 120.0, tuple(range(500, 20_000, 500)), (-9.0,) * 39, ())


class SongAnalyzer(FakeAnalyzer):
    def analyze(self, source, on_progress=None, check_cancelled=None):
        super().analyze(source, on_progress, check_cancelled)
        return SONG


def window_with_song_and_clip(make_window, qtbot, prompts, tmp_path):
    fake = SongAnalyzer()
    window = make_window(MusicAnalysis(fake))
    panel = window.editor_screen.media_panel
    panel.add_button.click()  # musica.mp4 (com vídeo) na timeline
    panel.analyze_music_action.trigger()
    qtbot.waitUntil(lambda: window.music.task is None, timeout=WAIT_MS)
    prompts.media_paths.append([tmp_path / "clipe.mp4"])
    window.import_media()
    qtbot.waitUntil(lambda: panel.media_list.count() == 2, timeout=WAIT_MS)
    panel.media_list.setCurrentRow(0)
    return window, panel


def test_montage_cuts_on_the_beats_above_the_song_and_undoes(make_window, qtbot, prompts, tmp_path):
    window, panel = window_with_song_and_clip(make_window, qtbot, prompts, tmp_path)
    music_id = panel.selected_media_id()
    asked = []

    def ask(music, song, clips, fill, parent):
        asked.append((song, [name for _, name in clips], fill))
        dialog = MontageDialog(song, clips, fill)
        qtbot.addWidget(dialog)
        return dialog.request(music)

    window.montage._ask = ask
    panel.montage_action.trigger()
    assert asked == [("musica.mp4", ["clipe.mp4"], False)]
    timeline = window.workspace.document.project.timeline
    video = [t for t in timeline.tracks if t.kind is TrackKind.VIDEO]
    cuts = video[-1].clips  # acima do vídeo da própria música
    assert len(video) == 2 and len(cuts) > 10
    assert {c.media_id for c in cuts} != {music_id}
    assert cuts[1].start == 13  # primeira batida (500 ms a 25 fps)
    assert "cortes nas batidas" in panel.status_label.text()
    assert window.workspace.history.undo_label == "montagem nas batidas"
    window.workspace.undo()
    timeline = window.workspace.document.project.timeline
    assert sum(1 for c in timeline.clips() if c.kind is TrackKind.VIDEO) == 1


def test_needs_beats_and_clips(make_window, qtbot, prompts, tmp_path):
    window = make_window(MusicAnalysis(FakeAnalyzer()))
    panel = window.editor_screen.media_panel
    window.montage._ask = lambda *args: pytest.fail("não deveria perguntar")
    panel.montage_action.trigger()
    assert panel.status_label.text() == NO_CLIPS
    prompts.media_paths.append([tmp_path / "clipe.mp4"])
    window.import_media()
    qtbot.waitUntil(lambda: panel.media_list.count() == 2, timeout=WAIT_MS)
    panel.media_list.setCurrentRow(0)
    panel.add_button.click()
    panel.montage_action.trigger()  # ainda falha antes de perguntar
    assert "não tem batidas" in panel.status_label.text()


def test_dialog_needs_a_clip_checked(qtbot):
    dialog = MontageDialog("musica.mp3", [("a", "a.mp4"), ("b", "b.mp4")], True)
    qtbot.addWidget(dialog)
    assert dialog.fill_check.isChecked() and dialog.apply_button.isEnabled()
    for row in range(2):
        dialog.clip_list.item(row).setCheckState(dialog.clip_list.item(row).checkState().Unchecked)
    assert not dialog.apply_button.isEnabled()
    dialog.clip_list.item(1).setCheckState(dialog.clip_list.item(1).checkState().Checked)
    dialog.beats_combo.setCurrentIndex(2)
    request = dialog.request("m")
    assert request.media_ids == ("b",) and request.beats_per_cut == 4 and request.fill
