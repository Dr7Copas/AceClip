"""Sons da biblioteca nos cortes ou marcadores, com o ponto forte de cada som em cima deles.

O resultado são clipes de áudio comuns numa trilha própria. As mídias novas entram no projeto na
mesma edição, para um só Desfazer tirar tudo.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from fractions import Fraction

from app.application.use_cases.library import media_at
from app.domain.errors import DomainValidationError
from app.domain.media import MediaSource
from app.domain.motion import clear_of, spaced
from app.domain.project import AceClipProject, ProjectState
from app.domain.timeline import AnimatedValue, Clip, Timeline, TimelineError, Track, TrackKind
from app.domain.timeline.bulk import cut_frames
from app.domain.timeline.model import max_duration_frames, new_id
from app.domain.timeline.ripple import track_name

_FADE = 3  # quadros, onde um som é encurtado
_NEAR_SECONDS = 0.5  # um som já posto a até isso de um corte é o som desse corte


class CutRule(StrEnum):
    ALL = "all"
    TRANSITION = "transition"
    PLAIN = "plain"
    NONE = "none"


@dataclass(frozen=True)
class ChosenSound:
    name: str
    source: MediaSource  # já lido; pode ainda não estar no projeto
    sync_seconds: float = 0.0


@dataclass(frozen=True)
class SoundPlan:
    """O que o usuário escolheu na janela."""

    track_id: str  # trilha de vídeo dos cortes
    cuts: CutRule = CutRule.ALL
    on_markers: bool = False
    interval_ms: int = 1000
    volume: int = 60
    earlier_ms: int = 0  # ajuste fino: adianta (ou atrasa, negativo) todos os sons
    replace_existing: bool = False  # tira antes os clipes dos sons escolhidos
    on_beats: bool = False  # nas batidas mostradas na timeline


@dataclass(frozen=True)
class CutSounds:
    """Uma edição pronta para aplicar, com o que muda (para a prévia)."""

    timeline: Timeline
    new_media: tuple[MediaSource, ...] = ()
    ranges: tuple[tuple[int, int], ...] = ()
    placed: int = 0
    shortened: int = 0  # encurtados para não tocarem por cima do vizinho
    crowded: int = 0  # momentos sem som pelo tempo mínimo
    kept: int = 0  # momentos que já tinham um dos sons escolhidos
    removed: int = 0

    def applied_to(self, state: ProjectState) -> ProjectState:
        return replace(state, media=(*state.media, *self.new_media), timeline=self.timeline)


def plan_cut_sounds(
    project: AceClipProject,
    sounds: Sequence[ChosenSound],
    plan: SoundPlan,
    beats: Sequence[int] = (),
) -> CutSounds:
    """Os sons se alternam na ordem escolhida. O tempo mínimo não vale para ``beats`` (o usuário
    já escolheu de quantas em quantas). Levanta ``DomainValidationError``."""
    if not sounds:
        raise DomainValidationError("Marque pelo menos um som.")
    if not (0 <= plan.interval_ms <= 60_000 and -3000 <= plan.earlier_ms <= 3000):
        raise DomainValidationError("Tempo fora do limite")
    timeline, total = project.timeline, project.timeline.duration
    fps = project.frame_rate.as_float()
    known = [media_at(project, sound.source.path) or sound.source for sound in sounds]
    for sound, source in zip(sounds, known, strict=True):
        if source.info.video is not None or not source.info.audio:
            raise DomainValidationError(f"“{sound.name}” não é um arquivo só de áudio.")
        if max_duration_frames(source, Fraction(0), project.frame_rate) < 1:
            raise DomainValidationError(f"“{sound.name}” é mais curto que um quadro.")
    chosen = {source.media_id for source in known}
    removed = 0
    if plan.replace_existing:
        timeline, removed = _without(timeline, chosen)
    on_beat = {f for f in beats if f < total} if plan.on_beats else set()
    moments = sorted(on_beat.union(_moments(project, plan)))
    syncs = {s.media_id: sound.sync_seconds for s, sound in zip(known, sounds, strict=True)}
    reach = max(_NEAR_SECONDS, abs(plan.earlier_ms) / 1000 + 0.05) * fps
    taken = _with_sound(moments, timeline, syncs, project.frame_rate, reach)
    gap = max(1, round(plan.interval_ms / 1000 * fps))
    free = [(f, True) for f in moments if f not in taken]
    fixed = sorted(on_beat | taken)
    others = [m for m in free if m[0] not in on_beat]
    apart = spaced(clear_of(others, fixed, gap), gap)
    kept = sorted([*(f for f in on_beat if f not in taken), *(f for f, _ in apart)])

    clips: list[Clip] = []
    shortened = 0
    previous = None
    for number, moment in enumerate(kept):
        sound, source = sounds[number % len(sounds)], known[number % len(sounds)]
        wanted = moment - round((sound.sync_seconds + plan.earlier_ms / 1000) * fps)
        # a entrada de um som ocupa no máximo metade do espaço desde o anterior: ele é ouvido
        limit = 0 if previous is None else previous + max(1, (moment - previous) // 2)
        start = max(wanted, limit)
        previous = moment
        skipped = (start - wanted) / project.frame_rate.as_fraction()
        length = min(max_duration_frames(source, skipped, project.frame_rate), total - start)
        if length < 1:
            continue
        shortened += start > wanted
        if clips and clips[-1].end > start:
            last = clips[-1]
            length_before = start - last.start
            if length_before < 1:
                continue
            fade = min(_FADE, length_before - min(last.fade_in, length_before))
            clips[-1] = replace(last, duration=length_before, fade_out=fade,
                                fade_in=min(last.fade_in, length_before))  # fmt: skip
            shortened += 1
        clips.append(
            Clip(
                new_id(), source.media_id, TrackKind.AUDIO, source.info.audio[0].index, start,
                length, skipped, volume=AnimatedValue(plan.volume),
                fade_in=min(_FADE, length) if skipped else 0,
            )
        )  # fmt: skip
    if clips:
        track = Track(new_id(), TrackKind.AUDIO, tuple(clips))
        timeline = Timeline((*timeline.tracks, track))
    used = {clip.media_id for clip in clips}
    here = {source.media_id for source in project.media}
    new_media = {s.media_id: s for s in known if s.media_id in used - here}
    return CutSounds(
        timeline, tuple(new_media.values()), tuple((c.start, c.end) for c in clips), len(clips),
        shortened, len(free) - len(kept), len(taken), removed,
    )  # fmt: skip


def without_sounds(project: AceClipProject, paths: Collection) -> CutSounds:
    """Tira da timeline todos os clipes desses sons (os postos à mão também). As mídias
    continuam no projeto."""
    found = [media_at(project, path) for path in paths]
    timeline, removed = _without(project.timeline, {s.media_id for s in found if s is not None})
    return CutSounds(timeline, removed=removed)


def _moments(project: AceClipProject, plan: SoundPlan) -> list[int]:
    track = next((t for t in project.timeline.tracks if t.track_id == plan.track_id), None)
    frames: set[int] = set()
    if track is not None and plan.cuts is not CutRule.NONE:
        only = {CutRule.TRANSITION: True, CutRule.PLAIN: False}.get(plan.cuts)
        frames.update(cut_frames(track.clips, only))
    if plan.on_markers:
        frames.update(m.frame for m in project.markers if m.frame < project.timeline.duration)
    return sorted(frames)


def _with_sound(moments, timeline: Timeline, syncs, frame_rate, reach: float) -> set[int]:
    """Os momentos que já têm um dos sons: o mais próximo do ponto forte de cada clipe (a cauda
    de um som longo por cima do corte seguinte não conta)."""
    taken = set()
    for clip in timeline.clips():
        if clip.media_id in syncs and moments:
            strong = clip.frame_at(Fraction(syncs[clip.media_id]), frame_rate)
            nearest = min(moments, key=lambda frame: abs(frame - strong))
            if abs(nearest - strong) <= reach:
                taken.add(nearest)
    return taken


def _without(timeline: Timeline, media_ids: set[str]) -> tuple[Timeline, int]:
    """Sem esses clipes de áudio; uma trilha que fica vazia sai junto."""
    tracks, removed = [], 0
    for track in timeline.tracks:
        kept = tuple(
            c for c in track.clips if c.kind is not TrackKind.AUDIO or c.media_id not in media_ids
        )
        if len(kept) == len(track.clips):
            tracks.append(track)
            continue
        if track.locked:
            raise TimelineError(
                f"A trilha {track_name(timeline, track.track_id)} está travada e teria de mudar. "
                "Destrave-a para continuar."
            )
        removed += len(track.clips) - len(kept)
        if kept:
            tracks.append(replace(track, clips=kept))
    return Timeline(tuple(tracks)), removed
