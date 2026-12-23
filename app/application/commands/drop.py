"""Soltar mídias na timeline: entram onde o mouse soltou, num passo de desfazer.

Imagem (vídeo ou foto): na trilha de vídeo sob o mouse; se o lugar estiver ocupado, no primeiro
espaço livre depois dele. O som do vídeo vai junto, no mesmo instante. Arquivo só de áudio: na
trilha de áudio sob o mouse, se estiver livre ali; senão, em outra trilha, no mesmo instante."""

from dataclasses import dataclass, replace
from typing import ClassVar

from app.application.commands.timeline import AddAudioAtCursor, AddMediaToTimeline
from app.domain.project import AceClipProject
from app.domain.timeline import Clip, Timeline, TimelineError, Track, TrackKind, new_id
from app.domain.timeline.operations import add_clips


@dataclass(frozen=True)
class DropOnTimeline:
    label: ClassVar[str] = "soltar na timeline"

    media_ids: tuple[str, ...]
    start: int
    track_id: str | None = None  # a trilha sob o mouse
    photo_frames: int | None = None  # quanto dura cada foto

    def apply(self, project: AceClipProject) -> Timeline:
        timeline, start = project.timeline, max(0, self.start)
        for media_id in self.media_ids:
            timeline, start = self._place(project, timeline, media_id, start)
        return timeline

    def _place(
        self, project: AceClipProject, timeline: Timeline, media_id: str, start: int
    ) -> tuple[Timeline, int]:
        """A timeline com a mídia e onde a próxima começa."""
        source = project.media_by_id.get(media_id)
        if source is None:
            raise TimelineError("Mídia não encontrada no projeto")
        photo = source.info.is_photo
        adding = AddMediaToTimeline(media_id, duration=self.photo_frames if photo else None)
        # o que ela ocupa sozinha: duração, faixas e vínculo já prontos
        alone = adding.apply(replace_timeline(project, Timeline()))
        clips = list(alone.clips())
        duration = clips[0].duration
        wanted = next((t for t in timeline.tracks if t.track_id == self.track_id), None)
        tracks = list(timeline.tracks)
        if source.info.video is None:
            free = wanted is not None and wanted.kind is TrackKind.AUDIO and not wanted.locked
            if free and len(clips) == 1 and _free(wanted, start, duration):
                entry = (wanted.track_id, replace(clips[0], start=start))
                return add_clips(timeline, [entry]), start + duration
            draft = replace_timeline(project, timeline)
            return AddAudioAtCursor(media_id, start).apply(draft), start + duration
        picture = wanted if wanted and wanted.kind is TrackKind.VIDEO else None
        if picture is not None and picture.locked:
            raise TimelineError("A trilha está travada")
        if picture is None:
            picture = next(
                (t for t in tracks if t.kind is TrackKind.VIDEO and not t.locked), None
            ) or _new_track(tracks, TrackKind.VIDEO)
        start = _next_free(picture, start, duration)
        entries: list[tuple[str, Clip]] = []
        used: set[str] = set()
        for clip in clips:
            clip = replace(clip, start=start)
            if clip.kind is TrackKind.VIDEO:
                entries.append((picture.track_id, clip))
                continue
            track = _sound_track(tracks, used, start, duration)
            used.add(track.track_id)
            entries.append((track.track_id, clip))
        return add_clips(Timeline(tuple(tracks)), entries), start + duration


@dataclass(frozen=True)
class _Draft:
    timeline: Timeline
    media_by_id: dict
    frame_rate: object


def replace_timeline(project: AceClipProject, timeline: Timeline) -> _Draft:
    """O que os comandos leem do projeto, com outra timeline (o projeto não muda)."""
    return _Draft(timeline, project.media_by_id, project.frame_rate)


def _new_track(tracks: list[Track], kind: TrackKind) -> Track:
    tracks.append(Track(new_id(), kind))
    return tracks[-1]


def _free(track: Track, start: int, duration: int) -> bool:
    return all(c.end <= start or c.start >= start + duration for c in track.clips)


def _next_free(track: Track, start: int, duration: int) -> int:
    for clip in track.clips:  # em ordem
        if clip.end > start and clip.start < start + duration:
            start = clip.end
    return start


def _sound_track(tracks: list[Track], used: set[str], start: int, duration: int) -> Track:
    """A trilha que o "Adicionar à timeline" usaria (a 1ª para a 1ª faixa…), se livre."""
    sounds = [t for t in tracks if t.kind is TrackKind.AUDIO and not t.locked]
    order = sounds[len(used) :] + sounds[: len(used)]
    found = (t for t in order if t.track_id not in used and _free(t, start, duration))
    return next(found, None) or _new_track(tracks, TrackKind.AUDIO)
