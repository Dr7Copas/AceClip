"""Sugestões pelo conteúdo: transição conforme o movimento da imagem em cada corte, zoom com
tremida nos momentos de impacto (som muito acima do normal, mais forte se a imagem também muda)
e uma palavra de destaque por legenda.

São contas simples sobre som e imagem, não entendimento da cena: tudo passa pela lista em que o
usuário escolhe antes de aplicar."""

import itertools
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum

from app.application.ports import PEAKS_PER_SECOND, FrameReader
from app.application.use_cases.captions import placed_captions
from app.application.use_cases.silence_cut import LevelKey, on_timeline
from app.domain.captions import Caption, EmphasisSuggestion, suggest_emphasis
from app.domain.motion import MotionSettings, loud_events
from app.domain.movement import RATE, Movement, PictureMotion, measure
from app.domain.project import AceClipProject
from app.domain.silence import LEVEL_RANGE_DB
from app.domain.timeline import Clip, Direction, Transition, TransitionKind
from app.domain.timeline.track_transitions import CutTransitions, set_cut_transitions

EDGE_SECONDS = 0.4  # de cada lado do corte
AROUND_SECONDS = 0.4  # de cada lado do som forte
STRONG_DB = 6  # quanto acima do limite escolhido o som já basta sozinho
LONGEST, SHORTEST = 0.6, 0.25  # duração das transições
MAX_IMPACTS = 200


@dataclass(frozen=True)
class FrameWindow:
    """Um trecho do arquivo a ler, em milésimos (serve de chave para não ler de novo)."""

    media_id: str
    start_ms: int
    length_ms: int
    rate_milli: int
    direction: bool = True  # procurar também para onde a imagem corre


Measured = Mapping[FrameWindow, PictureMotion]


class CutReason(StrEnum):
    BOTH = "both"  # os dois lados correm para o mesmo lado
    ENDING = "ending"  # só o fim do primeiro
    STARTING = "starting"  # só o começo do segundo


@dataclass(frozen=True)
class CutSuggestion:
    clip_id: str  # o da esquerda
    frame: int
    kind: TransitionKind
    direction: Direction
    seconds: float
    reason: CutReason
    replaces: bool  # o corte já tem uma transição


@dataclass(frozen=True)
class CutSuggestions:
    found: tuple[CutSuggestion, ...]
    cuts: int
    unclear: int  # sem movimento claro: melhor o corte seco
    continuous: int  # o mesmo vídeo continua: só foi dividido


@dataclass(frozen=True)
class Impact:
    frame: int
    above_db: float  # acima do volume normal da trilha
    strong: bool
    visual: bool  # a imagem também muda de repente

    @property
    def key(self) -> str:
        return str(self.frame)


def look(
    reader: FrameReader,
    project: AceClipProject,
    windows: Sequence[FrameWindow],
    check_cancelled: Callable[[], None] = lambda: None,
    on_progress: Callable[[float], None] = lambda _done: None,
) -> dict[FrameWindow, PictureMotion]:
    """Lê e mede cada trecho. Bloqueia: chamar em background. Levanta ``ThumbnailError``."""
    sources = project.media_by_id
    measured = {}
    for number, w in enumerate(windows, 1):
        frames = reader.read(
            sources[w.media_id], w.start_ms / 1000, w.length_ms / 1000, w.rate_milli / 1000,
            check_cancelled,
        )  # fmt: skip
        measured[w] = measure(frames, w.direction)
        on_progress(number / len(windows))
    return measured


def cut_windows(project: AceClipProject, track_id: str) -> tuple[FrameWindow, ...]:
    """O que ler para sugerir transições nessa trilha."""
    windows = []
    for left, right in _cuts(project, track_id):
        if not _continues(project, left, right) and _moves(project, left, right):
            windows += [_ending(project, left), _starting(project, right)]
    return tuple(dict.fromkeys(windows))


def suggest_transitions(
    project: AceClipProject, track_id: str, measured: Measured
) -> CutSuggestions:
    found = []
    cuts = _cuts(project, track_id)
    unclear = continuous = 0
    for left, right in cuts:
        if _continues(project, left, right):
            continuous += 1
            continue
        if not _moves(project, left, right):
            unclear += 1
            continue
        before = measured[_ending(project, left)].movement
        after = measured[_starting(project, right)].movement
        chosen = _choose(before, after)
        if chosen is None:
            unclear += 1
            continue
        reason, move = chosen
        kind = TransitionKind.WHIP if reason is CutReason.BOTH else TransitionKind.SLIDE
        seconds = round(max(SHORTEST, min(LONGEST, 0.4 / move.speed)), 2)
        found.append(
            CutSuggestion(
                left.clip_id, right.start, kind, move.direction, seconds, reason,
                left.transition_out is not None,
            )
        )  # fmt: skip
    return CutSuggestions(tuple(found), len(cuts), unclear, continuous)


def apply_transitions(
    project: AceClipProject, track_id: str, chosen: Collection[CutSuggestion]
) -> CutTransitions:
    """Só nesses cortes; se faltar sobra no arquivo, tenta mais curta antes de desistir."""
    fps = project.frame_rate.as_float()
    wanted = {}
    for item in chosen:
        lengths = dict.fromkeys(
            max(2, round(item.seconds * share * fps)) for share in (1, 0.75, 0.5)
        )
        wanted[item.clip_id] = [Transition(item.kind, n, item.direction) for n in lengths]
    return set_cut_transitions(
        project.timeline, track_id, wanted, project.media_by_id, project.frame_rate
    )


def loud_impacts(
    project: AceClipProject,
    levels: Mapping[LevelKey, bytes],
    video_track_id: str,
    sound_track_id: str,
    above_db: int,
    interval_ms: int,
) -> tuple[tuple[int, float], ...]:
    """``(quadro, dB acima do normal)`` onde há imagem; perto um do outro, fica o mais forte."""
    rate = project.frame_rate
    clips = _clips(project, sound_track_id)
    spans = []
    for clip in clips:
        start = float(clip.source_in)
        end = start + float(clip.source_seconds(clip.duration, rate))
        spans.append((levels[(clip.media_id, clip.stream_index)], start, end))
    moments: dict[int, float] = {}
    for clip, events in zip(clips, loud_events(spans, PEAKS_PER_SECOND, above_db), strict=True):
        for seconds, above in events:
            for start, _end in on_timeline(clip, [(seconds, seconds + 0.01)], rate.as_float()):
                frame = int(start + 1e-6)
                if _clip_at(project, video_track_id, frame) is not None:
                    moments[frame] = max(above, moments.get(frame, 0.0))
    gap = max(1, round(interval_ms / 1000 * rate.as_float()))
    kept: list[tuple[int, float]] = []
    for frame, above in sorted(moments.items(), key=lambda item: (-item[1], item[0])):
        if all(abs(frame - other) >= gap for other, _db in kept):
            kept.append((frame, above))
        if len(kept) == MAX_IMPACTS:
            break
    return tuple(sorted(kept))


def impact_window(project: AceClipProject, track_id: str, frame: int) -> FrameWindow | None:
    """Em volta do momento, dentro do clipe; ``None`` numa foto."""
    clip = _clip_at(project, track_id, frame)
    if clip is None or _still(project, clip):
        return None
    reach = round(AROUND_SECONDS * project.frame_rate.as_float())
    window = _window(project, clip, max(clip.start, frame - reach), min(clip.end, frame + reach))
    return replace(window, direction=False)


def find_impacts(
    project: AceClipProject,
    track_id: str,
    moments: Sequence[tuple[int, float]],
    above_db: int,
    measured: Measured,
) -> tuple[Impact, ...]:
    result = []
    for frame, above in moments:
        window = impact_window(project, track_id, frame)
        visual = window is not None and measured[window].sudden
        result.append(Impact(frame, round(above, 1), visual or above >= above_db + STRONG_DB,
                             visual))  # fmt: skip
    return tuple(result)


def impact_motion(impact: Impact, force: int) -> MotionSettings:
    """``force`` em %: 100 = zoom de 25% com tremida no forte e zoom de 12% no leve."""
    if impact.strong:
        shake = max(1, min(10, round(5 * force / 100)))
        return MotionSettings(min(100, round(25 * force / 100)), shake, 600)
    return MotionSettings(max(1, min(100, round(12 * force / 100))), 0, 400)


@dataclass(frozen=True)
class WordSuggestion:
    caption: Caption
    start: int  # quadros da timeline
    end: int
    found: EmphasisSuggestion


@dataclass(frozen=True)
class WordSuggestions:
    found: tuple[WordSuggestion, ...]
    captions: int  # na timeline
    marked: int  # já têm palavra marcada: ficam como estão


def suggest_words(
    project: AceClipProject, levels: Mapping[LevelKey, bytes], sound_track_id: str | None
) -> WordSuggestions:
    """Uma palavra por legenda da timeline. O volume da fala só conta onde a legenda tem o
    tempo de cada palavra."""
    streams = {c.media_id: c.stream_index for c in _clips(project, sound_track_id or "")}
    seen: set[str] = set()
    found, marked = [], 0
    for placed in placed_captions(project):
        caption = placed.caption
        if caption.caption_id in seen:
            continue
        seen.add(caption.caption_id)
        if caption.emphasis:
            marked += 1
            continue
        heard = levels.get((caption.media_id, streams.get(caption.media_id, -1)))
        suggestion = suggest_emphasis(caption, _loudness(caption, heard) if heard else None)
        if suggestion is not None:
            found.append(WordSuggestion(caption, placed.start, placed.end, suggestion))
    return WordSuggestions(tuple(found), len(seen), marked)


def with_words(
    captions: Sequence[Caption], chosen: Collection[WordSuggestion]
) -> tuple[Caption, ...]:
    marks = {item.caption.caption_id: (item.found.index,) for item in chosen}
    return tuple(
        replace(c, emphasis=marks[c.caption_id]) if c.caption_id in marks else c for c in captions
    )


# --- interno ---
def _loudness(caption: Caption, levels: bytes) -> list[float]:
    """dB de cada palavra: o trecho mais alto dela."""
    result = []
    for word in caption.words:
        first = word.start_ms * PEAKS_PER_SECOND // 1000
        part = levels[first : max(first + 1, word.end_ms * PEAKS_PER_SECOND // 1000)]
        result.append((max(part, default=0) / 255 - 1) * LEVEL_RANGE_DB)
    return result


def _choose(before: Movement | None, after: Movement | None) -> tuple[CutReason, Movement] | None:
    if before is not None and after is not None:
        if before.direction is not after.direction:
            return None  # um lado desfaz o outro
        return CutReason.BOTH, replace(before, speed=(before.speed + after.speed) / 2)
    if before is not None:
        return CutReason.ENDING, before
    return (CutReason.STARTING, after) if after is not None else None


def _clips(project: AceClipProject, track_id: str) -> tuple[Clip, ...]:
    return next((t.clips for t in project.timeline.tracks if t.track_id == track_id), ())


def _clip_at(project: AceClipProject, track_id: str, frame: int) -> Clip | None:
    return next((c for c in _clips(project, track_id) if c.start <= frame < c.end), None)


def _cuts(project: AceClipProject, track_id: str) -> list[tuple[Clip, Clip]]:
    clips = _clips(project, track_id)
    return [(a, b) for a, b in itertools.pairwise(clips) if a.end == b.start]


def _continues(project: AceClipProject, left: Clip, right: Clip) -> bool:
    if left.media_id != right.media_id or (left.speed, left.ramp) != (right.speed, right.ramp):
        return False
    gap = right.source_in - left.source_at(left.end, project.frame_rate)
    return abs(gap) * project.frame_rate.as_fraction() < 2


def _still(project: AceClipProject, clip: Clip) -> bool:
    video = project.media_by_id[clip.media_id].info.video
    return video is None or video.still


def _moves(project: AceClipProject, left: Clip, right: Clip) -> bool:
    return not _still(project, left) and not _still(project, right)


def _ending(project: AceClipProject, clip: Clip) -> FrameWindow:
    length = round(EDGE_SECONDS * project.frame_rate.as_float())
    return _window(project, clip, max(clip.start, clip.end - length), clip.end)


def _starting(project: AceClipProject, clip: Clip) -> FrameWindow:
    length = round(EDGE_SECONDS * project.frame_rate.as_float())
    return _window(project, clip, clip.start, min(clip.end, clip.start + length))


def _window(project: AceClipProject, clip: Clip, start: int, end: int) -> FrameWindow:
    """Quadros da timeline → trecho do arquivo. A taxa segue a velocidade do clipe: os quadros
    lidos ficam sempre a 1/``RATE`` s um do outro na tela."""
    first = clip.source_at(start, project.frame_rate)
    seconds = clip.source_at(end, project.frame_rate) - first
    screen = (end - start) * project.frame_rate.frame_duration
    return FrameWindow(
        clip.media_id, round(first * 1000), max(1, round(seconds * 1000)),
        round(RATE * 1000 * screen / seconds),
    )  # fmt: skip
