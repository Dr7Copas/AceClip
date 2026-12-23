"""Edições da timeline. Funções puras: recebem uma ``Timeline`` e devolvem outra.

Sem edição em cascata (ripple): nenhuma operação empurra ou puxa outros clipes.
Operações num clipe vinculado valem para o grupo inteiro.
"""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from fractions import Fraction
from itertools import pairwise
from math import floor

from app.domain.frame_rate import FrameRate
from app.domain.media import MediaSource
from app.domain.timeline.adjustments import AnimatedValue, Transition, validate_speed
from app.domain.timeline.effects import ClipEffect
from app.domain.timeline.layout import Layout
from app.domain.timeline.model import (
    Clip,
    Timeline,
    TimelineError,
    Track,
    TrackKind,
    drop_invalid_transitions,
    new_id,
)
from app.domain.timeline.speed import Ramp, checked_ramp

LOCKED = "A trilha está travada"


def _with_clips(track: Track, clips: Iterable[Clip]) -> Track:
    """A trilha com os clipes novos; transições que o corte não comporta mais saem."""
    ordered = tuple(sorted(clips, key=lambda clip: clip.start))
    return replace(track, clips=drop_invalid_transitions(ordered))


def _require_unlocked(timeline: Timeline, clip_id: str) -> None:
    if any(_track_of(timeline, member).locked for member in timeline.group(clip_id)):
        raise TimelineError(LOCKED)


def add_clips(timeline: Timeline, entries: Iterable[tuple[str, Clip]]) -> Timeline:
    """``entries``: pares (track_id, clipe). Sobreposição recusa a operação inteira."""
    additions: dict[str, list[Clip]] = {}
    for track_id, clip in entries:
        additions.setdefault(track_id, []).append(clip)
    unknown = set(additions) - {track.track_id for track in timeline.tracks}
    if unknown:
        raise TimelineError("Trilha não encontrada")
    for track in timeline.tracks:
        if track.locked and track.track_id in additions:
            raise TimelineError(LOCKED)
    return Timeline(
        tuple(
            _with_clips(track, (*track.clips, *additions.get(track.track_id, ())))
            for track in timeline.tracks
        )
    )


def delete_clip(timeline: Timeline, clip_id: str) -> Timeline:
    """Remove o clipe e os vinculados a ele."""
    _require_unlocked(timeline, clip_id)
    removed = {clip.clip_id for clip in timeline.group(clip_id)}
    return _rebuild(timeline, {clip_id_: None for clip_id_ in removed})


def move_clip(
    timeline: Timeline, clip_id: str, new_start: int, track_id: str | None = None
) -> Timeline:
    """Move o grupo; ``track_id`` troca a trilha só do clipe indicado (mesmo tipo)."""
    track, clip = timeline.find(clip_id)
    if isinstance(new_start, bool) or not isinstance(new_start, int) or new_start < 0:
        raise TimelineError(f"Posição inválida: {new_start!r}")
    delta = new_start - clip.start
    stays = track_id is None or track_id == track.track_id
    if delta == 0 and stays:
        return timeline
    _require_unlocked(timeline, clip_id)
    # Mover desfaz as transições do grupo: o corte com o vizinho deixa de existir.
    moved_ids = {c.clip_id for c in timeline.group(clip_id)}
    changes = {
        c.clip_id: replace(c, start=c.start + delta, transition_out=None)
        for c in timeline.group(clip_id)
    }
    for other_track in timeline.tracks:
        for left, right in pairwise(other_track.clips):
            if right.clip_id in moved_ids and left.clip_id not in moved_ids:
                changes[left.clip_id] = replace(left, transition_out=None)
    if stays:
        return _rebuild(timeline, changes)

    target = next((t for t in timeline.tracks if t.track_id == track_id), None)
    if target is None:
        raise TimelineError("Trilha não encontrada")
    if target.kind is not clip.kind:
        raise TimelineError("Não é possível mover para uma trilha de outro tipo")
    if target.locked:
        raise TimelineError(LOCKED)
    moved = changes.pop(clip_id)
    changes[clip_id] = None
    return add_clips(_rebuild(timeline, changes), [(track_id, moved)])


def trim_start(timeline: Timeline, clip_id: str, new_start: int, frame_rate: FrameRate) -> Timeline:
    """Arrasta a borda esquerda; o valor é limitado à mídia e aos clipes vizinhos."""
    _require_unlocked(timeline, clip_id)
    _, clip = timeline.find(clip_id)
    group = timeline.group(clip_id)
    lowest = 0
    for member in group:
        # Quanto dá para estender para a esquerda sem passar do início do arquivo.
        available = floor(member.start - member.frame_at(Fraction(0), frame_rate))
        previous_end = max(
            (c.end for c in _track_of(timeline, member).clips if c.end <= member.start),
            default=0,
        )
        lowest = max(lowest, member.start - available, previous_end)
    start = min(max(new_start, lowest), clip.end - 1)
    delta = start - clip.start
    return _rebuild(
        timeline,
        {
            c.clip_id: replace(
                c,
                start=start,
                duration=c.duration - delta,
                source_in=c.source_at(start, frame_rate),
                **fitted_fades(c, c.duration - delta),
            )
            for c in group
        },
    )


def trim_end(
    timeline: Timeline,
    clip_id: str,
    new_end: int,
    media: Mapping[str, MediaSource],
    frame_rate: FrameRate,
) -> Timeline:
    """Arrasta a borda direita; o valor é limitado à mídia e aos clipes vizinhos."""
    _require_unlocked(timeline, clip_id)
    _, clip = timeline.find(clip_id)
    group = timeline.group(clip_id)
    highest: list[int] = []
    for member in group:
        source = media.get(member.media_id)
        if source is None:
            raise TimelineError("A timeline usa uma mídia que não está no projeto")
        highest.append(member.start + member.longest(source, frame_rate))
        highest.extend(c.start for c in _track_of(timeline, member).clips if c.start >= member.end)
    end = max(min(new_end, *highest), clip.start + 1)
    return _rebuild(
        timeline,
        {
            c.clip_id: replace(c, duration=end - c.start, **fitted_fades(c, end - c.start))
            for c in group
        },
    )


def split_clip(
    timeline: Timeline,
    clip_id: str,
    frame: int,
    frame_rate: FrameRate,
    id_factory: Callable[[], str] = new_id,
) -> Timeline:
    """Divide o grupo no quadro ``frame`` (estritamente dentro do clipe).

    O fade de entrada fica na primeira metade; o de saída e a transição, na segunda."""
    _require_unlocked(timeline, clip_id)
    _, clip = timeline.find(clip_id)
    if not clip.start < frame < clip.end:
        raise TimelineError("O ponto de divisão precisa estar dentro do clipe")
    offset = frame - clip.start
    right_link = id_factory() if clip.link_id is not None else None
    changes: dict[str, Clip | None] = {}
    additions: list[tuple[str, Clip]] = []
    for member in timeline.group(clip_id):
        changes[member.clip_id] = replace(
            member,
            duration=offset,
            fade_in=min(member.fade_in, offset),
            fade_out=0,
            transition_out=None,
        )
        right = replace(
            member,
            clip_id=id_factory(),
            link_id=right_link,
            start=frame,
            duration=member.duration - offset,
            source_in=member.source_in + member.source_seconds(offset, frame_rate),
            fade_in=0,
            fade_out=min(member.fade_out, member.duration - offset),
        )
        additions.append((_track_of(timeline, member).track_id, right))
    return add_clips(_rebuild(timeline, changes), additions)


def _edit_targets(timeline: Timeline, clip_id: str) -> tuple[Clip, ...]:
    """Ajustar um clipe de áudio mexe só nele (ex.: só o microfone); ajustar o de vídeo
    mexe na imagem e em todo o som vinculado. A trava vale para as trilhas atingidas."""
    _, clip = timeline.find(clip_id)
    targets = (clip,) if clip.kind is TrackKind.AUDIO else timeline.group(clip_id)
    if any(_track_of(timeline, target).locked for target in targets):
        raise TimelineError(LOCKED)
    return targets


def set_volume(timeline: Timeline, clip_id: str, percent: int) -> Timeline:
    """Volume fixo. Volume com keyframes não é sobrescrito."""
    audio = [c for c in _edit_targets(timeline, clip_id) if c.kind is TrackKind.AUDIO]
    if not audio:
        raise TimelineError("Esse clipe não tem áudio")
    if any(c.volume.keyframes for c in audio):
        raise TimelineError("O volume desse clipe é animado por keyframes")
    return _rebuild(timeline, {c.clip_id: replace(c, volume=AnimatedValue(percent)) for c in audio})


def set_fades(timeline: Timeline, clip_id: str, fade_in: int, fade_out: int) -> Timeline:
    """Fades em quadros, limitados à duração do clipe."""
    changes = {}
    for clip in _edit_targets(timeline, clip_id):
        first = max(0, min(fade_in, clip.duration))
        last = max(0, min(fade_out, clip.duration - first))
        changes[clip.clip_id] = replace(clip, fade_in=first, fade_out=last)
    return _rebuild(timeline, changes)


ANIMATABLE = {
    "volume": TrackKind.AUDIO,
    "brightness": TrackKind.VIDEO,
    "contrast": TrackKind.VIDEO,
    "saturation": TrackKind.VIDEO,
    "zoom": TrackKind.VIDEO,
    "focus_x": TrackKind.VIDEO,
    "focus_y": TrackKind.VIDEO,
}


def set_animated(timeline: Timeline, clip_id: str, name: str, value: AnimatedValue) -> Timeline:
    """Troca um valor animável (com ou sem keyframes). Volume segue a regra do volume
    (áudio selecionado: só ele; vídeo: todo o som); cor vale para o vídeo do grupo."""
    kind = ANIMATABLE.get(name)
    if kind is None:
        raise TimelineError(f"Propriedade que não se anima: {name}")
    if kind is TrackKind.AUDIO:
        targets = [c for c in _edit_targets(timeline, clip_id) if c.kind is kind]
    else:
        targets = [c for c in timeline.group(clip_id) if c.kind is kind]
        if any(_track_of(timeline, c).locked for c in targets):
            raise TimelineError(LOCKED)
    if not targets:
        raise TimelineError("Esse clipe não tem esse ajuste")
    return _rebuild(timeline, {c.clip_id: replace(c, **{name: value}) for c in targets})


def set_transition(timeline: Timeline, clip_id: str, transition: Transition | None) -> Timeline:
    """Transição no corte depois do clipe de vídeo (selecionar o áudio vale para o vídeo
    vinculado). Se não couber, recusa."""
    video = next((c for c in timeline.group(clip_id) if c.kind is TrackKind.VIDEO), None)
    if video is None:
        raise TimelineError("Esse clipe não tem imagem")
    track = _track_of(timeline, video)
    if track.locked:
        raise TimelineError(LOCKED)
    if transition is not None and not any(c.start == video.end for c in track.clips):
        raise TimelineError("Encoste outro clipe depois deste para usar uma transição")
    changed = tuple(
        replace(c, transition_out=transition) if c.clip_id == video.clip_id else c
        for c in track.clips
    )
    if drop_invalid_transitions(changed) != changed:
        raise TimelineError("A transição é longa demais para os clipes desse corte")
    return _rebuild(timeline, {video.clip_id: replace(video, transition_out=transition)})


def set_color(
    timeline: Timeline, clip_id: str, brightness: int, contrast: int, saturation: int
) -> Timeline:
    """Cor fixa dos clipes de vídeo do grupo (selecionar o áudio ajusta o vídeo dele).
    Substitui também uma cor animada (ex.: "Redefinir cor")."""
    videos = [c for c in timeline.group(clip_id) if c.kind is TrackKind.VIDEO]
    if not videos:
        raise TimelineError("Esse clipe não tem imagem")
    if any(_track_of(timeline, c).locked for c in videos):
        raise TimelineError(LOCKED)
    return _rebuild(
        timeline,
        {
            c.clip_id: replace(
                c,
                brightness=AnimatedValue(brightness),
                contrast=AnimatedValue(contrast),
                saturation=AnimatedValue(saturation),
            )
            for c in videos
        },
    )


def set_framing(
    timeline: Timeline, clip_id: str, zoom: int, focus_x: int, focus_y: int
) -> Timeline:
    """Enquadramento fixo dos clipes de vídeo do grupo (substitui keyframes, como a cor)."""
    videos = [c for c in timeline.group(clip_id) if c.kind is TrackKind.VIDEO]
    if not videos:
        raise TimelineError("Esse clipe não tem imagem")
    if any(_track_of(timeline, c).locked for c in videos):
        raise TimelineError(LOCKED)
    values = {"zoom": AnimatedValue(zoom), "focus_x": AnimatedValue(focus_x),
              "focus_y": AnimatedValue(focus_y)}  # fmt: skip
    return _rebuild(timeline, {c.clip_id: replace(c, **values) for c in videos})


def set_layout(
    timeline: Timeline, clip_id: str, layout: Layout, everywhere: bool = False
) -> Timeline:
    """Cheia ou Empilhado no vídeo do grupo ou, com ``everywhere``, em todos os clipes da mesma
    gravação (menos os de trilhas travadas).

    Trocar os recortes de um clipe já empilhado mantém o zoom posto sobre a tela montada;
    nos outros casos zoom e foco são substituídos, com os keyframes."""
    videos = [c for c in timeline.group(clip_id) if c.kind is TrackKind.VIDEO]
    if not videos:
        raise TimelineError("Esse clipe não tem imagem")
    if any(_track_of(timeline, c).locked for c in videos):
        raise TimelineError(LOCKED)
    if everywhere:
        videos = [
            clip
            for track in timeline.tracks
            if track.kind is TrackKind.VIDEO and not track.locked
            for clip in track.clips
            if clip.media_id == videos[0].media_id
        ]
    return _rebuild(timeline, {c.clip_id: with_layout(c, layout) for c in videos})


def with_layout(clip: Clip, layout: Layout) -> Clip:
    if clip.stack is not None and layout.stack is not None:
        return replace(clip, stack=layout.stack)
    return replace(
        clip,
        stack=layout.stack,
        zoom=AnimatedValue(layout.zoom),
        focus_x=AnimatedValue(layout.focus_x),
        focus_y=AnimatedValue(layout.focus_y),
        blur_background=layout.blur_background,
    )


def set_blur_background(timeline: Timeline, clip_id: str, blur: bool) -> Timeline:
    """Fundo borrado ou bordas pretas no vídeo do grupo."""
    videos = [c for c in timeline.group(clip_id) if c.kind is TrackKind.VIDEO]
    if not videos:
        raise TimelineError("Esse clipe não tem imagem")
    if any(_track_of(timeline, c).locked for c in videos):
        raise TimelineError(LOCKED)
    return _rebuild(timeline, {c.clip_id: replace(c, blur_background=blur) for c in videos})


def set_effects(
    timeline: Timeline, clip_id: str, effects: tuple[ClipEffect, ...], whole_track: bool = False
) -> Timeline:
    """Troca os efeitos do vídeo do grupo ou, com ``whole_track``, de toda a trilha dele."""
    videos = [c for c in timeline.group(clip_id) if c.kind is TrackKind.VIDEO]
    if not videos:
        raise TimelineError("Esse clipe não tem imagem")
    if any(_track_of(timeline, c).locked for c in videos):
        raise TimelineError(LOCKED)
    if whole_track:
        videos = list(_track_of(timeline, videos[0]).clips)
    return _rebuild(timeline, {c.clip_id: replace(c, effects=effects) for c in videos})


def set_speed(
    timeline: Timeline,
    clip_id: str,
    speed: Fraction,
    media: Mapping[str, MediaSource],
    frame_rate: FrameRate,
) -> Timeline:
    """Velocidade constante do grupo (tira a rampa, se houver), com o mesmo trecho do arquivo.

    Transições ligadas ao grupo saem (a sobra necessária muda)."""
    speed = validate_speed(speed)
    _require_unlocked(timeline, clip_id)
    _, clip = timeline.find(clip_id)
    if clip.speed == speed and not clip.ramp:
        return timeline
    return _retimed(timeline, clip_id, {"speed": speed, "ramp": ()}, media, frame_rate).timeline


@dataclass(frozen=True)
class RetimedClip:
    timeline: Timeline
    missing: int  # quadros que não couberam antes do clipe seguinte


def set_ramp(
    timeline: Timeline,
    clip_id: str,
    ramp: Ramp,
    media: Mapping[str, MediaSource],
    frame_rate: FrameRate,
    *,
    push: bool = False,
) -> RetimedClip:
    """Velocidade variável do grupo; sem pontos, volta a 1x. ``push``: o que vem depois nas
    mesmas trilhas (e o que está vinculado a ele) anda junto, para nada ser cortado."""
    _require_unlocked(timeline, clip_id)
    ramp = checked_ramp(ramp)
    if any(media[c.media_id].info.is_photo for c in timeline.group(clip_id)
           if c.media_id in media):  # fmt: skip
        raise TimelineError("Uma foto não tem velocidade")
    return _retimed(
        timeline, clip_id, {"speed": Fraction(1), "ramp": ramp}, media, frame_rate, push
    )


def _retimed(
    timeline: Timeline,
    clip_id: str,
    pace: dict,
    media: Mapping[str, MediaSource],
    frame_rate: FrameRate,
    push: bool = False,
) -> RetimedClip:
    group = timeline.group(clip_id)
    _, clip = timeline.find(clip_id)
    source_end = clip.source_at(clip.end, frame_rate)
    paced = replace(clip, **pace)
    wanted = floor(paced.frame_at(source_end, frame_rate) - clip.start + Fraction(1, 2))
    moved = {c.clip_id for c in group}
    for member in group:
        source = media.get(member.media_id)
        if source is None:
            raise TimelineError("A timeline usa uma mídia que não está no projeto")
        wanted = min(wanted, replace(member, **pace).longest(source, frame_rate))
    limits = [wanted]
    if not push:
        limits += [
            c.start - member.start
            for member in group
            for c in _track_of(timeline, member).clips
            if c.start >= member.end
        ]
    duration = min(limits)
    if duration < 1:
        raise TimelineError("O clipe ficaria menor que um quadro")
    changes = {
        c.clip_id: replace(
            c, **pace, duration=duration, transition_out=None, **fitted_fades(c, duration)
        )
        for c in group
    }
    for track in timeline.tracks:
        for left, right in pairwise(track.clips):
            if right.clip_id in moved and left.clip_id not in moved:
                changes[left.clip_id] = replace(left, transition_out=None)
    if push and duration != clip.duration:
        changes |= _pushed(timeline, group, duration - clip.duration)
    return RetimedClip(_rebuild(timeline, changes), wanted - duration)


def _pushed(timeline: Timeline, group: tuple[Clip, ...], delta: int) -> dict[str, Clip]:
    after = {
        c.clip_id: c
        for member in group
        for c in _track_of(timeline, member).clips
        if c.start >= member.end
    }
    for found in tuple(after.values()):
        after |= {c.clip_id: c for c in timeline.group(found.clip_id)}
    if any(_track_of(timeline, c).locked for c in after.values()):
        raise TimelineError(LOCKED)
    if any(c.start + delta < 0 for c in after.values()):
        raise TimelineError("Não há espaço para puxar o que vem depois")
    return {key: replace(c, start=c.start + delta) for key, c in after.items()}


def set_track_flags(
    timeline: Timeline,
    track_id: str,
    *,
    muted: bool | None = None,
    hidden: bool | None = None,
    locked: bool | None = None,
) -> Timeline:
    if all(track.track_id != track_id for track in timeline.tracks):
        raise TimelineError("Trilha não encontrada")
    changes = {
        name: value
        for name, value in (("muted", muted), ("hidden", hidden), ("locked", locked))
        if value is not None
    }
    return Timeline(
        tuple(
            replace(track, **changes) if track.track_id == track_id else track
            for track in timeline.tracks
        )
    )


def fitted_fades(clip: Clip, duration: int) -> dict[str, int]:
    """Encurta os fades quando o clipe fica menor que eles."""
    fade_in = min(clip.fade_in, duration)
    return {"fade_in": fade_in, "fade_out": min(clip.fade_out, duration - fade_in)}


def _track_of(timeline: Timeline, clip: Clip) -> Track:
    return timeline.find(clip.clip_id)[0]


def _rebuild(timeline: Timeline, changes: Mapping[str, Clip | None]) -> Timeline:
    """Troca (ou remove, com ``None``) clipes por ID; valida o resultado de uma vez."""
    return Timeline(
        tuple(
            _with_clips(
                track,
                (
                    new
                    for clip in track.clips
                    if (new := changes.get(clip.clip_id, clip)) is not None
                ),
            )
            for track in timeline.tracks
        )
    )
