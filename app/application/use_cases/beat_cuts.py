"""Leva cada corte que já existe até a batida mais próxima.

O corte rola: um clipe cresce o que o outro diminui, usando a sobra dos arquivos. O vídeo não
muda de duração, nada mais sai do lugar e nenhum corte é criado. O som vinculado vai junto.
Um corte que não consegue chegar exatamente na batida fica onde estava.
"""

from bisect import bisect_left
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import pairwise

from app.domain.errors import DomainValidationError
from app.domain.project import AceClipProject
from app.domain.timeline import Clip, Timeline
from app.domain.timeline.bulk import cut_frames, with_clips
from app.domain.timeline.operations import fitted_fades

MAX_DISTANCE_MS = 5000
_SHORTEST_SECONDS = 0.1  # um clipe não fica menor que isso


@dataclass(frozen=True)
class BeatCuts:
    """Uma edição pronta para aplicar, com o que muda (para a prévia)."""

    timeline: Timeline
    ranges: tuple[tuple[int, int], ...] = ()  # de onde cada corte saiu até a batida
    moved: int = 0
    already: int = 0  # já estavam numa batida
    far: int = 0  # sem batida perto, ou a batida ficou com outro corte
    stuck: int = 0  # sem sobra no arquivo ou com outro clipe no caminho


def plan_beat_cuts(
    project: AceClipProject, beats: Sequence[int], track_id: str, distance_ms: int
) -> BeatCuts:
    """Levanta ``DomainValidationError`` (escolha inválida, trilha travada)."""
    if not 0 < distance_ms <= MAX_DISTANCE_MS:
        raise DomainValidationError("Distância fora do limite")
    timeline = project.timeline
    track = next((t for t in timeline.tracks if t.track_id == track_id), None)
    cuts = cut_frames(track.clips) if track is not None else []
    targets = _targets(cuts, beats, distance_ms / 1000 * project.frame_rate.as_float())
    wanted = {cut: beat for cut, beat in targets.items() if beat != cut}
    if not wanted:
        return BeatCuts(timeline, already=len(targets), far=len(cuts) - len(targets))
    roll = _Roll(project, track_id)
    moves = dict(wanted)
    while moves and (blocked := roll.blocked(moves)):
        for cut in blocked:
            del moves[cut]  # os vizinhos são conferidos de novo sem ele
    result = with_clips(timeline, roll.changes(moves))
    return BeatCuts(
        result,
        tuple((min(pair), max(pair)) for pair in moves.items()),
        len(moves),
        len(targets) - len(wanted),
        len(cuts) - len(targets),
        len(wanted) - len(moves),
    )


def _targets(cuts: Sequence[int], beats: Sequence[int], reach: float) -> dict[int, int]:
    """A batida mais próxima de cada corte; disputada, fica com o corte mais perto dela."""
    beats = sorted(set(beats))
    owner: dict[int, int] = {}
    for cut in cuts:
        at = bisect_left(beats, cut)
        near = beats[max(0, at - 1) : at + 1]
        if not near:
            continue
        beat = min(near, key=lambda b: abs(b - cut))
        if abs(beat - cut) > reach:
            continue
        if beat not in owner or abs(owner[beat] - beat) > abs(cut - beat):
            owner[beat] = cut
    return {cut: beat for beat, cut in owner.items()}


class _Roll:
    """Os clipes que cada corte arrasta e as regras para ele poder rolar."""

    def __init__(self, project: AceClipProject, track_id: str) -> None:
        self._project = project
        self._rate = project.frame_rate
        self._shortest = max(1, round(_SHORTEST_SECONDS * self._rate.as_float()))
        timeline = project.timeline
        groups: dict[str, list[Clip]] = {}
        for clip in timeline.clips():
            groups.setdefault(clip.link_id or clip.clip_id, []).append(clip)
        track = next(t for t in timeline.tracks if t.track_id == track_id)
        # só os grupos com um clipe na trilha dos cortes rolam
        self._rolling = {
            member.clip_id
            for clip in track.clips
            for member in groups[clip.link_id or clip.clip_id]
        }
        self._tracks = [t.clips for t in timeline.tracks if t.clips]
        cuts = set(cut_frames(track.clips))
        # numa outra trilha, um clipe solto encostado no corte criaria um buraco ou bateria
        self._loose = {
            frame
            for clips in self._tracks
            for left, right in pairwise(clips)
            if (frame := left.end) == right.start and frame in cuts
            if (left.clip_id in self._rolling) != (right.clip_id in self._rolling)
        }

    def _edges(self, clip: Clip, moves: Mapping[int, int]) -> tuple[int, int]:
        if clip.clip_id not in self._rolling:
            return clip.start, clip.end
        return moves.get(clip.start, clip.start), moves.get(clip.end, clip.end)

    def blocked(self, moves: Mapping[int, int]) -> set[int]:
        """Os cortes que não podem rolar assim (de um conflito entre dois, o que mais anda)."""
        bad = {cut for cut in moves if cut in self._loose}
        for clips in self._tracks:
            incoming = 0
            for index, clip in enumerate(clips):
                start, end = self._edges(clip, moves)
                transition = clip.transition_out
                after = transition.after_left if transition else 0
                needed = incoming + (transition.before_right if transition else 0)
                incoming = after
                following = clips[index + 1] if index + 1 < len(clips) else None
                if following is not None and end > self._edges(following, moves)[0]:
                    bad |= self._worst(moves, clip.end, following.start)
                if (start, end) == (clip.start, clip.end):
                    continue
                if end - start < max(min(self._shortest, clip.duration), needed):
                    bad |= self._worst(moves, clip.start, clip.end)
                # sobra do arquivo antes e depois, também para as transições
                left = clips[index - 1].transition_out if index else None
                head = start - (left.before_right if left else 0)
                if start < clip.start and self._source(clip, head) < 0:
                    bad |= self._worst(moves, clip.start)
                duration = self._project.media_by_id[clip.media_id].info.duration
                if end > clip.end and self._source(clip, end + after) > duration:
                    bad |= self._worst(moves, clip.end)
        return bad

    def _source(self, clip: Clip, frame: int):
        return clip.source_at(frame, self._rate)

    @staticmethod
    def _worst(moves: Mapping[int, int], *frames: int) -> set[int]:
        found = [frame for frame in frames if frame in moves]
        return {max(found, key=lambda f: abs(moves[f] - f))} if found else set()

    def changes(self, moves: Mapping[int, int]) -> dict[str, Clip]:
        result = {}
        for clips in self._tracks:
            for clip in clips:
                start, end = self._edges(clip, moves)
                if (start, end) != (clip.start, clip.end):
                    result[clip.clip_id] = replace(
                        clip,
                        start=start,
                        duration=end - start,
                        source_in=self._source(clip, start),
                        **fitted_fades(clip, end - start),
                    )
        return result
