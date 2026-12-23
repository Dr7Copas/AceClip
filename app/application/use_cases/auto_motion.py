"""Zoom e tremida nos cortes ou onde o som fica forte, em keyframes de enquadramento comuns.

O enquadramento fixo do clipe (``base``) não muda: a conta parte dele, então aplicar de novo não
soma, e dá para voltar.
"""

from bisect import bisect_right
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace

from app.application.ports import PEAKS_PER_SECOND
from app.application.use_cases.silence_cut import LevelKey, on_timeline
from app.domain.errors import DomainValidationError
from app.domain.motion import (
    ATTACK_SECONDS,
    MIN_EVENT_SECONDS,
    Framing,
    FramingKey,
    MotionSettings,
    clear_of,
    fitted,
    loud_moments,
    pulse,
    spaced,
)
from app.domain.project import AceClipProject
from app.domain.timeline import AnimatedValue, Clip, Timeline, TrackKind
from app.domain.timeline.adjustments import Keyframe
from app.domain.timeline.bulk import cut_frames, with_clips
from app.domain.timeline.ripple import FrameRange, track_name

NAMES = ("zoom", "focus_x", "focus_y")
MotionEvent = tuple[int, int, int, MotionSettings]  # início, fim, quadros de subida, efeito


@dataclass(frozen=True)
class MotionPlan:
    """O que o usuário escolheu na janela."""

    track_id: str  # trilha de vídeo
    on_cuts: bool = True
    loud_track_id: str | None = None  # trilha de áudio dos sons fortes
    above_db: int = 6
    interval_ms: int = 2000  # tempo mínimo entre dois efeitos
    motion: MotionSettings = field(default_factory=MotionSettings)
    replace_animated: bool = False
    on_beats: bool = False  # nas batidas mostradas na timeline


@dataclass(frozen=True)
class AutoMotion:
    """Uma edição pronta para aplicar, com o que muda (para a prévia)."""

    timeline: Timeline
    ranges: tuple[FrameRange, ...] = ()
    clips: int = 0
    cuts: int = 0
    loud: int = 0
    limited: int = 0  # efeitos em que o zoom parou no máximo
    skipped: int = 0  # clipes já animados, deixados como estavam
    crowded: int = 0  # cortes sem efeito por estarem perto demais de outro efeito
    beats: int = 0
    shortened: int = 0  # efeitos encurtados para caber antes do seguinte
    hurried: int = 0  # batidas juntas demais para o efeito, ou perto demais de um corte


def video_track_options(timeline: Timeline) -> list[tuple[str, str]]:
    """``(id, nome)`` das trilhas de vídeo com clipes, a principal primeiro."""
    return [
        (track.track_id, track_name(timeline, track.track_id))
        for track in timeline.tracks
        if track.kind is TrackKind.VIDEO and track.clips
    ]


def plan_auto_motion(
    project: AceClipProject,
    levels: Mapping[LevelKey, bytes],
    plan: MotionPlan,
    beats: Sequence[int] = (),
) -> AutoMotion:
    """``beats``: quadros das batidas; o tempo mínimo não vale para elas (o usuário já escolheu
    de quantas em quantas). Entre batidas próximas, o efeito encurta. Levanta
    ``DomainValidationError`` (escolha inválida, trilha travada)."""
    if not 1 <= plan.above_db <= 24 or not 0 <= plan.interval_ms <= 60_000:
        raise DomainValidationError("Sensibilidade ou intervalo fora do limite")
    fps = project.frame_rate.as_float()
    length = max(2, round(plan.motion.duration_ms / 1000 * fps))
    attack = max(1, round(ATTACK_SECONDS * fps))
    shortest = max(2, round(MIN_EVENT_SECONDS * fps))
    clips = _clips(project, plan.track_id)
    moments = [(frame, True) for frame in cut_frames(clips)] if plan.on_cuts else []
    if plan.loud_track_id is not None:
        moments += _loud(project, levels, plan)
    placed: dict[str, list[MotionEvent]] = {}
    ranges: list[FrameRange] = []
    counts = {True: 0, False: 0}
    skipped = set()
    placed_beats = shortened = 0
    gap = max(round(plan.interval_ms / 1000 * fps), length + attack + 1)
    usable = []
    for frame, is_cut in moments:
        clip = _clip_at(clips, frame)
        if clip is not None and clip.end - frame >= shortest and _size(project, clip):
            usable.append((frame, is_cut))
    on_beat, hurried = _on_beats(project, clips, beats if plan.on_beats else (), attack, shortest)
    usable = [moment for moment in usable if moment[0] not in on_beat]
    kept = spaced(clear_of(usable, on_beat, gap), gap)
    crowded = sum(is_cut for _frame, is_cut in set(usable) - set(kept))
    moments = sorted([*kept, *((frame, False) for frame in on_beat)])
    for number, (frame, is_cut) in enumerate(moments):
        clip = _clip_at(clips, frame)
        if _animated(clip) and not plan.replace_animated:
            skipped.add(clip.clip_id)
            continue
        rise = 0 if is_cut else min(attack, frame - clip.start)
        end = min(clip.end, frame + length)
        if number + 1 < len(moments):  # o seguinte começa a subir antes da hora dele
            room = moments[number + 1][0] - attack - 1
            shortened += room < end
            end = min(end, room)
        placed.setdefault(clip.clip_id, []).append((frame - rise, end, rise, plan.motion))
        ranges.append((frame - rise, end))
        if frame in on_beat:
            placed_beats += 1
        else:
            counts[is_cut] += 1
    changes, limited = {}, 0
    for clip in clips:
        if clip.clip_id in placed:
            changes[clip.clip_id], reached = _moving(project, clip, placed[clip.clip_id])
            limited += reached
        elif _animated(clip) and plan.replace_animated:
            changes[clip.clip_id] = _fixed(clip)
    return AutoMotion(
        with_clips(project.timeline, changes), tuple(ranges), len(placed), counts[True],
        counts[False], limited, len(skipped), crowded, placed_beats,
        shortened, hurried,
    )  # fmt: skip


def _on_beats(
    project: AceClipProject, clips, beats: Sequence[int], attack: int, shortest: int
) -> tuple[list[int], int]:
    """As batidas com lugar para o efeito nesta trilha, e quantas ficaram sem."""
    kept: list[int] = []
    hurried = 0
    for frame in beats:
        clip = _clip_at(clips, frame)
        if clip is None or not _size(project, clip):
            continue
        close = kept and frame - kept[-1] < shortest + attack + 1
        if close or clip.end - frame < shortest:
            hurried += 1
        else:
            kept.append(frame)
    return kept, hurried


def punch_clip(
    project: AceClipProject, clip: Clip, motion: MotionSettings, replace_animated: bool
) -> AutoMotion:
    """O mesmo efeito no começo de um clipe só, haja ou não um corte ali."""
    fps = project.frame_rate.as_float()
    if _animated(clip) and not replace_animated:
        return AutoMotion(project.timeline, skipped=1)
    if clip.duration < max(2, round(MIN_EVENT_SECONDS * fps)) or not _size(project, clip):
        return AutoMotion(project.timeline)
    end = min(clip.end, clip.start + max(2, round(motion.duration_ms / 1000 * fps)))
    moved, limited = _moving(project, clip, [(clip.start, end, 0, motion)])
    timeline = with_clips(project.timeline, {clip.clip_id: moved})
    return AutoMotion(timeline, ((clip.start, end),), 1, limited=limited)


def punch_moments(
    project: AceClipProject,
    track_id: str,
    moments: Sequence[tuple[int, MotionSettings]],
    replace_animated: bool,
) -> AutoMotion:
    """Um efeito com força própria em cada momento (em ordem). ``loud``: quantos entraram;
    ``hurried``: os sem lugar antes do seguinte ou do fim do clipe."""
    fps = project.frame_rate.as_float()
    attack = max(1, round(ATTACK_SECONDS * fps))
    shortest = max(2, round(MIN_EVENT_SECONDS * fps))
    clips = _clips(project, track_id)
    placed: dict[str, list[MotionEvent]] = {}
    ranges: list[FrameRange] = []
    skipped, hurried, last = set(), 0, 0
    for number, (frame, motion) in enumerate(moments):
        clip = _clip_at(clips, frame)
        if clip is None or not _size(project, clip):
            continue
        if _animated(clip) and not replace_animated:
            skipped.add(clip.clip_id)
            continue
        end = min(clip.end, frame + max(2, round(motion.duration_ms / 1000 * fps)))
        if number + 1 < len(moments):
            end = min(end, moments[number + 1][0] - attack - 1)
        rise = min(attack, frame - clip.start)
        if end - frame < shortest or frame - rise < last:
            hurried += 1
            continue
        placed.setdefault(clip.clip_id, []).append((frame - rise, end, rise, motion))
        ranges.append((frame - rise, end))
        last = end + 1
    changes, limited = {}, 0
    for clip in clips:
        if clip.clip_id in placed:
            changes[clip.clip_id], reached = _moving(project, clip, placed[clip.clip_id])
            limited += reached
    return AutoMotion(
        with_clips(project.timeline, changes), tuple(ranges), len(placed), loud=len(ranges),
        limited=limited, skipped=len(skipped), hurried=hurried,
    )  # fmt: skip


def without_motion(project: AceClipProject, track_id: str) -> AutoMotion:
    """Volta ao enquadramento fixo os clipes animados dessa trilha."""
    changes = {c.clip_id: _fixed(c) for c in _clips(project, track_id) if _animated(c)}
    return AutoMotion(with_clips(project.timeline, changes), clips=len(changes))


def _clips(project: AceClipProject, track_id: str) -> tuple[Clip, ...]:
    return next((t.clips for t in project.timeline.tracks if t.track_id == track_id), ())


def _clip_at(clips: tuple[Clip, ...], frame: int) -> Clip | None:
    """Os clipes de uma trilha estão em ordem."""
    index = bisect_right(clips, frame, key=lambda clip: clip.start) - 1
    return clips[index] if index >= 0 and frame < clips[index].end else None


def _loud(project, levels, plan: MotionPlan) -> list[tuple[int, bool]]:
    rate = project.frame_rate
    clips = _clips(project, plan.loud_track_id)
    spans = []
    for clip in clips:
        start = float(clip.source_in)
        end = start + float(clip.source_seconds(clip.duration, rate))
        spans.append((levels[(clip.media_id, clip.stream_index)], start, end))
    found = loud_moments(spans, PEAKS_PER_SECOND, plan.above_db)
    return [
        (int(start + 1e-6), False)
        for clip, seconds in zip(clips, found, strict=True)
        for start, _end in on_timeline(clip, [(s, s + 0.01) for s in seconds], rate.as_float())
    ]


def _size(project: AceClipProject, clip: Clip) -> tuple[int, int] | None:
    if clip.stack is not None:  # o zoom vale sobre a tela já montada
        return project.resolution.width, project.resolution.height
    video = project.media_by_id[clip.media_id].info.video
    return video.display_size if video is not None else None


def _animated(clip: Clip) -> bool:
    return any(getattr(clip, name).animated for name in NAMES)


def _fixed(clip: Clip) -> Clip:
    return replace(clip, **{name: AnimatedValue(getattr(clip, name).base) for name in NAMES})


def _moving(project, clip: Clip, events: Sequence[MotionEvent]) -> tuple[Clip, int]:
    canvas = (project.resolution.width, project.resolution.height)
    width, height = fitted(_size(project, clip), canvas)
    framing = Framing(width, height, *(getattr(clip, name).base for name in NAMES))
    keys: list[FramingKey] = []
    limited = 0
    for start, end, rise, motion in events:
        found, reached = pulse(
            framing, motion, canvas, end - start, rise, project.frame_rate.as_float()
        )
        keys += [replace(key, frame=start + key.frame) for key in found]
        limited += reached
    values = {}
    for name in NAMES:
        base = getattr(clip, name).base
        points = [(key.frame, getattr(key, name)) for key in keys]
        moves = any(value != base for _frame, value in points)
        # em quadros inteiros da timeline: é onde o painel do clipe acha e edita keyframes
        values[name] = AnimatedValue(
            base,
            tuple(Keyframe(clip.source_at(f, project.frame_rate), v) for f, v in points)
            if moves
            else (),
        )
    return replace(clip, **values), limited
