"""Comando da montagem nas batidas: todos os cortes de uma vez, num passo de desfazer."""

from dataclasses import dataclass, replace
from typing import ClassVar

from app.domain.music import MontageStyle, Shot, fade_fits, pulse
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
    style: MontageStyle = MontageStyle.CUTS
    beats: tuple[int, ...] = ()  # quadros das batidas (para o pulso)
    strong: frozenset[int] = frozenset()  # cortes com fade (estilo impacto)
    replaces: frozenset[str] = frozenset()  # clipes da montagem anterior, tirados antes

    def apply(self, project: AceClipProject) -> Timeline:
        if not self.shots:
            raise TimelineError("A montagem não tem cortes")
        media = project.media_by_id
        if any(shot.media_id not in media for shot in self.shots):
            raise TimelineError("Mídia não encontrada no projeto")
        if any(media[shot.media_id].info.video is None for shot in self.shots):
            raise TimelineError("A montagem só usa clipes com vídeo")
        start, end = self.shots[0].start, self.shots[-1].end
        tracks = [
            replace(track, clips=tuple(c for c in track.clips if c.clip_id not in self.replaces))
            for track in project.timeline.tracks
        ]
        video = self._free_tracks(project, tracks, TrackKind.VIDEO, start, end, 1)[0]
        streams = max(len(media[shot.media_id].info.audio) for shot in self.shots)
        audio = self._free_tracks(project, tracks, TrackKind.AUDIO, start, end, streams)
        entries = []
        added = set()
        videos: list[str] = []  # na ordem dos cortes
        for shot in self.shots:
            source = media[shot.media_id]
            link = new_id() if source.info.audio else None
            clip = Clip(new_id(), shot.media_id, TrackKind.VIDEO, source.info.video.index,
                        shot.start, shot.frames, shot.source_in, link)  # fmt: skip
            entries.append((video, clip))
            added.add(clip.clip_id)
            videos.append(clip.clip_id)
            for track_id, stream in zip(audio, source.info.audio, strict=False):
                sound = Clip(new_id(), shot.media_id, TrackKind.AUDIO, stream.index, shot.start,
                             shot.frames, shot.source_in, link,
                             volume=AnimatedValue(self.game_volume))  # fmt: skip
                entries.append((track_id, sound))
        timeline = add_clips(Timeline(tuple(tracks)), entries)
        if self.fill:  # antes do pulso: o zoom de cobertura é a base dele
            size = (project.resolution.width, project.resolution.height)
            timeline = cover_clips(timeline, media, size, added)
        if self.style is MontageStyle.CUTS:
            return timeline
        return self._styled(project, timeline, videos)

    def _styled(self, project: AceClipProject, timeline: Timeline, videos: list[str]) -> Timeline:
        by_id = {clip.clip_id: clip for clip in timeline.clips()}
        rate = project.frame_rate
        changes = {}
        incoming = 0
        for index, (clip_id, shot) in enumerate(zip(videos, self.shots, strict=True)):
            clip = by_id[clip_id]
            clip = replace(clip, zoom=pulse(clip.zoom.base, shot, self.beats, rate))
            fade = None
            if self.style is MontageStyle.IMPACT and index + 1 < len(self.shots):
                following = self.shots[index + 1]
                if following.start in self.strong:
                    end = project.media_by_id[shot.media_id].info.duration
                    fade = fade_fits(shot, following, end, incoming, rate)
            if fade is not None:
                clip = replace(clip, transition_out=fade)
            incoming = fade.after_left if fade is not None else 0
            changes[clip_id] = clip
        return Timeline(
            tuple(
                replace(track, clips=tuple(changes.get(c.clip_id, c) for c in track.clips))
                for track in timeline.tracks
            )
        )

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


@dataclass(frozen=True)
class ReplaceMontage(BuildMontage):
    """Outra variação: tira os clipes da montagem anterior e monta de novo, num passo só."""

    label: ClassVar[str] = "nova variação"
