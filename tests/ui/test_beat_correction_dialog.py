"""Diálogo "Ajustar batidas": só coleta a correção (as contas são do domínio)."""

import pytest

from app.domain.music import BeatCorrection, MusicMap
from app.ui.music.correction_dialog import BeatCorrectionDialog

pytestmark = pytest.mark.ui
SONG = "5b0f1c2e-0000-4000-8000-000000000001"
MAP = MusicMap(4000, 70.0, (300, 1157, 2014), (0.0, 0.0, 0.0), ())


@pytest.fixture
def dialog(qtbot):
    widget = BeatCorrectionDialog(SONG, "musica.mp3", MAP, None)
    qtbot.addWidget(widget)
    return widget


def test_double_tempo_half_beat_and_back_to_detected(dialog):
    assert dialog.bpm_spin.value() == 70.0 and not dialog.detected_button.isEnabled()
    dialog.double_button.click()  # análise leu metade (140 → 70)
    assert dialog.correction() == BeatCorrection(SONG, bpm_milli=140_000, anchor_ms=300)
    assert dialog.bpm_spin.value() == 140.0 and dialog.detected_button.isEnabled()
    dialog.half_button.click()
    assert dialog.correction().offset_ms == 214  # meia batida a 140 BPM
    assert dialog.offset_spin.value() == 214
    dialog.detected_button.click()
    assert dialog.correction() == BeatCorrection(SONG, offset_ms=214)


def test_typed_values_become_the_correction(dialog):
    dialog.offset_spin.setValue(-80)
    dialog.bpm_spin.setValue(128.5)
    assert dialog.correction() == BeatCorrection(
        SONG, offset_ms=-80, bpm_milli=128_500, anchor_ms=300
    )


def test_without_analysis_only_a_fixed_tempo_creates_beats(qtbot):
    widget = BeatCorrectionDialog(SONG, "musica.mp3", None, None)
    qtbot.addWidget(widget)
    assert not widget.half_button.isEnabled() and not widget.offset_spin.isEnabled()
    widget.bpm_spin.setValue(100.0)
    assert widget.correction() == BeatCorrection(SONG, bpm_milli=100_000)
    assert widget.half_button.isEnabled()
