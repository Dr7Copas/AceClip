"""Montagem nas batidas: da música já na timeline e dos clipes escolhidos para o comando.

Os cortes cobrem o trecho da música na timeline (do começo do primeiro clipe dela ao fim
do último): para um Short, apare a música antes. As batidas são as da timeline, com a
correção do usuário, o corte e a velocidade da música."""

from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction

from app.application.commands.montage import DEFAULT_GAME_VOLUME, BuildMontage, ReplaceMontage
from app.application.use_cases.beats import beats_in_clip, clip_beats
from app.domain.music import (
    ClipRange,
    MontageError,
    MontageStyle,
    MusicMap,
    assign_shots,
    cut_points,
    strong_cuts,
)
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
    style: MontageStyle = MontageStyle.CUTS


@dataclass(frozen=True)
class MontagePlan:
    command: BuildMontage
    repeated: bool  # os clipes não bastaram: algum trecho aparece mais de uma vez
    no_strength: bool = False  # impacto sem volume das batidas (andamento fixo): sem fades
    seed: int = 0  # a usada (uma variação pula seeds que repetiriam os mesmos trechos)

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


def beat_loudness(
    project: AceClipProject, music_id: str, maps: Mapping[str, MusicMap]
) -> tuple[dict[int, float], tuple[float, ...]] | None:
    """Volume de cada batida no quadro em que ela cai na timeline, e o de todas as batidas
    da música. ``None`` sem mapa ou com andamento fixo (a grade não tem volume medido)."""
    music = maps.get(music_id)
    correction = project.beat_correction(music_id)
    if music is None or (correction is not None and correction.bpm_milli is not None):
        return None
    offset = correction.offset_ms if correction is not None else 0
    song = [
        c for c in project.timeline.clips() if c.kind is TrackKind.AUDIO and c.media_id == music_id
    ]
    at: dict[int, float] = {}
    for beat, level in zip(music.beats_ms, music.beat_loudness_db, strict=True):
        for clip in song:
            for frame in beats_in_clip((beat + offset,), clip, project.frame_rate):
                at[frame] = level
    return at, tuple(at.values())  # "forte" entre as batidas do trecho na timeline


def plan_montage(
    project: AceClipProject,
    request: MontageRequest,
    maps: Mapping[str, MusicMap],
    replaces: frozenset[str] = frozenset(),
) -> MontagePlan:
    """Levanta ``MontageError`` com mensagem pronta. Com ``replaces`` (os clipes da montagem
    anterior), monta uma variação no lugar dela."""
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
    seed = request.seed
    shots, repeated = assign_shots(bounds, pool, project.frame_rate, seed)
    if replaces:  # uma variação igual à anterior não é variação: tenta as próximas seeds
        old = {
            (c.media_id, c.source_in)
            for c in project.timeline.clips()
            if c.clip_id in replaces and c.kind is TrackKind.VIDEO
        }
        for _ in range(5):
            if {(s.media_id, s.source_in) for s in shots} != old:
                break
            seed += 1
            shots, repeated = assign_shots(bounds, pool, project.frame_rate, seed)
    strong: frozenset[int] = frozenset()
    no_strength = False
    if request.style is MontageStyle.IMPACT:
        loudness = beat_loudness(project, request.music_id, maps)
        no_strength = loudness is None
        if loudness is not None:
            strong = strong_cuts(bounds[1:-1], *loudness)
    kind = ReplaceMontage if replaces else BuildMontage
    command = kind(
        shots, request.game_volume, request.fill, request.style, tuple(beats), strong, replaces
    )
    return MontagePlan(command, repeated, no_strength, seed)
