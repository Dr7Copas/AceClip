"""Correção das batidas pelo usuário: deslocar, meia batida, andamento fixo (×2, ÷2)."""

from fractions import Fraction

import pytest
from tests.unit.domain.test_timeline import media

from app.domain.errors import DomainValidationError
from app.domain.music import (
    BeatCorrection,
    MusicMap,
    corrected_beats,
    current_bpm,
    detected_tempo,
    half_beat,
    scaled_tempo,
    shifted,
    with_tempo,
)
from app.domain.project import AceClipProject

SONG = "5b0f1c2e-0000-4000-8000-000000000001"


def music(beats=(500, 1000, 1500, 2000), bpm=120.0, duration=2500):
    return MusicMap(duration, bpm, tuple(beats), tuple(0.0 for _ in beats), ())


def test_without_correction_beats_are_the_detected_ones():
    assert corrected_beats(None, music(), 2500) == (500, 1000, 1500, 2000)
    assert corrected_beats(None, None, 2500) == ()


def test_offset_moves_detected_beats_and_drops_those_outside():
    assert corrected_beats(BeatCorrection(SONG, offset_ms=600), music(), 2500) == (
        1100, 1600, 2100,
    )  # fmt: skip
    assert corrected_beats(BeatCorrection(SONG, offset_ms=-600), music(), 2500) == (400, 900, 1400)


def test_fixed_tempo_grid_runs_both_ways_from_the_anchor_without_a_map():
    grid = BeatCorrection(SONG, offset_ms=10, bpm_milli=100_000, anchor_ms=1000)  # 600 ms
    assert corrected_beats(grid, None, 3000) == (410, 1010, 1610, 2210, 2810)
    assert grid.period_ms == Fraction(600)
    odd = BeatCorrection(SONG, bpm_milli=140_000, anchor_ms=0)  # 428,57… ms
    assert corrected_beats(odd, None, 1300) == (0, 429, 857, 1286)  # sem acumular erro


def test_half_beat_toggles():
    once = half_beat(None, SONG, music())
    assert once.offset_ms == 250
    twice = half_beat(once, SONG, music())
    assert twice.offset_ms == 0 and twice.neutral


def test_tempo_double_and_half_anchor_on_the_first_detected_beat():
    double = scaled_tempo(None, SONG, music(), Fraction(2))
    assert (double.bpm_milli, double.anchor_ms) == (240_000, 500)
    assert corrected_beats(double, music(), 1500)[:3] == (0, 250, 500)
    back = scaled_tempo(double, SONG, music(), Fraction(1, 2))
    assert (back.bpm_milli, back.anchor_ms) == (120_000, 500)  # mantém a âncora
    assert current_bpm(back, music()) == 120.0
    plain = detected_tempo(shifted(back, SONG, 40), SONG)
    assert (plain.bpm_milli, plain.anchor_ms, plain.offset_ms) == (None, 0, 40)


def test_limits_are_kept():
    assert shifted(None, SONG, 99_999).offset_ms == 10_000
    assert with_tempo(None, SONG, None, 1_000_000).bpm_milli == 300_000
    with pytest.raises(DomainValidationError):
        half_beat(None, SONG, None)
    for bad in (
        dict(offset_ms=10_001), dict(offset_ms=True), dict(bpm_milli=29_999),
        dict(anchor_ms=5), dict(bpm_milli=120_000, anchor_ms=-1),
    ):  # fmt: skip
        with pytest.raises(DomainValidationError):
            BeatCorrection(SONG, **bad)
    with pytest.raises(DomainValidationError):
        BeatCorrection("nao-e-uuid")


def test_project_keeps_one_correction_per_media_and_drops_it_with_the_media():
    song = media(name="musica.mp3", video=False)
    project = AceClipProject.create("P")
    project.add_media(song)
    before = project.state()
    project.set_beat_correction(BeatCorrection(song.media_id, offset_ms=20))
    project.set_beat_correction(BeatCorrection(song.media_id, offset_ms=30))
    assert project.beat_correction(song.media_id).offset_ms == 30
    assert len(project.beat_corrections) == 1
    project.set_beat_correction(BeatCorrection(song.media_id))  # neutra: some
    assert project.beat_corrections == ()
    project.set_beat_correction(BeatCorrection(song.media_id, offset_ms=30))
    after = project.state()
    project.restore(before)
    assert project.beat_corrections == ()
    project.restore(after)
    project.remove_media(song.media_id)
    assert project.beat_corrections == ()
    with pytest.raises(DomainValidationError, match="não está no projeto"):
        project.set_beat_correction(BeatCorrection(song.media_id, offset_ms=5))
