"""Cortar silêncios: acha onde as trilhas escolhidas estão em silêncio e monta a edição.

Só calcula; quem lê o áudio (em background) é a interface, pela porta de formas de onda, e
quem aplica é ``Workspace.apply_edit``. A análise do Gameplay não é usada nem alterada.
"""

from collections.abc import Collection, Mapping
from dataclasses import dataclass, replace
from fractions import Fraction
from math import ceil, floor

from app.application.ports import PEAKS_PER_SECOND
from app.domain.project import AceClipProject, FrameRate, ProjectState
from app.domain.silence import SilenceSettings, silent_gaps, sound_intervals
from app.domain.timeline import Clip, Timeline, TrackKind
from app.domain.timeline.ripple import FrameRange, RemovedRanges, remove_ranges, track_name
from app.domain.timeline.speed import speed_map

LevelKey = tuple[str, int]  # (media_id, faixa do arquivo)


@dataclass(frozen=True)
class AudioTrackOption:
    track_id: str
    name: str
    from_recording: bool  # tem som vinculado a um vídeo (não é só música)
    muted: bool


@dataclass(frozen=True)
class RangeCut:
    """Uma edição pronta para aplicar, com o que muda (para a prévia)."""

    ranges: tuple[FrameRange, ...]
    timeline: Timeline
    markers: tuple
    overlays: tuple
    removed_frames: int
    lost_transitions: int = 0
    lost_sounds: int = 0
    lost_overlays: int = 0

    def applied_to(self, state: ProjectState) -> ProjectState:
        return replace(state, timeline=self.timeline, markers=self.markers, overlays=self.overlays)


def audio_track_options(timeline: Timeline) -> list[AudioTrackOption]:
    video_links = {
        clip.link_id
        for track in timeline.tracks
        if track.kind is TrackKind.VIDEO
        for clip in track.clips
        if clip.link_id is not None
    }
    return [
        AudioTrackOption(
            track.track_id,
            track_name(timeline, track.track_id),
            any(clip.link_id in video_links for clip in track.clips),
            track.muted,
        )
        for track in timeline.tracks
        if track.kind is TrackKind.AUDIO and track.clips
    ]


def level_keys(timeline: Timeline, track_ids: Collection[str]) -> set[LevelKey]:
    """Áudios que precisam ser lidos para analisar essas trilhas."""
    return {
        (clip.media_id, clip.stream_index)
        for track in timeline.tracks
        if track.track_id in track_ids
        for clip in track.clips
    }


def find_silent_ranges(
    timeline: Timeline,
    frame_rate: FrameRate,
    levels: Mapping[LevelKey, bytes],
    track_ids: Collection[str],
    settings: SilenceSettings,
    within: FrameRange | None = None,
) -> tuple[FrameRange, ...]:
    """Trechos em que **todas** as trilhas escolhidas estão em silêncio e pelo menos uma
    tem áudio (vazios da timeline não são silêncio)."""
    fps = frame_rate.as_float()
    sounds: dict[LevelKey, list[tuple[float, float]]] = {}
    covered, loud = [], []
    for track in timeline.tracks:
        if track.track_id not in track_ids:
            continue
        for clip in track.clips:
            key = (clip.media_id, clip.stream_index)
            if key not in sounds:
                sounds[key] = sound_intervals(levels[key], settings.threshold_db, PEAKS_PER_SECOND)
            covered.append((float(clip.start), float(clip.end)))
            loud += on_timeline(clip, sounds[key], fps)
    gaps = silent_gaps(
        covered, loud, settings.min_silence_ms / 1000 * fps, settings.margin_ms / 1000 * fps
    )
    low, high = within or (0, timeline.duration)
    ranges = ((max(low, ceil(a - 1e-6)), min(high, floor(b + 1e-6))) for a, b in gaps)
    return tuple((a, b) for a, b in ranges if b > a)


def on_timeline(
    clip: Clip, sounds: list[tuple[float, float]], fps: float
) -> list[tuple[float, float]]:
    source, per_second = float(clip.source_in), fps / float(clip.speed)
    if clip.ramp:
        times = speed_map(clip.ramp)
        zero = times.to_screen(clip.source_in)

        def place(seconds: float) -> float:
            screen = times.to_screen(Fraction(round(seconds * 1000), 1000)) - zero
            return clip.start + float(screen) * fps
    else:

        def place(seconds: float) -> float:
            return clip.start + (seconds - source) * per_second

    placed = ((place(a), place(b)) for a, b in sounds)
    return [(max(a, clip.start), min(b, clip.end)) for a, b in placed
            if b > clip.start and a < clip.end]  # fmt: skip


def plan_range_cut(
    project: AceClipProject,
    ranges: Collection[FrameRange],
    cut_tracks: Collection[str] = (),
    *,
    soften: bool = False,
) -> RangeCut:
    """A edição que tira ``ranges``: clipes, marcadores e sobreposições juntos. Levanta
    ``TimelineError`` se uma trilha travada teria de mudar."""
    removed = RemovedRanges(ranges)
    result = remove_ranges(project.timeline, removed, project.frame_rate, cut_tracks, soften=soften)
    overlays = []
    for overlay in project.overlays:
        start, end = removed.new_position(overlay.start), removed.new_position(overlay.end)
        if end > start:
            overlays.append(replace(overlay, start=start, end=end))
    markers = tuple(replace(m, frame=removed.new_position(m.frame)) for m in project.markers)
    return RangeCut(
        removed.ranges,
        result.timeline,
        markers,
        tuple(overlays),
        removed.total,
        result.lost_transitions,
        result.lost_sounds,
        len(project.overlays) - len(overlays),
    )
