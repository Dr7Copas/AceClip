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


def test_variation_replaces_and_undo_brings_the_previous_back(
    make_window, qtbot, prompts, tmp_path
):
    from app.application.use_cases import MontageRequest

    window, panel = window_with_song_and_clip(make_window, qtbot, prompts, tmp_path)
    prompts.media_paths.append([tmp_path / "outro.mp4"])
    window.import_media()
    qtbot.waitUntil(lambda: panel.media_list.count() == 3, timeout=WAIT_MS)
    panel.media_list.setCurrentRow(0)
    window.montage._ask = lambda music, song, clips, fill, parent: MontageRequest(
        music, tuple(c for c, _ in clips), 1
    )
    assert not panel.variation_action.isEnabled()
    panel.montage_action.trigger()
    assert panel.variation_action.isEnabled()

    def state():
        timeline = window.workspace.document.project.timeline
        cuts = [c for t in timeline.tracks if t.kind is TrackKind.VIDEO for c in t.clips][1:]
        return len(timeline.tracks), [(c.media_id, c.source_in) for c in cuts]

    first = state()
    panel.variation_action.trigger()
    second = state()
    assert second[0] == first[0] and second[1] != first[1]  # trocou, não empilhou
    assert window.workspace.history.undo_label == "nova variação"
    assert panel.status_label.text().startswith("Variação com")
    panel.montage_action.trigger()  # montar de novo também troca a anterior
    assert state()[0] == first[0]
    window.workspace.undo()
    window.workspace.undo()
    assert state() == first and panel.variation_action.isEnabled()
    window.workspace.undo()
    assert not panel.variation_action.isEnabled()


def test_dialog_offers_the_three_styles(qtbot):
    from app.domain.music import MontageStyle

    dialog = MontageDialog("musica.mp3", [("a", "a.mp4")], False)
    qtbot.addWidget(dialog)
    assert dialog.style_combo.count() == 3
    assert dialog.request("m").style is MontageStyle.CUTS
    dialog.style_combo.setCurrentIndex(2)
    assert dialog.request("m").style is MontageStyle.IMPACT


def test_a_montage_on_another_song_keeps_the_first(make_window, qtbot, prompts, tmp_path):
    from app.application.use_cases import MontageRequest

    window, panel = window_with_song_and_clip(make_window, qtbot, prompts, tmp_path)
    window.montage._ask = lambda music, song, clips, fill, parent: MontageRequest(
        music, tuple(c for c, _ in clips), 1
    )
    panel.montage_action.trigger()
    first = {c.clip_id for c in window.workspace.document.project.timeline.clips()}
    prompts.media_paths.append([tmp_path / "outra.mp3"])
    window.import_media()
    qtbot.waitUntil(lambda: panel.media_list.count() == 3, timeout=WAIT_MS)
    panel.media_list.setCurrentRow(2)
    panel.add_button.click()
    panel.analyze_music_action.trigger()
    qtbot.waitUntil(lambda: window.music.task is None, timeout=WAIT_MS)
    panel.montage_action.trigger()
    assert "Montagem com" in panel.status_label.text()
    now = {c.clip_id for c in window.workspace.document.project.timeline.clips()}
    assert first <= now  # a montagem da primeira música continua lá


def test_flow_dialog_asks_the_song_excerpt(qtbot):
    from PySide6.QtCore import QTime

    from app.application.use_cases.music_edits import Excerpt

    plain = MontageDialog("musica.mp3", [("a", "a.mp4")], True)
    qtbot.addWidget(plain)
    assert plain.excerpt() is None  # fora do fluxo, sem trecho (apara-se a música antes)
    dialog = MontageDialog("musica.mp3", [("a", "a.mp4")], True, song_ms=185_000)
    qtbot.addWidget(dialog)
    assert dialog.excerpt() == Excerpt(0, 185_000)  # a música inteira por padrão
    dialog.excerpt_start.setTime(QTime(0, 0, 30))
    dialog.excerpt_end.setTime(QTime(0, 1, 15))
    assert dialog.excerpt() == Excerpt(30_000, 75_000)


def test_flow_dialog_refuses_an_excerpt_that_ends_before_it_starts(qtbot):
    from PySide6.QtCore import QTime

    dialog = MontageDialog("musica.mp3", [("a", "a.mp4")], True, song_ms=185_000)
    qtbot.addWidget(dialog)
    dialog.excerpt_start.setTime(QTime(0, 1, 0))
    dialog.excerpt_end.setTime(QTime(0, 0, 30))
    assert not dialog.apply_button.isEnabled()
    dialog.excerpt_end.setTime(QTime(0, 1, 30))
    assert dialog.apply_button.isEnabled()


class FakeFootage:
    """Leitura de trechos falsa: conta chamadas e pode ficar presa até ``gate``."""

    def __init__(self, found, stored=None):
        self.found, self.stored, self.calls, self.gate = found, stored, [], None

    def analyze(self, source, on_progress=None, check_cancelled=None):
        self.calls.append(source.display_name)
        while self.gate is not None and not self.gate.is_set():
            check_cancelled()
            self.gate.wait(0.01)
        if on_progress:
            on_progress(1.0)
        return self.found

    def cached(self, source):
        return self.stored


def asking_with_avoid(qtbot, checked=True):
    def ask(music, song, clips, fill, parent):
        dialog = MontageDialog(song, clips, fill)
        qtbot.addWidget(dialog)
        dialog.beats_combo.setCurrentIndex(0)
        dialog.avoid_check.setChecked(checked)
        return dialog.request(music)

    return ask


def clip_windows(window, clip_id):
    project = window.workspace.document.project
    rate = project.frame_rate.frame_duration
    return [
        (c.source_in, c.source_in + c.duration * rate)
        for c in project.timeline.clips()
        if c.kind is TrackKind.VIDEO and c.media_id == clip_id
    ]


def test_dialog_option_to_avoid_dark_stretches_starts_off(qtbot):
    dialog = MontageDialog("musica.mp3", [("a", "a.mp4")], True)
    qtbot.addWidget(dialog)
    assert not dialog.avoid_check.isChecked() and not dialog.request("m").avoid_bad
    dialog.avoid_check.setChecked(True)
    assert dialog.request("m").avoid_bad


def test_ticked_option_reads_the_clips_first_and_keeps_dark_out(
    make_window, qtbot, prompts, tmp_path
):
    from app.application.use_cases import FootageAnalysis
    from app.domain.footage import FootageMap

    window, panel = window_with_song_and_clip(make_window, qtbot, prompts, tmp_path)
    clip_id = panel.media_list.item(1).data(0x0100)
    fake = FakeFootage(FootageMap(10.0, dark=((2.0, 4.0),)))
    window.montage._footage = FootageAnalysis(fake)
    window.montage._ask = asking_with_avoid(qtbot)
    panel.montage_action.trigger()
    assert window.montage.reading is not None  # a montagem espera a leitura
    qtbot.waitUntil(lambda: window.montage.reading is None, timeout=WAIT_MS)
    windows = clip_windows(window, clip_id)
    assert windows and all(end <= 2 or start >= 4 for start, end in windows)
    assert "Evitados: 1 trecho escuro" in panel.status_label.text()
    assert fake.calls == ["clipe.mp4"]
    panel.variation_action.trigger()  # a variação usa o mapa já lido
    assert window.montage.reading is None and fake.calls == ["clipe.mp4"]


def test_unticked_option_reads_nothing(make_window, qtbot, prompts, tmp_path):
    from app.application.use_cases import FootageAnalysis
    from app.domain.footage import FootageMap

    window, panel = window_with_song_and_clip(make_window, qtbot, prompts, tmp_path)
    fake = FakeFootage(FootageMap(10.0, dark=((2.0, 4.0),)))
    window.montage._footage = FootageAnalysis(fake)
    window.montage._ask = asking_with_avoid(qtbot, checked=False)
    panel.montage_action.trigger()
    assert window.montage.reading is None and fake.calls == []
    assert "Evitados" not in panel.status_label.text()


def test_cancelling_the_reading_builds_nothing(make_window, qtbot, prompts, tmp_path):
    import threading

    from app.application.use_cases import FootageAnalysis
    from app.domain.footage import FootageMap
    from app.ui.music.montage import READ_CANCELLED

    window, panel = window_with_song_and_clip(make_window, qtbot, prompts, tmp_path)
    fake = FakeFootage(FootageMap(10.0))
    fake.gate = threading.Event()
    window.montage._footage = FootageAnalysis(fake)
    window.montage._ask = asking_with_avoid(qtbot)
    panel.montage_action.trigger()
    assert panel.music_cancel_button.isVisibleTo(panel)
    panel.music_cancel_button.click()
    qtbot.waitUntil(lambda: window.montage.reading is None, timeout=WAIT_MS)
    assert panel.status_label.text() == READ_CANCELLED
    project = window.workspace.document.project
    assert sum(1 for c in project.timeline.clips() if c.kind is TrackKind.VIDEO) == 1


def test_a_map_already_in_the_cache_needs_no_reading(make_window, qtbot, prompts, tmp_path):
    from app.application.use_cases import FootageAnalysis
    from app.domain.footage import FootageMap

    window, panel = window_with_song_and_clip(make_window, qtbot, prompts, tmp_path)
    stored = FootageMap(10.0, dark=((1.0, 3.0),))
    fake = FakeFootage(None, stored=stored)
    window.montage._footage = FootageAnalysis(fake)
    window.montage._ask = asking_with_avoid(qtbot)
    panel.montage_action.trigger()
    assert window.montage.reading is None and fake.calls == []
    assert "Evitados: 1 trecho escuro" in panel.status_label.text()
