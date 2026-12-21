"""Comando da montagem nas batidas: todos os cortes de uma vez, num passo de desfazer."""

from dataclasses import dataclass
from typing import ClassVar

from app.domain.music import Shot
from app.domain.project import AceClipProject
from app.domain.timeline import (
    AnimatedValue,
    Clip,
    Timeline,
    TimelineError,
    Track,
    TrackKind,
    add_clips,
    cover_clips,
    new_id,
)

DEFAULT_GAME_VOLUME = 25  # % do som dos clipes embaixo da música


@dataclass(frozen=True)
class BuildMontage:
    """Os cortes vão para uma trilha de vídeo livre em todo o trecho e o som deles para
    trilhas de áudio livres que não tenham música (arquivos só de áudio): nunca para a
    trilha da música, mesmo quando ela é a primeira."""

    label: ClassVar[str] = "montagem nas batidas"

    shots: tuple[Shot, ...]
    game_volume: int = DEFAULT_GAME_VOLUME
    fill: bool = False  # os cortes cobrem a tela (ex.: gravação 16:9 num projeto 9:16)

    def apply(self, project: AceClipProject) -> Timeline:
        if not self.shots:
            raise TimelineError("A montagem não tem cortes")
        media = project.media_by_id
        if any(shot.media_id not in media for shot in self.shots):
            raise TimelineError("Mídia não encontrada no projeto")
        if any(media[shot.media_id].info.video is None for shot in self.shots):
            raise TimelineError("A montagem só usa clipes com vídeo")
        start, end = self.shots[0].start, self.shots[-1].end
        tracks = list(project.timeline.tracks)
        video = self._free_tracks(project, tracks, TrackKind.VIDEO, start, end, 1)[0]
        streams = max(len(media[shot.media_id].info.audio) for shot in self.shots)
        audio = self._free_tracks(project, tracks, TrackKind.AUDIO, start, end, streams)
        entries = []
        added = set()
        for shot in self.shots:
            source = media[shot.media_id]
            link = new_id() if source.info.audio else None
            clip = Clip(new_id(), shot.media_id, TrackKind.VIDEO, source.info.video.index,
                        shot.start, shot.frames, shot.source_in, link)  # fmt: skip
            entries.append((video, clip))
            added.add(clip.clip_id)
            for track_id, stream in zip(audio, source.info.audio, strict=False):
                sound = Clip(new_id(), shot.media_id, TrackKind.AUDIO, stream.index, shot.start,
                             shot.frames, shot.source_in, link,
                             volume=AnimatedValue(self.game_volume))  # fmt: skip
                entries.append((track_id, sound))
        timeline = add_clips(Timeline(tuple(tracks)), entries)
        if not self.fill:
            return timeline
        size = (project.resolution.width, project.resolution.height)
        return cover_clips(timeline, media, size, added)

    @staticmethod
    def _free_tracks(
        project: AceClipProject, tracks: list[Track], kind: TrackKind, start: int, end: int,
        count: int,
    ) -> list[str]:  # fmt: skip
        """``count`` trilhas destravadas e livres em [start, end) (criadas se faltarem). As de
        áudio não podem ter música; a de vídeo fica acima de todo vídeo do trecho (a trilha de
        índice maior é desenhada por cima), para nada cobrir a montagem."""
        media = project.media_by_id
        busy = [
            index
            for index, track in enumerate(tracks)
            if track.kind is TrackKind.VIDEO
            and any(c.start < end and c.end > start for c in track.clips)
        ]
        floor = max(busy, default=-1) if kind is TrackKind.VIDEO else -1
        chosen = [
            track.track_id
            for index, track in enumerate(tracks)
            if index > floor
            and track.kind is kind
            and not track.locked
            and all(c.end <= start or c.start >= end for c in track.clips)
            and (
                kind is TrackKind.VIDEO
                or all(media[c.media_id].info.video is not None for c in track.clips)
            )
        ][:count]
        while len(chosen) < count:
            track = Track(new_id(), kind)
            tracks.append(track)
            chosen.append(track.track_id)
        return chosen
