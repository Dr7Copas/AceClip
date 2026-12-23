"""O que o preview mostra em cada quadro da timeline (sem Qt).

Regras: aparece o clipe de vídeo da trilha de cima (a última trilha de vídeo); o som
principal é o do áudio vinculado a ele, no mesmo player. Sem vídeo no quadro, toca o primeiro
clipe de áudio; sem nada, é um vazio. Um segundo player toca um áudio extra (Etapa 5.3): de
preferência o de outro arquivo (ex.: música embaixo do vídeo), senão outra faixa da mesma
gravação (ex.: microfone). Um terceiro som só se ouve na exportação, que mistura todos.
"""

from dataclasses import dataclass
from fractions import Fraction

from app.domain.frame_rate import FrameRate
from app.domain.media import MediaSource
from app.domain.project import AceClipProject
from app.domain.timeline import AnimatedValue, Clip, Keyframe, Timeline, TrackKind
from app.domain.timeline.speed import Ramp, source_after, speed_map
from app.domain.timing import frames_to_seconds


@dataclass(frozen=True)
class PreviewSource:
    """Um arquivo a tocar e o mapeamento entre quadros da timeline e instantes dele."""

    media: MediaSource
    clip_start: int
    source_in: Fraction
    speed: Fraction
    has_picture: bool
    audio_track: int | None  # posição entre as faixas de áudio do arquivo; None = sem som
    volume: int = 100  # em %, do clipe de áudio
    volume_keys: tuple[Keyframe, ...] = ()
    fade_in: int = 0  # quadros
    fade_out: int = 0
    duration: int = 0
    ramp: Ramp = ()

    @property
    def is_photo(self) -> bool:
        """O player não abre fotos: a imagem vem do trecho preparado."""
        return self.has_picture and self.media.info.is_photo

    def seconds_at(self, frame: int, frame_rate: FrameRate) -> Fraction:
        elapsed = frames_to_seconds(max(0, frame - self.clip_start), frame_rate)
        return source_after(self.source_in, elapsed, self.speed, self.ramp)

    def speed_at(self, frame: int, frame_rate: FrameRate) -> float:
        """A velocidade do player nesse quadro. Numa rampa, arredondada em passos de 5%: o
        player não gosta de mudar o ritmo a cada quadro."""
        if not self.ramp:
            return float(self.speed)
        speed = speed_map(self.ramp).speed_at(self.seconds_at(frame, frame_rate))
        return max(0.25, round(float(speed) * 20) / 20)

    def gain_at(self, frame: int, frame_rate: FrameRate | None = None) -> float:
        """Volume com os fades no quadro (1.0 = original; a exportação é a referência)."""
        offset = max(0, min(frame - self.clip_start, self.duration))
        level = Fraction(self.volume)
        if self.volume_keys and frame_rate is not None:
            animated = AnimatedValue(self.volume, self.volume_keys)
            level = animated.value_at(self.seconds_at(frame, frame_rate))
        gain = float(level) / 100
        if self.fade_in:
            gain *= min(1.0, offset / self.fade_in)
        if self.fade_out:
            gain *= min(1.0, (self.duration - offset) / self.fade_out)
        return gain


def preview_at(project: AceClipProject, frame: int) -> PreviewSource | None:
    timeline = project.timeline
    media = project.media_by_id
    video = clip_at(timeline, TrackKind.VIDEO, frame, topmost=True)
    if video is not None:
        linked = None
        if video.link_id is not None:
            linked = next(
                (
                    clip
                    for track in timeline.tracks
                    if track.kind is TrackKind.AUDIO and not track.muted
                    for clip in track.clips
                    if clip.link_id == video.link_id
                ),
                None,
            )
        return _source(media[video.media_id], video, linked, has_picture=True)
    audio = main_audio_at(timeline, frame)
    if audio is None:
        return None
    return _source(media[audio.media_id], audio, audio, has_picture=False)


def _audible(timeline: Timeline, frame: int) -> list[Clip]:
    return [
        clip
        for track in timeline.tracks
        if track.kind is TrackKind.AUDIO and not track.hidden and not track.muted
        for clip in track.clips
        if clip.start <= frame < clip.end
    ]


def main_audio_at(timeline: Timeline, frame: int) -> Clip | None:
    """O som principal sem vídeo no quadro: o clipe mais longo (a música, não um efeito
    curto de outra trilha); no empate, a primeira trilha."""
    audible = _audible(timeline, frame)
    return min(audible, key=lambda c: -c.duration) if audible else None


def extra_audio_at(project: AceClipProject, frame: int) -> PreviewSource | None:
    """O áudio que o segundo player toca no quadro, além do som principal."""
    timeline = project.timeline
    shown = clip_at(timeline, TrackKind.VIDEO, frame, topmost=True)
    audible = _audible(timeline, frame)
    if shown is not None:
        main = next(
            (c for c in audible if shown.link_id is not None and c.link_id == shown.link_id),
            None,
        )
    else:
        main = main_audio_at(timeline, frame)
    others = [clip for clip in audible if clip is not main]
    if not others:
        return None
    main_media = (shown or main).media_id
    # outro arquivo (música) antes de outra faixa da mesma gravação (microfone); entre
    # outros arquivos, o mais longo: um efeito sonoro curto não tira a música do preview
    extra = min(others, key=lambda c: (c.media_id == main_media, -c.duration))
    return _source(project.media_by_id[extra.media_id], extra, extra, has_picture=False)


def preview_sources_at(
    project: AceClipProject, frame: int, *, two_players: bool
) -> tuple[PreviewSource | None, PreviewSource | None]:
    """(player do vídeo, segundo player). Com dois players, um trecho sem vídeo toca o
    áudio no segundo: a música não troca de player nos buracos do vídeo nem depois dele,
    e o player do vídeo só pausa, sem trocar de arquivo."""
    if not two_players:
        return preview_at(project, frame), None
    if clip_at(project.timeline, TrackKind.VIDEO, frame, topmost=True) is None:
        audio = main_audio_at(project.timeline, frame)
        if audio is None:
            return None, None
        source = _source(project.media_by_id[audio.media_id], audio, audio, has_picture=False)
        return None, source
    return preview_at(project, frame), extra_audio_at(project, frame)


def next_boundary(timeline: Timeline, frame: int) -> int:
    """Primeiro quadro depois de ``frame`` em que o que se mostra pode mudar."""
    edges = (edge for clip in timeline.clips() for edge in (clip.start, clip.end))
    return min((edge for edge in edges if edge > frame), default=timeline.duration)


def clip_at(timeline: Timeline, kind: TrackKind, frame: int, *, topmost: bool) -> Clip | None:
    # Ocultas não aparecem e silenciadas não tocam: a mesma regra vale para a exportação.
    tracks = [
        track
        for track in timeline.tracks
        if track.kind is kind and not track.hidden and not track.muted
    ]
    for track in reversed(tracks) if topmost else tracks:
        for clip in track.clips:
            if clip.start <= frame < clip.end:
                return clip
    return None


def _source(
    media: MediaSource, clip: Clip, audio: Clip | None, *, has_picture: bool
) -> PreviewSource:
    track = None
    if audio is not None:
        indexes = [stream.index for stream in media.info.audio]
        track = indexes.index(audio.stream_index)
    sound = audio or clip
    return PreviewSource(
        media,
        clip.start,
        clip.source_in,
        clip.speed,
        has_picture,
        track,
        volume=audio.volume.base if audio else 100,
        volume_keys=audio.volume.keyframes if audio else (),
        fade_in=sound.fade_in,
        fade_out=sound.fade_out,
        duration=clip.duration,
        ramp=clip.ramp,
    )
