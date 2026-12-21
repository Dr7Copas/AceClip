"""Montagem nas batidas: da música já na timeline e dos clipes escolhidos para o comando.

Os cortes cobrem o trecho da música na timeline (do começo do primeiro clipe dela ao fim
do último): para um Short, apare a música antes. As batidas são as da timeline, com a
correção do usuário, o corte e a velocidade da música."""

from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction

from app.application.commands.montage import DEFAULT_GAME_VOLUME, BuildMontage
from app.application.use_cases.beats import clip_beats
from app.domain.music import ClipRange, MontageError, MusicMap, assign_shots, cut_points
from app.domain.project import AceClipProject
from app.domain.timeline import TrackKind, max_duration_frames

NO_SONG = "Ponha a música na timeline antes de montar (Adicionar à timeline)."
NO_BEATS = (
    "A música não tem batidas na timeline: analise-a (menu da lista de mídia) ou ajuste "
    "um andamento fixo."
)


@dataclass(frozen=True)
class MontageRequest:
    music_id: str
    media_ids: tuple[str, ...]
    beats_per_cut: int = 2
    game_volume: int = DEFAULT_GAME_VOLUME
    fill: bool = False
    seed: int = 0


@dataclass(frozen=True)
class MontagePlan:
    command: BuildMontage
    repeated: bool  # os clipes não bastaram: algum trecho aparece mais de uma vez

    @property
    def cuts(self) -> int:
        return len(self.command.shots)


def montage_clips(project: AceClipProject, music_id: str = "") -> tuple[str, ...]:
    """Mídias que podem entrar na montagem (com vídeo, fora a própria música), na ordem do
    projeto."""
    return tuple(
        s.media_id for s in project.media if s.info.video is not None and s.media_id != music_id
    )


def fills_by_default(project: AceClipProject) -> bool:
    """Projeto vertical: os cortes cobrem a tela (gravações costumam ser 16:9)."""
    return project.resolution.height > project.resolution.width


def song_beats(
    project: AceClipProject, music_id: str, maps: Mapping[str, MusicMap]
) -> tuple[int, int, list[int]]:
    """(início, fim, batidas) da música na timeline. Levanta ``MontageError`` se ela não
    estiver lá ou não tiver batidas: o controlador confere antes de abrir o diálogo."""
    song = [
        clip
        for clip in project.timeline.clips()
        if clip.kind is TrackKind.AUDIO and clip.media_id == music_id
    ]
    if not song:
        raise MontageError(NO_SONG)
    by_clip = clip_beats(project, maps)
    beats = sorted({frame for clip in song for frame in by_clip.get(clip.clip_id, ())})
    if not beats:
        raise MontageError(NO_BEATS)
    return min(c.start for c in song), max(c.end for c in song), beats


def plan_montage(
    project: AceClipProject, request: MontageRequest, maps: Mapping[str, MusicMap]
) -> MontagePlan:
    """Levanta ``MontageError`` com mensagem pronta."""
    start, end, beats = song_beats(project, request.music_id, maps)
    bounds = cut_points(start, end, beats, request.beats_per_cut)
    media = project.media_by_id
    rate = project.frame_rate
    pool = [
        # quadros inteiros, como ao pôr a mídia na timeline
        ClipRange(
            media_id,
            Fraction(0),
            max_duration_frames(media[media_id], Fraction(0), rate) * rate.frame_duration,
        )
        for media_id in request.media_ids
        if media_id in media
        and media[media_id].info.video is not None
        and media_id != request.music_id
    ]
    shots, repeated = assign_shots(bounds, pool, project.frame_rate, request.seed)
    return MontagePlan(BuildMontage(shots, request.game_volume, request.fill), repeated)
