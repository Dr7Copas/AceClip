from fractions import Fraction

import pytest

from app.domain.highlights import HighlightParams, MediaSignals, score_highlights


def signals(duration=600, base=-40.0, bursts=(), **extra):
    """Volume constante com rajadas (instante, segundos, nível), medido a cada 0,1 s."""
    values = []
    for index in range(duration * 10):
        t = index / 10
        level = base
        for at, length, loud in bursts:
            if at <= t < at + length:
                level = loud
        values.append(level)
    return MediaSignals(duration, 0.1, tuple(values), **extra)


def test_loud_moments_become_ranked_highlights_around_the_peak():
    found = score_highlights(signals(bursts=((100, 3, -28.0), (300, 3, -22.0))))

    assert [float(h.peak) for h in found] == [301.5, 101.5]
    louder, softer = found
    assert louder.score > softer.score >= 40
    assert (louder.start, louder.end) == (Fraction(2915, 10), Fraction(3075, 10))
    assert louder.reasons == ("Volume 18 dB acima do normal",)


def test_quiet_recording_and_small_bumps_give_nothing():
    assert score_highlights(signals()) == ()
    assert score_highlights(signals(bursts=((100, 3, -36.0),))) == ()  # só 4 dB
    assert score_highlights(MediaSignals(0, 0.1, ())) == ()


def test_peaks_too_close_count_once_and_results_are_capped():
    close = score_highlights(signals(bursts=((100, 2, -25.0), (110, 2, -26.0))))
    assert [float(h.peak) for h in close] == [100.5]

    many = signals(duration=3000, bursts=tuple((60 + i * 40, 2, -25.0) for i in range(60)))
    assert len(score_highlights(many, HighlightParams(max_results=5))) == 5


def test_reference_follows_the_local_level():
    # o começo é baixo e o resto alto: a mudança de nível não vira destaque em toda parte
    values = signals(duration=900, bursts=((300, 600, -20.0), (700, 3, -8.0)))
    assert [float(h.peak) for h in score_highlights(values)] == [701.5]


def test_scene_cut_inside_adds_bonus_and_reason():
    plain = score_highlights(signals(bursts=((100, 3, -30.0),)))[0]
    with_cut = score_highlights(
        signals(bursts=((100, 3, -30.0),), scene_cuts=((97.0, 30.0), (200.0, 40.0)))
    )[0]
    weak_cut = score_highlights(signals(bursts=((100, 3, -30.0),), scene_cuts=((97.0, 5.0),)))[0]

    assert with_cut.score == plain.score + 10 and "Troca de cena" in with_cut.reasons
    assert weak_cut.score == plain.score


def test_window_avoids_silence_and_media_edges():
    found = score_highlights(
        signals(bursts=((5, 2, -25.0), (400, 2, -25.0)), silences=((392.0, 397.0), (403.0, 410.0)))
    )
    by_peak = {float(h.peak): h for h in found}
    assert by_peak[5.5].start == 0
    assert (by_peak[400.5].start, by_peak[400.5].end) == (397, 403)


def test_sound_after_total_silence_is_measured_against_the_floor():
    values = signals(duration=300, base=-70.0, bursts=((150, 2, -45.0),))
    found = score_highlights(values)
    assert (len(found) == 1 and found[0].reasons == ("Volume 5 dB acima do normal",)) or not found
    assert score_highlights(signals(duration=300, base=-70.0, bursts=((150, 2, -35.0),)))


def test_invalid_signals_are_refused():
    with pytest.raises(ValueError):
        MediaSignals(10, 0, ())
    with pytest.raises(ValueError):
        MediaSignals(10, 0.1, (), silences=((5.0, 4.0),))


def test_score_is_relative_to_the_best_moment_of_the_recording():
    found = score_highlights(
        signals(duration=900, bursts=((100, 3, -10.0), (300, 3, -16.0), (500, 3, -28.0)))
    )
    assert found[0].score == 100  # 30 dB: o melhor, sem empatar com os outros
    assert found[0].score > found[1].score > found[2].score >= 40


def test_reference_is_the_usual_loud_level_not_the_median():
    # fala com pausas: 4 s alto, 6 s baixo; um pico bem acima da fala
    talk = tuple((t, 4, -30.0) for t in range(0, 600, 10) if not 296 <= t <= 306)
    values = signals(duration=600, base=-45.0, bursts=(*talk, (301, 3, -20.0)))
    assert [float(h.peak) for h in score_highlights(values)] == [302.5]
    median_based = score_highlights(values, HighlightParams(baseline_percentile=0.5))
    assert len(median_based) > 5  # com a mediana, a fala normal já vira destaque


def test_scene_bonus_never_ties_the_top():
    found = score_highlights(
        signals(duration=900, bursts=((100, 3, -10.0), (300, 3, -10.0)), scene_cuts=((99.0, 40.0),))
    )
    assert [h.score for h in found] == [100, 91]  # 40 + 60 × 60 / 70
    assert float(found[0].peak) == 101.5
