"""Comandos da timeline: cada um calcula a nova ``Timeline`` a partir do projeto.

``execute`` aplica o resultado pelo projeto (que valida e marca a alteração). Como a
timeline é imutável, um histórico de desfazer (Fase 3) só precisa guardar a anterior.
"""

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from fractions import Fraction
from typing import ClassVar, Protocol

from app.domain.media import PHOTO_START, MediaSource
from app.domain.project import AceClipProject, FrameRate
from app.domain.project.project import utc_now
from app.domain.timeline import (
    AnimatedValue,
    Clip,
    ClipEffect,
    Layout,
    Timeline,
    TimelineError,
    Track,
    TrackKind,
    Transition,
    add_clips,
    cover_clips,
    delete_clip,
    max_duration_frames,
    move_clip,
    new_id,
    set_animated,
    set_blur_background,
    set_color,
    set_effects,
    set_fades,
    set_framing,
    set_layout,
    set_speed,
    set_track_flags,
    set_transition,
    set_volume,
    split_clip,
    trim_end,
    trim_start,
)
from app.domain.timeline.track_transitions import TrackTransitions, set_track_transitions
from app.domain.timing import Rounding, seconds_to_frames

PHOTO_SECONDS = 5  # quanto dura uma foto nova


class TimelineCommand(Protocol):
    label: ClassVar[str]  # nome da ação, mostrado em desfazer/refazer

    def apply(self, project: AceClipProject) -> Timeline: ...


def execute(
    project: AceClipProject,
    command: TimelineCommand,
    clock: Callable[[], datetime] = utc_now,
) -> None:
    """Executa o comando; em caso de ``TimelineError`` o projeto fica como estava."""
    project.set_timeline(command.apply(project), clock=clock)


@dataclass(frozen=True)
class AddMediaToTimeline:
    """Coloca uma mídia na timeline, vídeo e áudios vinculados.

    Sem ``start``, vai depois do último clipe. Cria as trilhas que faltarem, para
    nunca descartar uma faixa de áudio (ex.: jogo e microfone).
    """

    label: ClassVar[str] = "adicionar à timeline"

    media_id: str
    start: int | None = None
    source_in: Fraction = Fraction(0)
    duration: int | None = None  # None = o máximo que cabe na mídia; foto, 5 s

    def apply(self, project: AceClipProject) -> Timeline:
        source = project.media_by_id.get(self.media_id)
        if source is None:
            raise TimelineError("Mídia não encontrada no projeto")
        if source.info.is_photo:
            return self._photo(source, project)
        start = project.timeline.duration if self.start is None else self.start
        duration = self._duration(source, project)
        streams = [(TrackKind.AUDIO, stream.index) for stream in source.info.audio]
        if source.info.video is not None:
            streams.insert(0, (TrackKind.VIDEO, source.info.video.index))

        tracks = list(project.timeline.tracks)
        link_id = new_id() if len(streams) > 1 else None
        used: dict[TrackKind, int] = {}
        entries = []
        for kind, stream_index in streams:
            position = used.get(kind, 0)
            used[kind] = position + 1
            of_kind = [track for track in tracks if track.kind is kind and not track.locked]
            if position == len(of_kind):
                of_kind.append(Track(new_id(), kind))
                tracks.append(of_kind[-1])
            clip = Clip(
                new_id(), source.media_id, kind, stream_index, start, duration,
                self.source_in, link_id,
            )  # fmt: skip
            entries.append((of_kind[position].track_id, clip))
        return add_clips(Timeline(tuple(tracks)), entries)

    def _photo(self, source: MediaSource, project: AceClipProject) -> Timeline:
        """Sem ``start``, depois da última imagem da trilha de vídeo, e não do último som: a
        música costuma ser mais comprida que as fotos."""
        tracks = project.timeline.tracks
        track = next((t for t in tracks if t.kind is TrackKind.VIDEO and not t.locked), None)
        if track is None:
            track = Track(new_id(), TrackKind.VIDEO)
            tracks = (*tracks, track)
        start = self.start
        if start is None:
            start = max((clip.end for clip in track.clips), default=0)
        whole = seconds_to_frames(Fraction(PHOTO_SECONDS), project.frame_rate, Rounding.NEAREST)
        clip = Clip(new_id(), source.media_id, TrackKind.VIDEO, source.info.video.index, start,
                    self.duration or whole, self.source_in or PHOTO_START)  # fmt: skip
        return add_clips(Timeline(tuple(tracks)), [(track.track_id, clip)])

    def _duration(self, source: MediaSource, project: AceClipProject) -> int:
        available = max_duration_frames(source, self.source_in, project.frame_rate)
        duration = available if self.duration is None else self.duration
        if duration < 1 or duration > available:
            raise TimelineError(f"Não há mídia suficiente em {source.display_name}")
        return duration


@dataclass(frozen=True)
class AddAudioAtCursor:
    """Arquivo só de áudio (ex.: música) no cursor, numa trilha de áudio livre nesse trecho:
    a primeira destravada sem clipe ali, ou uma nova. Assim a música fica embaixo do vídeo
    em vez de ir para o fim da timeline. Cada faixa do arquivo vai para uma trilha."""

    label: ClassVar[str] = "adicionar áudio no cursor"

    media_id: str
    start: int
    source_in: Fraction = Fraction(0)
    duration: int | None = None  # None = até o fim do arquivo

    def apply(self, project: AceClipProject) -> Timeline:
        source = project.media_by_id.get(self.media_id)
        if source is None:
            raise TimelineError("Mídia não encontrada no projeto")
        if not source.info.audio or source.info.video is not None:
            raise TimelineError("Só arquivos de áudio vão para uma trilha livre no cursor")
        duration = AddMediaToTimeline(
            self.media_id, source_in=self.source_in, duration=self.duration
        )._duration(source, project)
        end = self.start + duration
        tracks = list(project.timeline.tracks)
        taken: set[str] = set()
        link_id = new_id() if len(source.info.audio) > 1 else None
        entries = []
        for stream in source.info.audio:
            track = next(
                (
                    t
                    for t in tracks
                    if t.kind is TrackKind.AUDIO
                    and not t.locked
                    and t.track_id not in taken
                    and all(c.end <= self.start or c.start >= end for c in t.clips)
                    # nunca a trilha do som de uma gravação: silenciar o jogo calaria a música
                    and all(project.media_by_id[c.media_id].info.video is None for c in t.clips)
                ),
                None,
            )
            if track is None:
                track = Track(new_id(), TrackKind.AUDIO)
                tracks.append(track)
            taken.add(track.track_id)
            clip = Clip(new_id(), source.media_id, TrackKind.AUDIO, stream.index, self.start,
                        duration, self.source_in, link_id)  # fmt: skip
            entries.append((track.track_id, clip))
        return add_clips(Timeline(tuple(tracks)), entries)


def add_media_command(
    project: "AceClipProject | _Draft", media_id: str, cursor: int, photo_frames: int | None = None
) -> "AddMediaToTimeline | AddAudioAtCursor":
    """ "Adicionar à timeline": arquivo só de áudio com a timeline já em uso vai para o
    cursor numa trilha livre (música embaixo do vídeo); o resto vai para o fim."""
    source = project.media_by_id.get(media_id)
    if source is not None and source.info.video is None and project.timeline.has_clips:
        return AddAudioAtCursor(media_id, cursor)
    if source is not None and source.info.is_photo:
        return AddMediaToTimeline(media_id, duration=photo_frames)
    return AddMediaToTimeline(media_id)


@dataclass(frozen=True)
class _Draft:
    """O que ``AddMediaToTimeline`` lê do projeto, com a timeline ainda em montagem."""

    timeline: Timeline
    media_by_id: dict[str, MediaSource]
    frame_rate: FrameRate


@dataclass(frozen=True)
class AddManyToTimeline:
    """Várias mídias em ordem, com a regra de ``add_media_command``: um só desfazer."""

    label: ClassVar[str] = "adicionar à timeline"

    media_ids: tuple[str, ...]
    cursor: int
    photo_frames: int | None = None  # quanto dura cada foto

    def apply(self, project: AceClipProject) -> Timeline:
        draft = _Draft(project.timeline, project.media_by_id, project.frame_rate)
        for media_id in self.media_ids:
            command = add_media_command(draft, media_id, self.cursor, self.photo_frames)
            draft = replace(draft, timeline=command.apply(draft))
        return draft.timeline


@dataclass(frozen=True)
class AddHighlights:
    """Coloca trechos de uma mídia no fim da timeline, em ordem: um só passo de desfazer."""

    label: ClassVar[str] = "adicionar destaques"

    media_id: str
    ranges: tuple[tuple[Fraction, Fraction], ...]  # (início, fim) em segundos da mídia
    fill: bool = False  # os clipes de vídeo novos cobrem a tela (ex.: gravação 16:9 em 9:16)
    layout: Layout | None = None  # ou entram com o enquadramento já escolhido

    def apply(self, project: AceClipProject) -> Timeline:
        if not self.ranges:
            raise TimelineError("Nenhum destaque marcado")
        draft = _Draft(project.timeline, project.media_by_id, project.frame_rate)
        for start, end in sorted(self.ranges):
            frames = seconds_to_frames(end - start, project.frame_rate, Rounding.NEAREST)
            command = AddMediaToTimeline(self.media_id, source_in=start, duration=max(1, frames))
            draft = replace(draft, timeline=command.apply(draft))
        if not self.fill and self.layout is None:
            return draft.timeline
        before = {clip.clip_id for clip in project.timeline.clips()}
        added = {clip.clip_id for clip in draft.timeline.clips()} - before
        if self.layout is not None:
            timeline = draft.timeline
            for clip in timeline.clips():
                if clip.clip_id in added and clip.kind is TrackKind.VIDEO:
                    timeline = set_layout(timeline, clip.clip_id, self.layout)
            return timeline
        size = (project.resolution.width, project.resolution.height)
        return cover_clips(draft.timeline, project.media_by_id, size, added)


@dataclass(frozen=True)
class MoveClip:
    label: ClassVar[str] = "mover clipe"
    clip_id: str
    start: int
    track_id: str | None = None

    def apply(self, project: AceClipProject) -> Timeline:
        return move_clip(project.timeline, self.clip_id, self.start, self.track_id)


@dataclass(frozen=True)
class TrimClipStart:
    label: ClassVar[str] = "aparar início"
    clip_id: str
    start: int

    def apply(self, project: AceClipProject) -> Timeline:
        return trim_start(project.timeline, self.clip_id, self.start, project.frame_rate)


@dataclass(frozen=True)
class TrimClipEnd:
    label: ClassVar[str] = "aparar fim"
    clip_id: str
    end: int

    def apply(self, project: AceClipProject) -> Timeline:
        return trim_end(
            project.timeline, self.clip_id, self.end, project.media_by_id, project.frame_rate
        )


@dataclass(frozen=True)
class SplitClip:
    label: ClassVar[str] = "dividir clipe"
    clip_id: str
    frame: int

    def apply(self, project: AceClipProject) -> Timeline:
        return split_clip(project.timeline, self.clip_id, self.frame, project.frame_rate)


@dataclass(frozen=True)
class DeleteClip:
    label: ClassVar[str] = "apagar clipe"
    clip_id: str

    def apply(self, project: AceClipProject) -> Timeline:
        return delete_clip(project.timeline, self.clip_id)


@dataclass(frozen=True)
class SetVolume:
    label: ClassVar[str] = "ajustar volume"

    clip_id: str
    percent: int

    def apply(self, project: AceClipProject) -> Timeline:
        return set_volume(project.timeline, self.clip_id, self.percent)


@dataclass(frozen=True)
class SetFades:
    label: ClassVar[str] = "ajustar fade"

    clip_id: str
    fade_in: int
    fade_out: int

    def apply(self, project: AceClipProject) -> Timeline:
        return set_fades(project.timeline, self.clip_id, self.fade_in, self.fade_out)


@dataclass(frozen=True)
class SetTrackFlags:
    label: ClassVar[str] = "alterar trilha"

    track_id: str
    muted: bool | None = None
    hidden: bool | None = None
    locked: bool | None = None

    def apply(self, project: AceClipProject) -> Timeline:
        return set_track_flags(
            project.timeline,
            self.track_id,
            muted=self.muted,
            hidden=self.hidden,
            locked=self.locked,
        )


@dataclass(frozen=True)
class SetSpeed:
    label: ClassVar[str] = "mudar velocidade"

    clip_id: str
    speed: Fraction

    def apply(self, project: AceClipProject) -> Timeline:
        return set_speed(
            project.timeline, self.clip_id, self.speed, project.media_by_id, project.frame_rate
        )


@dataclass(frozen=True)
class SetColor:
    label: ClassVar[str] = "ajustar cor"

    clip_id: str
    brightness: int
    contrast: int
    saturation: int

    def apply(self, project: AceClipProject) -> Timeline:
        return set_color(
            project.timeline, self.clip_id, self.brightness, self.contrast, self.saturation
        )


@dataclass(frozen=True)
class SetFraming:
    label: ClassVar[str] = "ajustar enquadramento"

    clip_id: str
    zoom: int
    focus_x: int
    focus_y: int

    def apply(self, project: AceClipProject) -> Timeline:
        return set_framing(project.timeline, self.clip_id, self.zoom, self.focus_x, self.focus_y)


@dataclass(frozen=True)
class SetBlurBackground:
    label: ClassVar[str] = "fundo borrado"

    clip_id: str
    blur: bool

    def apply(self, project: AceClipProject) -> Timeline:
        return set_blur_background(project.timeline, self.clip_id, self.blur)


@dataclass(frozen=True)
class SetLayout:
    """Cheia ou Empilhado (a tela de enquadramento)."""

    label: ClassVar[str] = "enquadrar"

    clip_id: str
    layout: Layout
    everywhere: bool = False  # em todos os clipes da mesma gravação

    def apply(self, project: AceClipProject) -> Timeline:
        _track, clip = project.timeline.find(self.clip_id)
        if project.media_by_id[clip.media_id].info.is_photo:
            raise TimelineError("O enquadramento em partes é para vídeos, não para fotos")
        return set_layout(project.timeline, self.clip_id, self.layout, self.everywhere)


@dataclass(frozen=True)
class SetEffects:
    label: ClassVar[str] = "ajustar efeitos"

    clip_id: str
    effects: tuple[ClipEffect, ...]
    whole_track: bool = False  # todos os clipes da trilha de vídeo

    def apply(self, project: AceClipProject) -> Timeline:
        return set_effects(project.timeline, self.clip_id, self.effects, self.whole_track)


@dataclass(frozen=True)
class SetTransition:
    label: ClassVar[str] = "ajustar transição"

    clip_id: str
    transition: Transition | None

    def apply(self, project: AceClipProject) -> Timeline:
        return set_transition(project.timeline, self.clip_id, self.transition)


@dataclass(frozen=True)
class SetTrackTransitions:
    """A mesma transição (ou nenhuma) em todos os cortes da trilha de vídeo do clipe."""

    label: ClassVar[str] = "transição em todos os cortes"

    clip_id: str
    transition: Transition | None

    def apply(self, project: AceClipProject) -> Timeline:
        return self.result(project).timeline

    def result(self, project: AceClipProject) -> TrackTransitions:
        """Também conta os cortes mudados e os pulados (para a linha de status)."""
        return set_track_transitions(
            project.timeline, self.clip_id, self.transition, project.media_by_id,
            project.frame_rate,
        )  # fmt: skip


@dataclass(frozen=True)
class SetAnimation:
    label: ClassVar[str] = "ajustar keyframe"

    clip_id: str
    name: str  # "volume", cor ("brightness"…) ou enquadramento ("zoom", "focus_x", "focus_y")
    value: AnimatedValue

    def apply(self, project: AceClipProject) -> Timeline:
        return set_animated(project.timeline, self.clip_id, self.name, self.value)
