"""Onde cada legenda aparece na timeline: o trecho da gravação passa pelos clipes que o usam.

Clipes vinculados (vídeo e áudio da mesma gravação) mostram a legenda uma vez só; dois usos
separados do mesmo trecho mostram duas vezes. A velocidade do clipe vale também para a legenda.
"""

from bisect import bisect_right
from collections.abc import Iterable
from dataclasses import dataclass
from fractions import Fraction
from math import ceil, floor

from app.domain.captions.model import Caption
from app.domain.frame_rate import FrameRate
from app.domain.timeline import Clip, Timeline, TrackKind
from app.domain.timeline.speed import speed_map

MIN_VISIBLE_MS = 300  # pedaço de legenda menor que isso, cortado pela borda do clipe, some


@dataclass(frozen=True)
class PlacedWord:
    start: int  # quadros da timeline
    end: int
    text: str


@dataclass(frozen=True)
class PlacedCaption:
    caption: Caption
    clip_id: str
    start: int  # quadros da timeline, [start, end)
    end: int
    words: tuple[PlacedWord, ...] = ()
    # a legenda como seria sem a borda do clipe (None quando ela aparece inteira): o movimento
    # continua depois de um corte em vez de recomeçar
    full: "PlacedCaption | None" = None


def captions_on_timeline(
    timeline: Timeline, captions: Iterable[Caption], frame_rate: FrameRate
) -> tuple[PlacedCaption, ...]:
    by_media: dict[str, list[Caption]] = {}
    for caption in captions:
        by_media.setdefault(caption.media_id, []).append(caption)
    ends: dict[str, list[int]] = {}
    for media_id, items in by_media.items():
        items.sort(key=lambda c: c.start_ms)  # sem sobreposição: os fins também ficam em ordem
        ends[media_id] = [c.end_ms for c in items]
    placed: list[PlacedCaption] = []
    for clip in _one_per_link(timeline):
        items = by_media.get(clip.media_id)
        if not items:
            continue
        mapper = _Mapper(clip, frame_rate)
        index = bisect_right(ends[clip.media_id], floor(mapper.low_ms))  # terminam depois
        while index < len(items) and items[index].start_ms < mapper.high_ms:
            found = _place(clip, items[index], mapper)
            if found is not None:
                placed.append(found)
            index += 1
    return tuple(sorted(placed, key=lambda p: (p.start, p.end, p.caption.caption_id)))


def _one_per_link(timeline: Timeline) -> list[Clip]:
    clips = sorted(timeline.clips(), key=lambda c: (c.kind is not TrackKind.VIDEO, c.start))
    seen: set[str] = set()
    result = []
    for clip in clips:
        if clip.link_id is not None:
            if clip.link_id in seen:
                continue
            seen.add(clip.link_id)
        result.append(clip)
    return result


class _Mapper:
    """Milissegundos da gravação → quadros da timeline para um clipe, só com inteiros:
    quadro = (num·ms + offset) / den. Exato (mesmo resultado de ``Clip.frame_at``) e rápido:
    uma live inteira tem milhares de legendas, refeitas a cada edição."""

    def __init__(self, clip: Clip, rate: FrameRate) -> None:
        scale = rate.as_fraction() / clip.speed / 1000  # quadros por milissegundo
        offset = clip.start - clip.source_in * rate.as_fraction() / clip.speed
        self.times = speed_map(clip.ramp) if clip.ramp else None
        self.clip, self.rate = clip, rate
        self.den = scale.denominator * offset.denominator
        self.num = scale.numerator * offset.denominator
        self.offset = offset.numerator * scale.denominator
        self.first, self.last = clip.start, clip.end
        self.low_ms = clip.source_in * 1000
        self.high_ms = (clip.source_in + clip.source_seconds(clip.duration, rate)) * 1000
        self.speed = clip.speed

    def shown(self, start_ms: int, end_ms: int) -> Fraction:
        """Milissegundos de tela entre os dois instantes da gravação."""
        if self.times is None:
            return (end_ms - start_ms) / self.speed
        start, end = Fraction(start_ms, 1000), Fraction(end_ms, 1000)
        return (self.times.to_screen(end) - self.times.to_screen(start)) * 1000

    def frame(self, ms: int, *, end: bool) -> int:
        """Arredonda para o quadro mais próximo (meio quadro: o início sobe, o fim desce)."""
        if self.times is not None:
            exact = self.clip.frame_at(Fraction(ms, 1000), self.rate)
            return ceil(exact - Fraction(1, 2)) if end else floor(exact + Fraction(1, 2))
        value = self.num * ms + self.offset
        if end:  # ceil(x - 1/2)
            return -((-(2 * value - self.den)) // (2 * self.den))
        return (2 * value + self.den) // (2 * self.den)  # round-half-up


def _place(clip: Clip, caption: Caption, mapper: _Mapper) -> PlacedCaption | None:
    start = max(caption.start_ms, ceil(mapper.low_ms))
    end = min(caption.end_ms, floor(mapper.high_ms))
    if end <= start:
        return None
    shown = mapper.shown(start, end)  # o tempo de tela muda com a velocidade
    whole = mapper.shown(caption.start_ms, caption.end_ms)
    if shown < min(MIN_VISIBLE_MS, whole):
        return None
    first, last = _frames(mapper, start, end)
    if last <= first:
        return None
    words = []
    for word in caption.words:
        a, b = max(word.start_ms, start), min(word.end_ms, end)
        if b > a or (a == b and start <= a < end):
            wa, wb = _frames(mapper, a, b)
            words.append(PlacedWord(wa, max(wa, wb), word.text))
    full = None
    if start > caption.start_ms or end < caption.end_ms:
        full = _whole(clip, caption, mapper)
    return PlacedCaption(caption, clip.clip_id, first, last, tuple(words), full)


def _whole(clip: Clip, caption: Caption, mapper: _Mapper) -> PlacedCaption:
    def frames(start_ms: int, end_ms: int) -> tuple[int, int]:
        first = mapper.frame(start_ms, end=False)
        return first, max(first + 1, mapper.frame(end_ms, end=True))

    words = tuple(PlacedWord(*frames(w.start_ms, w.end_ms), w.text) for w in caption.words)
    return PlacedCaption(caption, clip.clip_id, *frames(caption.start_ms, caption.end_ms), words)


def _frames(mapper: _Mapper, start_ms: int, end_ms: int) -> tuple[int, int]:
    first = max(mapper.first, mapper.frame(start_ms, end=False))
    last = min(mapper.last, max(first + 1, mapper.frame(end_ms, end=True)))
    return first, last
