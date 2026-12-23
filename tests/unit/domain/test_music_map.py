"""Análise musical sobre volume sintético por faixa (sem FFmpeg)."""

import pytest

from app.domain.music import HOP, SAMPLE_RATE, BandLevels, MusicMap, analyze_levels

H = HOP / SAMPLE_RATE
QUIET = -60.0


class Bands:
    def __init__(self, seconds: float, floor: float = QUIET):
        n = int(seconds / H)
        self.values = {name: [floor] * n for name in ("low", "mid", "high", "full")}

    def hit(self, seconds: float, bands: tuple[str, ...], peak: float = -10.0) -> None:
        start = round(seconds / H)
        for name in (*bands, "full"):
            values = self.values[name]
            for k in range(8):  # ataque seco, caindo 6 dB por quadro
                if start + k < len(values):
                    values[start + k] = max(values[start + k], peak - 6 * k)

    def levels(self) -> BandLevels:
        return BandLevels(**{k: tuple(v) for k, v in self.values.items()})


def f_measure(found_ms, truth_s, window=0.07):
    found = [ms / 1000 for ms in found_ms]
    used, hits = set(), 0
    for beat in truth_s:
        near = [(abs(f - beat), k) for k, f in enumerate(found) if k not in used]
        near = [item for item in near if item[0] <= window]
        if near:
            used.add(min(near)[1])
            hits += 1
    precision, recall = hits / len(found), hits / len(truth_s)
    return 2 * precision * recall / (precision + recall) if hits else 0.0


def steady(bpm, seconds=30.0):
    bands, beats, t = Bands(seconds), [], 0.5
    while t < seconds - 0.3:
        beats.append(t)
        bands.hit(t, ("low", "mid", "high"))
        t += 60 / bpm
    return bands, beats


@pytest.mark.parametrize("bpm", [70, 100, 128, 174])
def test_steady_tempo_and_beats(bpm):
    bands, beats = steady(bpm)
    result = analyze_levels(bands.levels())
    assert result.bpm == pytest.approx(bpm, rel=0.02)
    assert f_measure(result.beats_ms, beats) >= 0.95


def test_tempo_change_follows_local_tempo():
    bands, beats, t = Bands(30.0), [], 0.5
    while t < 29.7:
        bpm = 100 if t < 15 else 128
        beats.append(t)
        bands.hit(t, ("low",))
        bands.hit(t + 30 / bpm, ("high",), peak=-14.0)  # chimbal no contratempo
        t += 60 / bpm
    result = analyze_levels(bands.levels())
    assert f_measure(result.beats_ms, beats) >= 0.95


def test_half_time_pattern_reads_as_half_tempo():
    """Ambiguidade documentada na 5.1: trap a 140 com bumbo no 1 e caixa no 3 sai a ~70."""
    bands, t, n = Bands(30.0), 0.5, 0
    p = 60 / 140
    while t < 29.7:
        if n % 4 == 0:
            bands.hit(t, ("low",))
        if n % 4 == 2:
            bands.hit(t, ("mid",))
        bands.hit(t + p / 2, ("high",), peak=-20.0)
        t += p
        n += 1
    assert analyze_levels(bands.levels()).bpm == pytest.approx(70, rel=0.03)


def test_cancellation():
    bands, _ = steady(120)

    class Stop(Exception):
        pass

    calls = []

    def cancel():
        calls.append(1)
        if len(calls) > 3:
            raise Stop

    with pytest.raises(Stop):
        analyze_levels(bands.levels(), check_cancelled=cancel)


def test_empty_or_silent_audio_has_no_beats():
    assert analyze_levels(BandLevels((), (), (), ())) == MusicMap(0, 0.0, ())
    assert analyze_levels(Bands(20.0).levels()).beats_ms == ()


def test_map_validates_beats():
    with pytest.raises(ValueError):
        MusicMap(1000, 120.0, (500, 100))
