"""Amostra do estilo das legendas: uma legenda do projeto (ou um texto de exemplo) sobre a
imagem do trecho dela, em tamanho pequeno, pelo mesmo desenho da exportação."""

from app.application.use_cases.render_plan import caption_cues, clip_at, clip_segment
from app.domain.captions import CaptionStyle
from app.domain.captions.motion import spread_words
from app.domain.export.plan import CaptionCue, CueWord, RenderPlan, VideoSegment
from app.domain.project import AceClipProject
from app.domain.timeline import TrackKind

SAMPLE_SECONDS = 2.4
SAMPLE_SIDE = 480  # lado maior da imagem
SAMPLE_PICTURES = 36
EXAMPLE = "Assim fica a sua legenda"


def caption_sample_plan(project: AceClipProject, style: CaptionStyle) -> RenderPlan:
    rate = project.frame_rate
    longest = max(2, round(SAMPLE_SECONDS * rate.as_float()))
    cues = caption_cues(project)
    found = next((c for c in cues if len(c.text.split()) >= 3), cues[0] if cues else None)
    whole = _example(longest) if found is None else (found.full or found)
    frames = max(2, min(longest, whole.end - whole.start))
    cue = whole.moved(-whole.start).shifted(0, frames)
    size = project.resolution
    shrink = min(1.0, SAMPLE_SIDE / max(size.width, size.height))
    width, height = (max(16, round(v * shrink / 2) * 2) for v in (size.width, size.height))
    background = _background(project, 0 if found is None else found.start, frames)
    captions = () if cue is None else (cue,)
    return RenderPlan(
        rate, width, height, frames, (background,), (), captions=captions, caption_style=style
    )


def sample_pictures(plan: RenderPlan) -> int:
    return min(SAMPLE_PICTURES, plan.total_frames)


def _background(project: AceClipProject, frame: int, frames: int) -> VideoSegment:
    """O vídeo naquele ponto; preto se o clipe não durar a amostra inteira."""
    clip = clip_at(project.timeline, TrackKind.VIDEO, frame, topmost=True)
    if clip is None or clip.duration < frames:
        return VideoSegment(frames)
    start = min(frame, clip.end - frames)
    return clip_segment(project.media_by_id[clip.media_id], clip, start, frames, project.frame_rate)


def _example(length: int) -> CaptionCue:
    tokens = EXAMPLE.split()
    starts = spread_words(tokens, length)
    ends = (*starts[1:], length)
    words = tuple(CueWord(a, b, t) for a, b, t in zip(starts, ends, tokens, strict=True))
    return CaptionCue(0, length, EXAMPLE, words)
