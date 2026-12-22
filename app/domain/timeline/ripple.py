"""Corte que fecha o espaço: tira intervalos da timeline e puxa o que vem depois.

- Vídeos e o som vinculado a eles são cortados juntos (a sincronia não muda).
- Áudio solto (música, efeito) segue inteiro: só acompanha o lugar onde começava, e é
  encurtado se passaria do áudio seguinte ou do novo fim. Trilhas em ``cut_tracks`` são
  cortadas como a gravação (ex.: microfone gravado à parte).
- ``soften``: cada emenda nova do som ganha um fade de um quadro, para o corte no meio de
  um som contínuo (o jogo, enquanto o microfone está em silêncio) não estalar.
- Uma trilha travada que teria de mudar recusa a operação inteira.

Tudo numa passada só: uma gravação longa pode ter mais de mil cortes.
"""

from bisect import bisect_right
from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass, replace
from itertools import pairwise

from app.domain.frame_rate import FrameRate
from app.domain.timeline.model import (
    Clip,
    Timeline,
    TimelineError,
    Track,
    TrackKind,
    drop_invalid_transitions,
    new_id,
)

FrameRange = tuple[int, int]  # [início, fim) em quadros da timeline


class RemovedRanges:
    """Intervalos tirados (juntados e em ordem) e para onde vai cada quadro."""

    def __init__(self, ranges: Iterable[FrameRange]) -> None:
        merged: list[FrameRange] = []
        for start, end in sorted(ranges):
            if start < 0 or end <= start:
                raise TimelineError("Intervalo de corte inválido")
            if merged and start <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
            else:
                merged.append((start, end))
        self.ranges = tuple(merged)
        self._starts = [start for start, _end in merged]
        self._before = [0]  # quadros tirados antes de cada intervalo
        for start, end in merged:
            self._before.append(self._before[-1] + end - start)

    @property
    def total(self) -> int:
        return self._before[-1]

    def new_position(self, frame: int) -> int:
        """Um quadro dentro de um intervalo tirado vai para o ponto do corte."""
        index = bisect_right(self._starts, frame) - 1
        if index < 0:
            return frame
        start, end = self.ranges[index]
        return frame - self._before[index] - (min(frame, end) - start)

    def kept(self, start: int, end: int) -> list[FrameRange]:
        """O que sobra de [start, end), nas posições antigas."""
        pieces = []
        index = max(0, bisect_right(self._starts, start) - 1)
        for cut_start, cut_end in self.ranges[index:]:
            if cut_start >= end:
                break
            if cut_end <= start:
                continue
            if cut_start > start:
                pieces.append((start, cut_start))
            start = cut_end
        if start < end:
            pieces.append((start, end))
        return pieces


@dataclass(frozen=True)
class RippleResult:
    timeline: Timeline
    lost_transitions: int
    lost_sounds: int  # áudios soltos que ficaram sem lugar


def track_name(timeline: Timeline, track_id: str) -> str:
    """``V1``, ``A2``…, como aparece na timeline."""
    counts = {TrackKind.VIDEO: 0, TrackKind.AUDIO: 0}
    for track in timeline.tracks:
        counts[track.kind] += 1
        if track.track_id == track_id:
            return f"{'V' if track.kind is TrackKind.VIDEO else 'A'}{counts[track.kind]}"
    raise TimelineError("Trilha não encontrada")


def remove_ranges(
    timeline: Timeline,
    removed: RemovedRanges,
    frame_rate: FrameRate,
    cut_tracks: Collection[str] = (),
    id_factory: Callable[[], str] = new_id,
    *,
    soften: bool = False,
) -> RippleResult:
    if not removed.ranges:
        return RippleResult(timeline, 0, 0)
    first = removed.ranges[0][0]
    for track in timeline.tracks:
        if track.locked and any(clip.end > first for clip in track.clips):
            name = track_name(timeline, track.track_id)
            raise TimelineError(
                f"A trilha {name} está travada e teria de mudar. Destrave-a para cortar."
            )
    links: dict[tuple[str, int], str] = {}

    def link_for(clip: Clip, start: int) -> str | None:
        if clip.link_id is None:
            return None
        return links.setdefault((clip.link_id, start), id_factory())

    new_end = removed.new_position(timeline.duration)
    lost_sounds = 0
    tracks = []
    for track in timeline.tracks:
        clips: list[Clip] = []
        for index, clip in enumerate(track.clips):
            if clip.end <= first:
                clips.append(clip)
            elif _keeps_whole(track, clip, cut_tracks):
                following = track.clips[index + 1].start if index + 1 < len(track.clips) else None
                limit = new_end if following is None else removed.new_position(following)
                moved = _moved(clip, removed.new_position(clip.start), limit)
                lost_sounds += moved is None
                clips += [moved] if moved else []
            else:
                edge = 1 if soften and clip.kind is TrackKind.AUDIO else 0
                clips += _pieces(clip, removed, frame_rate, link_for, id_factory, edge)
        ordered = _without_changed_cuts(track.clips, tuple(clips), removed)
        tracks.append(replace(track, clips=drop_invalid_transitions(ordered)))
    result = Timeline(tuple(tracks))
    lost = _transitions(timeline) - _transitions(result)
    return RippleResult(result, lost, lost_sounds)


def _keeps_whole(track: Track, clip: Clip, cut_tracks: Collection[str]) -> bool:
    return (
        track.kind is TrackKind.AUDIO and clip.link_id is None and track.track_id not in cut_tracks
    )


def _moved(clip: Clip, start: int, limit: int) -> Clip | None:
    duration = min(clip.duration, limit - start)
    if duration < 1:
        return None
    fade_in = min(clip.fade_in, duration)
    fade_out = min(clip.fade_out, duration - fade_in)
    return replace(clip, start=start, duration=duration, fade_in=fade_in, fade_out=fade_out)


def _pieces(
    clip: Clip, removed: RemovedRanges, frame_rate, link_for, id_factory, edge: int
) -> list[Clip]:
    """Pedaços que sobram; o fade e a transição ficam só na borda original, e as bordas
    novas ganham um fade de ``edge`` quadros."""
    pieces = []
    for number, (start, end) in enumerate(removed.kept(clip.start, clip.end)):
        duration = end - start
        fade_in = min(clip.fade_in if start == clip.start else edge, duration)
        fade_out = min(clip.fade_out if end == clip.end else edge, duration - fade_in)
        pieces.append(
            replace(
                clip,
                clip_id=clip.clip_id if number == 0 else id_factory(),
                link_id=link_for(clip, start),
                start=removed.new_position(start),
                duration=duration,
                source_in=clip.source_in + clip.source_seconds(start - clip.start, frame_rate),
                fade_in=fade_in,
                fade_out=fade_out,
                transition_out=clip.transition_out if end == clip.end else None,
            )
        )
    return pieces


def _without_changed_cuts(
    before: tuple[Clip, ...], after: tuple[Clip, ...], removed: RemovedRanges
) -> tuple[Clip, ...]:
    """Tira a transição de um corte cujo segundo lado começou a ser aparado: ela misturaria
    imagens que o usuário não escolheu e poderia não ter sobra no arquivo."""
    changed = {
        removed.new_position(left.end)
        for left, right in pairwise(before)
        if left.transition_out is not None
        and (not (kept := removed.kept(right.start, right.end)) or kept[0][0] != right.start)
    }
    return tuple(
        replace(clip, transition_out=None) if clip.transition_out and clip.end in changed else clip
        for clip in after
    )


def _transitions(timeline: Timeline) -> int:
    return sum(clip.transition_out is not None for clip in timeline.clips())
