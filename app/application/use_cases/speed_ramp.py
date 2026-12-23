"""Rampa de velocidade num clipe: os modelos prontos e a edição que ela causa no projeto."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from fractions import Fraction
from itertools import pairwise

from app.domain.overlays import Overlay
from app.domain.project import AceClipProject, Marker, ProjectState
from app.domain.timeline import Clip, Ramp, SpeedPoint, Timeline, set_ramp

MIN_GAP = Fraction(1, 50)  # entre dois pontos, na janela
SHORTEST_SECONDS = Fraction(1, 5)  # do arquivo; menos que isso não dá para perceber a curva


class RampShape(StrEnum):
    SPEED_UP = "speed_up"
    SLOW_DOWN = "slow_down"
    SLOW_MIDDLE = "slow_middle"
    FAST_MIDDLE = "fast_middle"


@dataclass(frozen=True)
class CurvePoint:
    """Ponto da curva como a janela a mostra: fração do trecho do clipe (0 a 1)."""

    place: Fraction
    percent: int


Curve = tuple[CurvePoint, ...]


@dataclass(frozen=True)
class RampPlan:
    timeline: Timeline
    markers: tuple[Marker, ...]
    overlays: tuple[Overlay, ...]
    before: int  # duração do clipe, em quadros
    after: int
    missing: int  # quadros cortados do fim por falta de espaço

    def applied_to(self, state: ProjectState) -> ProjectState:
        return replace(state, timeline=self.timeline, markers=self.markers, overlays=self.overlays)


def shape(kind: RampShape, slow: int, fast: int, middle: Fraction = Fraction(1, 2)) -> Curve:
    """``middle``: onde fica o centro dos modelos com meio (ex.: o cursor)."""

    def at(place: Fraction, percent: int) -> CurvePoint:
        return CurvePoint(place, percent)

    if kind is RampShape.SPEED_UP:
        return (at(Fraction(1, 5), slow), at(Fraction(4, 5), fast))
    if kind is RampShape.SLOW_DOWN:
        return (at(Fraction(1, 5), fast), at(Fraction(4, 5), slow))
    outside, inside = (fast, slow) if kind is RampShape.SLOW_MIDDLE else (slow, fast)
    before = min(Fraction(1, 5), middle)
    after = min(Fraction(1, 5), 1 - middle)
    points = []
    if before >= 3 * MIN_GAP:  # perto da borda não cabe a descida: já começa no meio
        points += [at(middle - before, outside), at(middle - before / 3, inside)]
    else:
        points.append(at(Fraction(0), inside))
    if after >= 3 * MIN_GAP:
        points += [at(middle + after / 3, inside), at(middle + after, outside)]
    else:
        points.append(at(Fraction(1), inside))
    return tuple(points)


def percent_at(curve: Sequence[CurvePoint], place: Fraction) -> int:
    """Velocidade da curva num lugar do trecho, com a mesma suavização do clipe."""
    if not curve:
        return 100
    if place <= curve[0].place:
        return curve[0].percent
    for left, right in pairwise(curve):
        if place <= right.place:
            share = (place - left.place) / (right.place - left.place)
            eased = share * share * (3 - 2 * share)
            return round(left.percent + (right.percent - left.percent) * eased)
    return curve[-1].percent


def curve_of(project: AceClipProject, clip: Clip) -> Curve:
    """Os pontos do clipe na janela; os que ficaram fora dele depois de um corte viram as
    velocidades das bordas."""
    if not clip.ramp:
        return ()
    rate = project.frame_rate
    start, end = clip.source_in, clip.source_at(clip.end, rate)
    points = [
        CurvePoint((p.time - start) / (end - start), p.percent)
        for p in clip.ramp
        if start <= p.time <= end
    ]
    for frame, place in ((clip.start, Fraction(0)), (clip.end, Fraction(1))):
        outside = clip.ramp[0].time < start if place == 0 else clip.ramp[-1].time > end
        if outside and all(abs(p.place - place) > Fraction(1, 100) for p in points):
            points.append(CurvePoint(place, round(clip.speed_at(frame, rate) * 100)))
    if len(points) < 2:  # pedaço cortado antes do primeiro ponto ou depois do último
        return tuple(
            CurvePoint(Fraction(place), round(clip.speed_at(frame, rate) * 100))
            for place, frame in ((0, clip.start), (1, clip.end))
        )
    return tuple(sorted(points, key=lambda p: p.place))


def ramp_points(project: AceClipProject, clip: Clip, curve: Sequence[CurvePoint]) -> Ramp:
    start = clip.source_in
    length = clip.source_at(clip.end, project.frame_rate) - start
    return tuple(
        # em microssegundos: a posição veio do mouse, e a fração exata seria enorme
        SpeedPoint(Fraction(round((start + p.place * length) * 1_000_000), 1_000_000), p.percent)
        for p in sorted(curve, key=lambda p: p.place)
    )


def cursor_place(project: AceClipProject, clip: Clip, frame: int) -> Fraction | None:
    """Onde o cursor está no trecho do clipe (0 a 1), ou ``None`` se fora dele."""
    if not clip.start <= frame < clip.end:
        return None
    rate = project.frame_rate
    length = clip.source_at(clip.end, rate) - clip.source_in
    return (clip.source_at(frame, rate) - clip.source_in) / length


def plan_ramp(
    project: AceClipProject, clip_id: str, curve: Sequence[CurvePoint], push: bool
) -> RampPlan:
    """``push``: clipes seguintes, sobreposições e marcadores depois do clipe andam junto.
    Curva vazia tira a rampa. Levanta ``TimelineError``."""
    _, clip = project.timeline.find(clip_id)
    points = ramp_points(project, clip, curve) if curve else ()
    result = set_ramp(
        project.timeline, clip_id, points, project.media_by_id, project.frame_rate, push=push
    )
    after = result.timeline.find(clip_id)[1].duration
    delta = after - clip.duration if push else 0

    def moved(frame: int) -> int:
        return max(0, frame + delta) if frame >= clip.end else frame

    return RampPlan(
        result.timeline,
        tuple(replace(m, frame=moved(m.frame)) for m in project.markers),
        tuple(
            replace(o, start=moved(o.start), end=o.end + moved(o.start) - o.start)
            for o in project.overlays
        ),
        clip.duration,
        after,
        result.missing,
    )


def can_ramp(project: AceClipProject, clip: Clip) -> bool:
    if project.media_by_id[clip.media_id].info.is_photo:
        return False
    length = clip.source_at(clip.end, project.frame_rate) - clip.source_in
    return length >= SHORTEST_SECONDS
