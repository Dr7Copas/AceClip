"""Correção das batidas pelo usuário: deslocar, meia batida, andamento fixo (×2, ÷2)."""

from dataclasses import replace
from fractions import Fraction

import pytest
from tests.unit.domain.test_timeline import media

from app.domain.errors import DomainValidationError
from app.domain.music import (
    BeatCorrection,
    MusicMap,
    can_scale,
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
    return MusicMap(duration, bpm, tuple(beats))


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


def test_the_correction_is_part_of_the_state_and_leaves_with_the_media():
    song = media(name="musica.mp3", video=False)
    project = AceClipProject.create("P")
    project.add_media(song)
    before = project.state()

    def corrected(*corrections):
        return replace(before, beat_corrections=corrections)

    project.restore(corrected(BeatCorrection(song.media_id)))  # neutra: não fica
    assert project.beat_corrections == ()
    project.restore(corrected(BeatCorrection(song.media_id, offset_ms=30)))
    assert project.beat_correction(song.media_id).offset_ms == 30
    twice = [BeatCorrection(song.media_id, offset_ms=value) for value in (1, 2)]
    with pytest.raises(DomainValidationError, match="mesma mídia"):
        project.restore(corrected(*twice))
    assert project.beat_correction(song.media_id).offset_ms == 30
    project.remove_media(song.media_id)
    assert project.beat_corrections == ()
    with pytest.raises(DomainValidationError, match="não está no projeto"):
        project.restore(replace(project.state(), beat_corrections=twice[:1]))


def test_the_grid_follows_the_beats_not_the_rounded_bpm():
    period = 60_000 / 93.7
    noise = (4, -5, 2, -3, 5, 0, -4)
    exact = [410 + k * period for k in range(280)]
    beats = [round(b + noise[k % 7]) for k, b in enumerate(exact)]
    beats[:20] = [round(b + period / 2) for b in exact[:20]]  # introdução no contratempo
    heard = music(beats, bpm=94.3, duration=180_000)
    for factor in (Fraction(2), Fraction(1, 2)):
        grid = corrected_beats(scaled_tempo(None, SONG, heard, factor), heard, 180_000)
        assert len(grid) == pytest.approx(180_000 / period * factor, abs=1)
        late = [b for b in exact[20:] if b < 179_000]
        off = [min(abs(b - g) for g in grid) for b in late]
        if factor == 2:
            assert max(off) < 10
        else:
            assert sum(o < 10 for o in off) == pytest.approx(len(late) / 2, abs=1)


def test_tempo_out_of_range_is_not_scaled():
    fast = music([round(k * 60_000 / 174) for k in range(60)], bpm=174.0, duration=21_000)
    assert not can_scale(None, fast, Fraction(2)) and can_scale(None, fast, Fraction(1, 2))
    with pytest.raises(DomainValidationError, match="dobrado"):
        scaled_tempo(None, SONG, fast, Fraction(2))


def test_fine_tuning_never_changes_which_beats_are_chosen():
    heard = music([k * 500 for k in range(20)], duration=10_000)
    for base in (None, with_tempo(None, SONG, heard, 120_000)):
        for first in (1, 2, 4):
            before = corrected_beats(base, heard, 10_000, 4, first)
            assert before == tuple(range((first - 1) * 500, 10_000, 2000))
            after = corrected_beats(shifted(base, SONG, -10), heard, 10_000, 4, first)
            # a grade fixa segue até o fim do arquivo: ali pode entrar mais uma
            assert [b for b in after if b < 9_900] == [b - 10 for b in before if b >= 10]
