"""Pontuação de destaques: momentos bem mais altos que o normal ao redor.

Em gameplay e lives, o volume sobe em lutas, explosões, sustos e gritos. A referência é a
mediana de um minuto ao redor (cada gravação tem seu próprio nível), nunca abaixo de
``baseline_floor`` (senão qualquer ruído depois de um silêncio viraria destaque). Trocas de
cena dão um bônus pequeno: numa live são raras e nem sempre interessantes.
"""

from bisect import bisect_left
from dataclasses import dataclass, replace
from fractions import Fraction
from statistics import median

from app.domain.highlights.signals import MediaSignals


@dataclass(frozen=True, slots=True)
class HighlightParams:
    baseline_window: int = 60  # segundos para cada lado da referência
    baseline_floor: float = -50.0  # LUFS
    # nível alto habitual do minuto ao redor: numa live, pausas de fala puxariam a mediana
    # para baixo e o som normal do jogo pareceria empolgante (0,5 = mediana)
    baseline_percentile: float = 0.75
    min_excitement: float = 6.0  # dB acima da referência para sugerir
    full_excitement: float = 18.0  # dB que valem nota máxima (ou o melhor da gravação)
    min_gap: int = 25  # segundos entre picos sugeridos
    pre_roll: int = 10  # segundos antes do pico
    post_roll: int = 6  # segundos depois do pico
    scene_min_score: float = 12.0
    scene_bonus: int = 10
    max_results: int = 30


@dataclass(frozen=True, slots=True)
class Highlight:
    start: Fraction  # segundos da mídia
    end: Fraction
    peak: Fraction
    score: int  # 0–100
    reasons: tuple[str, ...]
    quote: str = ""  # frase dita no momento, para revisar sem assistir

    @property
    def duration(self) -> Fraction:
        return self.end - self.start


def score_highlights(
    signals: MediaSignals, params: HighlightParams = HighlightParams()
) -> tuple[Highlight, ...]:
    """Melhores momentos, da maior nota para a menor (empate: o mais cedo primeiro)."""
    levels = signals.loudness_per_second()
    if not levels:
        return ()
    silent = _silent_seconds(signals, len(levels))
    excitement = _excitement(levels, silent, params)
    smooth = [
        sum(excitement[max(0, i - 1) : i + 2]) / len(excitement[max(0, i - 1) : i + 2])
        for i in range(len(excitement))
    ]
    peaks = _peaks(smooth, params)
    cuts = sorted(t for t, score in signals.scene_cuts if score >= params.scene_min_score)
    silences = sorted(signals.silences)
    # a nota é relativa à gravação: o melhor momento (ou 18 dB) vale 100, sem saturar
    ceiling = max([params.full_excitement] + [smooth[p] for p in peaks])
    found = [
        _highlight(peak, smooth[peak], ceiling, signals.duration, cuts, silences, params)
        for peak in peaks
    ]
    top = max((h.score for h in found), default=100)
    if top > 100:  # o bônus de cena passou de 100: redistribui sem empatar no topo
        found = [replace(h, score=40 + round((h.score - 40) * 60 / (top - 40))) for h in found]
    found.sort(key=lambda h: (-h.score, h.start))
    return tuple(found[: params.max_results])


def _silent_seconds(signals: MediaSignals, count: int) -> list[bool]:
    silent = [False] * count
    for start, end in signals.silences:
        for second in range(int(start + 0.999), min(count, int(end))):
            silent[second] = True  # só segundos inteiros dentro do silêncio
    return silent


def _excitement(levels: list[float], silent: list[bool], params: HighlightParams) -> list[float]:
    window = params.baseline_window
    result = []
    for index, level in enumerate(levels):
        if silent[index]:
            result.append(0.0)
            continue
        around = sorted(levels[max(0, index - window) : index + window + 1])
        position = min(len(around) - 1, int(params.baseline_percentile * len(around)))
        reference = around[position] if params.baseline_percentile != 0.5 else median(around)
        baseline = max(reference, params.baseline_floor)
        result.append(max(0.0, level - baseline))
    return result


def _peaks(smooth: list[float], params: HighlightParams) -> list[int]:
    candidates = [
        i
        for i, value in enumerate(smooth)
        if value >= params.min_excitement
        and value >= (smooth[i - 1] if i else 0.0)
        and value >= (smooth[i + 1] if i + 1 < len(smooth) else 0.0)
    ]
    candidates.sort(key=lambda i: (-smooth[i], i))
    chosen: list[int] = []
    for index in candidates:
        if all(abs(index - other) >= params.min_gap for other in chosen):
            chosen.append(index)
    return chosen


def _highlight(
    peak: int,
    value: float,
    ceiling: float,
    duration: float,
    cuts: list[float],
    silences: list[tuple[float, float]],
    params: HighlightParams,
) -> Highlight:
    peak_time = peak + 0.5
    start = max(0.0, peak_time - params.pre_roll)
    end = min(duration, peak_time + params.post_roll)
    # não começar nem terminar dentro de um silêncio
    for silence_start, silence_end in silences:
        if start < silence_end <= peak_time:
            start = silence_end
        if peak_time < silence_start < end:
            end = silence_start
    span = ceiling - params.min_excitement
    score = 40 + round(60 * (value - params.min_excitement) / span)
    reasons = [f"Volume {value:.0f} dB acima do normal"]
    first_cut = bisect_left(cuts, start)
    if first_cut < len(cuts) and cuts[first_cut] <= end:
        score += params.scene_bonus
        reasons.append("Troca de cena")
    return Highlight(
        start=_seconds(start),
        end=_seconds(end),
        peak=_seconds(peak_time),
        score=score,
        reasons=tuple(reasons),
    )


def _seconds(value: float) -> Fraction:
    return Fraction(round(value * 10), 10)  # décimos de segundo bastam para sugerir
