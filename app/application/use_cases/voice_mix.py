"""Música e voz: abaixar as trilhas escolhidas quando há fala e nivelar o volume da voz.

O resultado são keyframes de volume comuns, que o usuário pode editar. ``base`` (o volume fixo)
não muda: a conta parte dele, então aplicar de novo não abaixa duas vezes, e dá para voltar.
"""

import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass, replace
from enum import StrEnum
from math import ceil, floor, log10

from app.application.ports import PEAKS_PER_SECOND
from app.application.use_cases.silence_cut import LevelKey, audio_track_options, on_timeline
from app.domain.project import AceClipProject
from app.domain.silence import sound_intervals
from app.domain.timeline import AnimatedValue, Clip, Timeline, TimelineError
from app.domain.timeline.adjustments import Keyframe
from app.domain.timeline.ripple import FrameRange, track_name
from app.domain.voice import (
    Curve,
    DuckSettings,
    Phrase,
    check_threshold,
    clipped,
    ducking,
    gain_for,
    leveling,
    phrases_in,
    suggested_target,
)

_MICROPHONE = re.compile(r"mic|voz|voice|fala", re.IGNORECASE)
_RAMP_SECONDS = 0.2


class TrackRole(StrEnum):
    NONE = "none"
    VOICE = "voice"
    LOWER = "lower"


@dataclass(frozen=True)
class MixTrack:
    track_id: str
    name: str  # A1, A2…
    detail: str  # título da faixa ou nome do arquivo
    muted: bool
    role: TrackRole  # sugestão


@dataclass(frozen=True)
class MixSettings:
    roles: Mapping[str, TrackRole]
    threshold_db: int = -35
    duck: DuckSettings | None = DuckSettings()  # noqa: RUF009 (imutável)
    level: bool = False
    target_db: int | None = None  # ``None``: o nível do meio
    replace_animated: bool = False

    def tracks(self, role: TrackRole) -> set[str]:
        return {track_id for track_id, value in self.roles.items() if value is role}


@dataclass(frozen=True)
class VoiceMix:
    """Uma edição pronta para aplicar, com o que muda (para a prévia)."""

    timeline: Timeline
    lowered: tuple[FrameRange, ...] = ()  # onde a música fica baixa
    lowered_clips: int = 0
    leveled_clips: int = 0
    phrases: int = 0
    target_db: int | None = None
    level_range: tuple[float, float] | None = None  # da frase mais baixa à mais alta, antes
    limited: int = 0  # frases que nem com 200% chegam ao nível
    skipped: int = 0  # clipes já animados, deixados como estavam


def mix_tracks(project: AceClipProject) -> list[MixTrack]:
    """As trilhas de áudio com um papel sugerido: a voz é a faixa com nome de microfone ou,
    sem nome, a última faixa da gravação; o áudio solto é o que abaixa."""
    options = audio_track_options(project.timeline)
    first = {t.track_id: t.clips[0] for t in project.timeline.tracks if t.clips}
    titles = {}
    for option in options:
        clip = first[option.track_id]
        source = project.media_by_id[clip.media_id]
        stream = next((s for s in source.info.audio if s.index == clip.stream_index), None)
        titles[option.track_id] = (stream.title if stream else "", source.display_name)
    recorded = [o.track_id for o in options if o.from_recording and not o.muted]
    named = {track_id for track_id in recorded if _MICROPHONE.search(titles[track_id][0])}
    voices = named or set(recorded[-1:])

    def role(option) -> TrackRole:
        if option.track_id in voices:
            return TrackRole.VOICE
        loose = not option.from_recording and not option.muted
        return TrackRole.LOWER if loose else TrackRole.NONE

    return [
        MixTrack(
            option.track_id, option.name,
            " · ".join(part for part in titles[option.track_id] if part),
            option.muted, role(option),
        )
        for option in options
    ]  # fmt: skip


def plan_voice_mix(
    project: AceClipProject, levels: Mapping[LevelKey, bytes], settings: MixSettings
) -> VoiceMix:
    """Levanta ``DomainValidationError`` (escolha inválida) ou ``TimelineError`` (trilha
    travada que teria de mudar)."""
    check_threshold(settings.threshold_db)
    voices = settings.tracks(TrackRole.VOICE)
    volumes: dict[str, AnimatedValue] = {}
    result = VoiceMix(project.timeline)
    skipped: set[str] = set()
    if settings.duck is not None:
        ranges, curve = ducking(
            _speech(project, levels, voices, settings.threshold_db), settings.duck,
            project.frame_rate.as_float(),
        )  # fmt: skip
        for clip in _clips(project, settings.tracks(TrackRole.LOWER)):
            points = clipped(curve, clip.start, clip.end)
            if clip.volume.base == 0 or all(value == 100 for _frame, value in points):
                if clip.volume.animated and settings.replace_animated:
                    volumes[clip.clip_id] = AnimatedValue(clip.volume.base)
                continue
            if clip.volume.animated and not settings.replace_animated:
                skipped.add(clip.clip_id)
                continue
            volumes[clip.clip_id] = _animated(project, clip, points)
        result = replace(result, lowered=tuple(ranges), lowered_clips=len(volumes))
    if settings.level:
        result = _level(
            project, levels, settings, _clips(project, voices), volumes, skipped, result
        )
    timeline = with_volumes(project.timeline, volumes)
    return replace(result, timeline=timeline, skipped=len(skipped))


def without_animation(project: AceClipProject, track_ids: Collection[str]) -> VoiceMix:
    """Volta ao volume fixo os clipes animados dessas trilhas."""
    volumes = {
        clip.clip_id: AnimatedValue(clip.volume.base)
        for clip in _clips(project, track_ids)
        if clip.volume.animated
    }
    return VoiceMix(with_volumes(project.timeline, volumes), leveled_clips=len(volumes))


def with_volumes(timeline: Timeline, volumes: Mapping[str, AnimatedValue]) -> Timeline:
    """Troca o volume de vários clipes numa passada só."""
    tracks = []
    for track in timeline.tracks:
        if not any(clip.clip_id in volumes for clip in track.clips):
            tracks.append(track)
            continue
        if track.locked:
            name = track_name(timeline, track.track_id)
            raise TimelineError(
                f"A trilha {name} está travada e teria de mudar. Destrave-a para continuar."
            )
        clips = tuple(
            replace(clip, volume=volumes.get(clip.clip_id, clip.volume)) for clip in track.clips
        )
        tracks.append(replace(track, clips=clips))
    return Timeline(tuple(tracks))


def _clips(project: AceClipProject, track_ids: Collection[str]) -> list[Clip]:
    return [c for t in project.timeline.tracks if t.track_id in track_ids for c in t.clips]


def _speech(project, levels, voices, threshold_db: int) -> list[FrameRange]:
    fps = project.frame_rate.as_float()
    found = {}
    spoken = []
    for clip in _clips(project, voices):
        key = (clip.media_id, clip.stream_index)
        if key not in found:
            found[key] = sound_intervals(levels[key], threshold_db, PEAKS_PER_SECOND)
        spoken += [(floor(a), ceil(b)) for a, b in on_timeline(clip, found[key], fps)]
    return spoken


def _level(project, levels, settings, clips, volumes, skipped, result: VoiceMix) -> VoiceMix:
    rate, fps = project.frame_rate, project.frame_rate.as_float()
    spoken: list[tuple[Clip, list[Phrase]]] = []
    for clip in clips:
        if clip.volume.base == 0:
            continue
        start = float(clip.source_in)
        end = start + float(clip.source_seconds(clip.duration, rate))
        own = 20 * log10(clip.volume.base / 100)
        phrases = phrases_in(
            levels[(clip.media_id, clip.stream_index)], PEAKS_PER_SECOND, settings.threshold_db,
            start, end,
        )  # fmt: skip
        if not phrases:
            continue
        if clip.volume.animated and not settings.replace_animated:
            skipped.add(clip.clip_id)
            continue
        spoken.append((clip, [replace(p, level_db=p.level_db + own) for p in phrases]))
    heard = [phrase.level_db for _clip, phrases in spoken for phrase in phrases]
    if not heard:
        return result
    target = settings.target_db if settings.target_db is not None else suggested_target(heard)
    limited = 0
    for clip, phrases in spoken:
        placed = []
        for phrase in phrases:
            own = 20 * log10(clip.volume.base / 100)
            volume, short = gain_for(phrase.level_db - own, target)  # já é o volume final do clipe
            limited += short
            ((a, b),) = on_timeline(clip, [(phrase.start, phrase.end)], fps) or [(0.0, 0.0)]
            if b > a:
                placed.append((floor(a), ceil(b), volume))
        if placed:
            curve = clipped(leveling(placed, round(_RAMP_SECONDS * fps)), clip.start, clip.end)
            volumes[clip.clip_id] = _keyframes(project, clip, curve)
    return replace(
        result, leveled_clips=len(spoken), phrases=len(heard), target_db=target,
        level_range=(min(heard), max(heard)), limited=limited,
    )  # fmt: skip


def _animated(project: AceClipProject, clip: Clip, points: Curve) -> AnimatedValue:
    scaled = [(frame, value * clip.volume.base / 100) for frame, value in points]
    return _keyframes(project, clip, scaled)


def _keyframes(project: AceClipProject, clip: Clip, points: Curve) -> AnimatedValue:
    """Em quadros inteiros da timeline: é onde o painel do clipe acha e edita keyframes."""
    keys = tuple(
        Keyframe(clip.source_at(frame, project.frame_rate), round(value)) for frame, value in points
    )
    return AnimatedValue(clip.volume.base, keys)
